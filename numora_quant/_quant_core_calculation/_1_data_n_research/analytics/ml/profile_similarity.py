"""Pembangun dan pembaca analisis Kemiripan Profil Sesi (Wasserstein-1) berbasis Parquet.

Apa ini
    Modul ini membangun tabel deskriptif kemiripan bentuk Volume Profile antar sesi harian
    (00.00 UTC = 08.00 WITA) dari candle 1 menit, lalu menyimpannya ke Parquet agar halaman
    Research -> tab Machine Learning tinggal membaca tanpa menghitung ulang.

    Setiap sesi dinilai secara kausal (hanya memakai sesi-sesi yang selesai SEBELUM sesi itu):
    1. `k` sesi lampau dengan bentuk Volume Profile paling mirip (`nearest_json`).
    2. Jarak "tidak biasa" (`novelty_dist`): jarak Wasserstein-1 terhadap profile rata-rata
       `window` sesi sebelumnya, disertai persentil umum (`novelty_pct`) dan persentil di
       antara sesi BERNAMA HARI SAMA (`novelty_pct_same_day`).
    3. Jarak terhadap profile rata-rata `same_day_window` sesi bernama hari sama sebelumnya
       (`same_day_novelty_dist`) beserta persentilnya (`same_day_novelty_pct`).

Mengapa ada normalisasi nama hari
    Sesuai aturan pemilik, pola perdagangan akhir pekan (Sabtu-Minggu) berbeda dari hari kerja.
    Selain normalisasi bentuk [0, 1] yang membuang beda range dan volume absolut, melaporkan
    persentil novelty relatif terhadap sesi bernama hari sama mencegah akhir pekan otomatis
    tampak "aneh" hanya karena berbeda dari Senin-Jumat.

Batasan
    - Alat deskriptif murni, BUKAN strategi dan TIDAK menghitung return atau edge dari sesi mirip.
    - Tidak pernah membaca rentang holdout (1 Mei - 25 Des 2026) tanpa izin tercatat.
    - Logika murni: tanpa Reflex, tanpa Plotly, tanpa `_quant_core_visual`.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ...._2_strategy.methods.wasserstein_profile import (
    DEFAULT_BINS,
    SessionProfile,
    distance_matrix,
    profile_distance,
    session_profiles_from_candles,
)
from ...._3_backtest_n_optimizing.holdout import (
    PROJECT_HOLDOUT,
    HoldoutPermit,
    HoldoutPolicy,
    check_range,
    utc_ms,
)
from ...features.incremental.bar import open_times_ms
from ..day_types import MIN_BARS

DAYS: tuple[str, ...] = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
DEFAULT_WINDOW = 20
DEFAULT_SAME_DAY_WINDOW = 8
DEFAULT_K = 5
DEFAULT_END_DATE = "2026-04-30"
VERSION = 1
_DAY_MS = 86_400_000
_TOL = 1e-12
_CANDLE_COLS = ("datetime", "open", "high", "low", "close", "volume")


@dataclass(frozen=True)
class SimilarityStore:
    """Kumpulan data hasil analisis kemiripan profil yang dibaca dari Parquet dan JSON."""

    sessions: pd.DataFrame
    profiles: pd.DataFrame
    meta: dict[str, Any]


def output_dir(data_dir: Path | str, symbol: str = "BTCUSDT") -> Path:
    """Lokasi folder keluaran Parquet untuk analisis kemiripan profil sesi."""
    return Path(data_dir) / symbol.upper() / "analysis" / "profile_similarity"


def _parse_iso_date(text: str) -> dt.date:
    try:
        return dt.date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"Format tanggal harus YYYY-MM-DD, bukan {text!r}.") from exc


def _validate_positive_int(value: object, name: str, *, minimum: int = 1) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        raise ValueError(f"{name} harus bilangan bulat.")
    ival = int(value)
    if ival < minimum:
        raise ValueError(f"{name} minimal {minimum}, bukan {ival}.")
    return ival


def _causal_novelty_series(mat: np.ndarray, window: int) -> tuple[np.ndarray, np.ndarray]:
    """Hitung jarak novelty kausal dan persentil kausal untuk deret profile terurut kronologis.

    Untuk baris i < window: keduanya nan. Untuk i >= window: ref_i = rata-rata `mat[i-window:i]`
    ternormalisasi, dist_i = W_1(mat[i], ref_i), dan pct_i = proporsi dist[window:i] <= dist_i + 1e-12.
    """
    m = mat.shape[0]
    dists = np.full(m, math.nan, dtype=float)
    pcts = np.full(m, math.nan, dtype=float)
    if m <= window:
        return dists, pcts

    # Jalur identik dengan `wasserstein_profile.novelty`: sliding_window_view tanpa prefix-sum drift.
    windows = np.lib.stride_tricks.sliding_window_view(mat, window, axis=0)  # (M - w + 1, B, w)
    refs = np.mean(windows[:-1], axis=2)  # (M - w, B), ref untuk baris w..m-1
    refs = refs / refs.sum(axis=1, keepdims=True)
    for offset in range(m - window):
        idx = window + offset
        dists[idx] = profile_distance(mat[idx], refs[offset])

    for idx in range(window + 1, m):
        prev = dists[window:idx]
        pcts[idx] = float(np.mean(prev <= dists[idx] + _TOL))
    return dists, pcts


def compute_similarity_tables(
    sessions: Sequence[SessionProfile],
    *,
    window: int = DEFAULT_WINDOW,
    same_day_window: int = DEFAULT_SAME_DAY_WINDOW,
    k: int = DEFAULT_K,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Bangun tabel ringkasan per sesi dan tabel profil ternormalisasi secara kausal (tanpa look-ahead).

    Untuk setiap sesi ke-i (urut kronologis berdasarkan tanggal UTC):
    - `nearest_json`: daftar hingga `k` sesi lampau (indeks < i) dengan jarak Wasserstein-1 terkecil.
    - `novelty_dist` & `novelty_pct`: jarak ke rata-rata `window` sesi sebelumnya dan persentilnya
      terhadap seluruh sesi lampau.
    - `novelty_pct_same_day`: persentil `novelty_dist` terhadap sesi lampau BERNAMA HARI SAMA.
    - `same_day_novelty_dist` & `same_day_novelty_pct`: jarak ke rata-rata `same_day_window` sesi
      bernama hari sama sebelumnya dan persentilnya terhadap riwayat hari sama tersebut.
    """
    w = _validate_positive_int(window, "window", minimum=1)
    sd_w = _validate_positive_int(same_day_window, "same_day_window", minimum=1)
    k_int = _validate_positive_int(k, "k", minimum=1)

    if not sessions:
        raise ValueError("Daftar sessions kosong.")

    ordered = sorted(sessions, key=lambda s: _parse_iso_date(s.date))
    dates = [s.date for s in ordered]
    if len(set(dates)) != len(dates):
        raise ValueError("Ada tanggal sesi duplikat di sessions.")

    n_sessions = len(ordered)
    mat = np.vstack([np.asarray(s.profile, dtype=float) for s in ordered])
    n_bins = mat.shape[1]

    # Matriks jarak berpasangan dihitung sekali; untuk baris i kita HANYA membaca kolom [:i] (kausal).
    dist_mat = distance_matrix(mat)

    dows = np.array([_parse_iso_date(d).weekday() for d in dates], dtype=int)
    day_names = [DAYS[int(d)] for d in dows]

    # Novelty umum (kausal pada seluruh riwayat).
    nov_dist, nov_pct = _causal_novelty_series(mat, w)

    # Persentil novelty umum di antara sesi lampau bernama hari sama (kausal).
    nov_pct_same_day = np.full(n_sessions, math.nan, dtype=float)
    # Novelty khusus terhadap rata-rata sesi bernama hari sama lampau (kausal).
    sd_nov_dist = np.full(n_sessions, math.nan, dtype=float)
    sd_nov_pct = np.full(n_sessions, math.nan, dtype=float)

    for dow in range(7):
        idx_dow = np.flatnonzero(dows == dow)
        if idx_dow.size == 0:
            continue
        # Persentil `nov_dist` sesama nama hari secara kausal.
        prev_vals: list[float] = []
        for pos in idx_dow:
            val = float(nov_dist[pos])
            if math.isfinite(val):
                if prev_vals:
                    arr_prev = np.asarray(prev_vals, dtype=float)
                    nov_pct_same_day[pos] = float(np.mean(arr_prev <= val + _TOL))
                prev_vals.append(val)
        # Novelty terhadap rata-rata `same_day_window` sesi bernama hari sama sebelumnya.
        sub_dist, sub_pct = _causal_novelty_series(mat[idx_dow], sd_w)
        sd_nov_dist[idx_dow] = sub_dist
        sd_nov_pct[idx_dow] = sub_pct

    # Top-k sesi lampau paling mirip untuk tiap sesi (kausal: hanya kolom 0..i-1).
    nearest_col: list[str] = []
    for i in range(n_sessions):
        if i == 0:
            nearest_col.append("[]")
            continue
        past_dists = dist_mat[i, :i]
        order = sorted(range(i), key=lambda j: (float(past_dists[j]), dates[j]))
        top = order[: min(k_int, i)]
        items = [
            {
                "date": dates[j],
                "day_name": day_names[j],
                "distance": round(float(past_dists[j]), 6),
            }
            for j in top
        ]
        nearest_col.append(json.dumps(items, separators=(",", ":")))

    sessions_df = pd.DataFrame(
        {
            "date": dates,
            "dayofweek": dows,
            "day_name": day_names,
            "low": [float(s.low) for s in ordered],
            "high": [float(s.high) for s in ordered],
            "total_volume": [float(s.total_volume) for s in ordered],
            "novelty_dist": nov_dist,
            "novelty_pct": nov_pct,
            "novelty_pct_same_day": nov_pct_same_day,
            "same_day_novelty_dist": sd_nov_dist,
            "same_day_novelty_pct": sd_nov_pct,
            "nearest_json": nearest_col,
        }
    )

    bin_cols = {f"bin_{b:02d}": mat[:, b] for b in range(n_bins)}
    profiles_df = pd.DataFrame({"date": dates, **bin_cols})
    return sessions_df, profiles_df


def weekday_novelty_summary(sessions_df: pd.DataFrame) -> pd.DataFrame:
    """Ringkas sebaran skor novelty per nama hari (Senin-Minggu) untuk memeriksa efek akhir pekan."""
    rows: list[dict[str, Any]] = []
    for dow, name in enumerate(DAYS):
        sub = sessions_df[sessions_df["dayofweek"] == dow]
        nd = sub["novelty_dist"].dropna()
        npct = sub["novelty_pct"].dropna()
        npct_sd = sub["novelty_pct_same_day"].dropna()
        sd_nd = sub["same_day_novelty_dist"].dropna()
        rows.append(
            {
                "dayofweek": dow,
                "day_name": name,
                "n_sessions": int(len(sub)),
                "n_novelty": int(len(nd)),
                "mean_novelty_dist": float(nd.mean()) if len(nd) else math.nan,
                "median_novelty_dist": float(nd.median()) if len(nd) else math.nan,
                "p90_novelty_dist": float(nd.quantile(0.90)) if len(nd) else math.nan,
                "mean_novelty_pct": float(npct.mean()) if len(npct) else math.nan,
                "mean_novelty_pct_same_day": float(npct_sd.mean()) if len(npct_sd) else math.nan,
                "mean_same_day_novelty_dist": float(sd_nd.mean()) if len(sd_nd) else math.nan,
            }
        )
    return pd.DataFrame(rows)


def _atomic_write_parquet(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.tmp.parquet")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def _atomic_write_json(payload: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.tmp.json")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


def _compute_data_sha256(profiles_df: pd.DataFrame) -> str:
    digest = hashlib.sha256()
    digest.update(",".join(profiles_df["date"].astype(str).tolist()).encode("utf-8"))
    bin_cols = [c for c in profiles_df.columns if c.startswith("bin_")]
    arr = np.ascontiguousarray(profiles_df[bin_cols].to_numpy(dtype=np.float64))
    digest.update(arr.tobytes())
    return digest.hexdigest()


def save_similarity_store(
    out_dir: Path | str,
    sessions_df: pd.DataFrame,
    profiles_df: pd.DataFrame,
    meta: dict[str, Any],
) -> dict[str, Path]:
    """Simpan `sessions.parquet`, `profiles.parquet`, dan `settings.json` secara atomik."""
    folder = Path(out_dir)
    sessions_path = folder / "sessions.parquet"
    profiles_path = folder / "profiles.parquet"
    settings_path = folder / "settings.json"
    _atomic_write_parquet(sessions_df, sessions_path)
    _atomic_write_parquet(profiles_df, profiles_path)
    _atomic_write_json(meta, settings_path)
    return {"sessions": sessions_path, "profiles": profiles_path, "settings": settings_path}


def load_similarity_store(data_dir: Path | str, symbol: str = "BTCUSDT") -> SimilarityStore | None:
    """Baca hasil analisis kemiripan profil dari Parquet; kembalikan None bila belum ada atau rusak."""
    folder = output_dir(data_dir, symbol)
    return load_similarity_from_dir(folder)


def load_similarity_from_dir(folder: Path | str) -> SimilarityStore | None:
    """Baca hasil analisis kemiripan profil langsung dari folder keluaran; None bila belum ada."""
    root = Path(folder)
    sessions_path = root / "sessions.parquet"
    profiles_path = root / "profiles.parquet"
    settings_path = root / "settings.json"
    if not (sessions_path.exists() and profiles_path.exists() and settings_path.exists()):
        return None
    try:
        meta = json.loads(settings_path.read_text(encoding="utf-8"))
        sessions_df = pd.read_parquet(sessions_path)
        profiles_df = pd.read_parquet(profiles_path)
    except (OSError, ValueError):
        return None
    required_sessions = {
        "date",
        "dayofweek",
        "day_name",
        "novelty_dist",
        "novelty_pct",
        "novelty_pct_same_day",
        "same_day_novelty_dist",
        "same_day_novelty_pct",
        "nearest_json",
    }
    if not isinstance(meta, dict) or not required_sessions.issubset(sessions_df.columns):
        return None
    if "date" not in profiles_df.columns or not any(c.startswith("bin_") for c in profiles_df.columns):
        return None
    return SimilarityStore(sessions=sessions_df, profiles=profiles_df, meta=meta)


def build_from_store(
    data_dir: Path | str,
    *,
    out_dir: Path | str | None = None,
    symbol: str = "BTCUSDT",
    start_date: str | None = None,
    end_date: str = DEFAULT_END_DATE,
    bins: int = DEFAULT_BINS,
    window: int = DEFAULT_WINDOW,
    same_day_window: int = DEFAULT_SAME_DAY_WINDOW,
    k: int = DEFAULT_K,
    min_bars: int = MIN_BARS,
    holdout_policy: HoldoutPolicy | None = PROJECT_HOLDOUT,
    permit: HoldoutPermit | None = None,
) -> tuple[SimilarityStore, dict[str, Path]]:
    """Baca candle 1 menit futures dari store, bangun tabel kemiripan kausal, dan simpan ke Parquet.

    Menolak rentang tanggal yang menyentuh holdout (1 Mei - 25 Des 2026) kecuali ada `HoldoutPermit`.
    Kolom waktu candle dinormalisasi ke `open_time` dalam satuan milidetik epoch UTC sebelum
    membentuk profil per sesi (1 sesi = 00.00 UTC = 08.00 WITA).
    """
    n_bins = _validate_positive_int(bins, "bins", minimum=2)
    w = _validate_positive_int(window, "window", minimum=1)
    sd_w = _validate_positive_int(same_day_window, "same_day_window", minimum=1)
    k_int = _validate_positive_int(k, "k", minimum=1)
    min_b = _validate_positive_int(min_bars, "min_bars", minimum=1)

    end_d = _parse_iso_date(end_date)
    start_d = _parse_iso_date(start_date) if start_date is not None else None
    if start_d is not None and start_d > end_d:
        raise ValueError(f"start_date ({start_date}) tidak boleh sesudah end_date ({end_date}).")

    start_ms = utc_ms(start_d.year, start_d.month, start_d.day) if start_d is not None else utc_ms(2019, 1, 1)
    end_ms = utc_ms(end_d.year, end_d.month, end_d.day) + _DAY_MS
    check_range(start_ms, end_ms, holdout_policy, permit)

    kline_dir = Path(data_dir) / symbol.upper() / "futures" / "1m"
    if not kline_dir.exists():
        raise FileNotFoundError(f"Folder candle 1 menit tidak ditemukan: {kline_dir}")

    all_files = sorted(kline_dir.glob("*.parquet"))
    selected_files: list[Path] = []
    for fp in all_files:
        try:
            fdate = _parse_iso_date(fp.stem)
        except ValueError:
            continue
        if start_d is not None and fdate < start_d:
            continue
        if fdate > end_d:
            continue
        f_start_ms = utc_ms(fdate.year, fdate.month, fdate.day)
        check_range(f_start_ms, f_start_ms + _DAY_MS, holdout_policy, permit)
        selected_files.append(fp)

    if not selected_files:
        raise ValueError(f"Tidak ada file candle 1 menit pada rentang {start_date or 'awal'} sampai {end_date}.")

    session_profiles: list[SessionProfile] = []
    for fp in selected_files:
        df = pd.read_parquet(fp, columns=[c for c in _CANDLE_COLS if c != "open"])
        if df.empty:
            continue
        ot = open_times_ms(df).to_numpy(dtype="int64")
        # Pastikan tidak ada candle yang menyentuh holdout meskipun berada di file tanggal batas.
        if holdout_policy is not None and ot.size > 0:
            check_range(int(ot.min()), int(ot.max()) + 1, holdout_policy, permit)
        clean = pd.DataFrame(
            {
                "open_time": ot,
                "low": pd.to_numeric(df["low"], errors="coerce").to_numpy(dtype=float),
                "high": pd.to_numeric(df["high"], errors="coerce").to_numpy(dtype=float),
                "volume": pd.to_numeric(df["volume"], errors="coerce").to_numpy(dtype=float),
            }
        ).drop_duplicates(subset="open_time", keep="last")
        built = session_profiles_from_candles(clean, bins=n_bins, min_bars=min_b)
        # Hanya ambil sesi yang sesuai dengan tanggal file agar tidak terjadi duplikasi batas hari.
        for prof in built:
            if prof.date == fp.stem:
                session_profiles.append(prof)

    if not session_profiles:
        raise ValueError(f"Tidak ada sesi lengkap (min_bars={min_b}) yang berhasil dibentuk.")

    sessions_df, profiles_df = compute_similarity_tables(
        session_profiles,
        window=w,
        same_day_window=sd_w,
        k=k_int,
    )

    meta: dict[str, Any] = {
        "version": VERSION,
        "symbol": symbol.upper(),
        "bins": n_bins,
        "window": w,
        "same_day_window": sd_w,
        "k": k_int,
        "min_bars": min_b,
        "start_date": str(sessions_df["date"].iloc[0]),
        "end_date": str(sessions_df["date"].iloc[-1]),
        "n_sessions": int(len(sessions_df)),
        "built_at_utc": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_sha256": _compute_data_sha256(profiles_df),
        "holdout_policy": holdout_policy.label if holdout_policy is not None else "none",
    }

    target_dir = Path(out_dir) if out_dir is not None else output_dir(data_dir, symbol)
    paths = save_similarity_store(target_dir, sessions_df, profiles_df, meta)
    return SimilarityStore(sessions=sessions_df, profiles=profiles_df, meta=meta), paths


def parse_nearest(nearest_json: str) -> list[dict[str, Any]]:
    """Urai kolom `nearest_json` menjadi daftar dict `{date, day_name, distance}`."""
    if not nearest_json:
        return []
    try:
        parsed = json.loads(nearest_json)
    except ValueError:
        return []
    return [item for item in parsed if isinstance(item, dict)] if isinstance(parsed, list) else []


def pct_opacity(value: float, *, low: float = 0.08, high: float = 0.80) -> float:
    """Peta nilai rasio [0, 1] ke opacity satu warna (tertinggi = paling pekat; tanpa merah/hijau)."""
    if not math.isfinite(value):
        return low
    clipped = min(max(float(value), 0.0), 1.0)
    return round(low + clipped * (high - low), 3)


def select_session_view(
    store: SimilarityStore,
    target_date: str = "",
    *,
    top_k: int = DEFAULT_K,
    history_bars: int = 120,
) -> dict[str, Any]:
    """Siapkan seluruh data murni untuk halaman 'Kemiripan profil' pada tanggal sesi terpilih.

    Bila `target_date` kosong atau tidak ditemukan, memilih sesi terbaru yang tersedia di store.
    Semua waktu ditampilkan sebagai sesi harian yang mulai 08.00 WITA (= 00.00 UTC).
    """
    sdf = store.sessions.reset_index(drop=True)
    pdf = store.profiles.reset_index(drop=True)
    if sdf.empty or pdf.empty:
        return {}

    dates = sdf["date"].astype(str).tolist()
    if target_date in dates:
        pos = dates.index(target_date)
    else:
        pos = len(dates) - 1

    row = sdf.iloc[pos]
    chosen_date = str(row["date"])
    bin_cols = [c for c in pdf.columns if c.startswith("bin_")]
    n_bins = len(bin_cols)
    bin_centers_pct = [round((b + 0.5) * 100.0 / n_bins, 2) for b in range(n_bins)]

    prof_lookup = dict(zip(pdf["date"].astype(str).tolist(), pdf[bin_cols].to_numpy(dtype=float), strict=True))
    target_profile = prof_lookup[chosen_date].tolist()

    k_use = max(1, int(top_k))
    nearest_raw = parse_nearest(str(row["nearest_json"]))[:k_use]
    row_lookup = sdf.set_index("date")

    nearest_items: list[dict[str, Any]] = []
    for rank, item in enumerate(nearest_raw, start=1):
        ndate = str(item["date"])
        dist = float(item["distance"])
        sim = max(0.0, 1.0 - dist)
        n_low = float(row_lookup.loc[ndate, "low"]) if ndate in row_lookup.index else math.nan
        n_high = float(row_lookup.loc[ndate, "high"]) if ndate in row_lookup.index else math.nan
        n_vol = float(row_lookup.loc[ndate, "total_volume"]) if ndate in row_lookup.index else math.nan
        nearest_items.append(
            {
                "rank": rank,
                "date": ndate,
                "day_name": str(item.get("day_name", "")),
                "wita_label": f"{ndate} (mulai 08.00 WITA)",
                "distance": dist,
                "similarity": sim,
                "opacity": pct_opacity(sim),
                "low": n_low,
                "high": n_high,
                "range_pct": ((n_high - n_low) / n_low) if (math.isfinite(n_low) and n_low > 0) else math.nan,
                "total_volume": n_vol,
                "profile": prof_lookup[ndate].tolist() if ndate in prof_lookup else [],
            }
        )

    # Jendela riwayat novelty untuk grafik, memuat sesi terpilih di bagian akhir jendela.
    bars_use = max(10, int(history_bars))
    end_idx = min(len(sdf), max(pos + 1, min(len(sdf), pos + bars_use // 5)))
    start_idx = max(0, end_idx - bars_use)
    hist_slice = sdf.iloc[start_idx:end_idx]

    return {
        "date": chosen_date,
        "day_name": str(row["day_name"]),
        "wita_label": f"{row['day_name']}, {chosen_date} (mulai 08.00 WITA)",
        "low": float(row["low"]),
        "high": float(row["high"]),
        "total_volume": float(row["total_volume"]),
        "novelty_dist": float(row["novelty_dist"]),
        "novelty_pct": float(row["novelty_pct"]),
        "novelty_pct_same_day": float(row["novelty_pct_same_day"]),
        "same_day_novelty_dist": float(row["same_day_novelty_dist"]),
        "same_day_novelty_pct": float(row["same_day_novelty_pct"]),
        "novelty_opacity": pct_opacity(float(row["novelty_pct"])),
        "same_day_opacity": pct_opacity(float(row["novelty_pct_same_day"])),
        "bin_centers_pct": bin_centers_pct,
        "target_profile": target_profile,
        "nearest": nearest_items,
        "history_dates": hist_slice["date"].astype(str).tolist(),
        "history_days": hist_slice["day_name"].astype(str).tolist(),
        "history_novelty_dist": [float(v) for v in hist_slice["novelty_dist"].tolist()],
        "history_novelty_pct": [float(v) for v in hist_slice["novelty_pct"].tolist()],
        "history_novelty_pct_same_day": [float(v) for v in hist_slice["novelty_pct_same_day"].tolist()],
        "meta": dict(store.meta),
    }
