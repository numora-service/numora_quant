"""Jarak Wasserstein-1 pada Volume Profile sesi harian untuk membandingkan bentuk sebaran volume.

Apa ini
    Setiap sesi harian (00.00 UTC / 08.00 WITA sampai hari berikutnya) punya sebaran volume
    di sepanjang rentang harga sesi tersebut. Modul ini menormalisasi harga ke posisi relatif
    [0, 1] (0 = low sesi, 1 = high sesi) dan total volume menjadi 1, lalu mengukur jarak
    Wasserstein-1 (Earth Mover's Distance) antar bentuk sesi.

    Secara intuitif, jarak Wasserstein-1 adalah "usaha minimum memindahkan tumpukan volume
    sesi pertama hingga berbentuk seperti sesi kedua": banyaknya massa yang dipindahkan dikali
    jarak perpindahannya di sumbu [0, 1]. Untuk dua distribusi 1D pada grid seragam B bin,
    rumusnya eksak: W_1(p, q) = (1 / B) * sum_i |CDF_p(i) - CDF_q(i)| (Peyre & Cuturi, 2019).

Mengapa dinormalisasi ke [0, 1] dan massa 1
    Tingkat harga BTC berubah jauh antar tahun, lebar range dan volume berbeda antar rezim
    maupun antar nama hari (akhir pekan vs hari kerja). Dengan memetakan harga ke [0, 1] dan
    volume ke total 1, perbedaan tingkat harga, lebar range, dan besar volume (termasuk efek
    nama hari) tidak ikut terukur; yang diukur murni BENTUK distribusi volume dalam sesi.

Kegunaan
    - Mencari sesi lampau yang bentuk Volume Profile-nya paling mirip sesi target (`nearest_sessions`).
    - Mengukur seberapa "tidak biasa" bentuk sesi target dibanding rata-rata beberapa sesi terakhir
      (`novelty`), beserta persentilnya terhadap riwayat secara kausal.
    - Membentuk matriks jarak antar sesi (`distance_matrix`) untuk analisis rezim atau pengelompokan
      (Horvath, Issa, Muguruza, 2021).

Cara membaca keluaran
    - `profile_distance(p, q)` berada di rentang [0, 1 - 1/B] (satuan: fraksi range sesi).
      0 berarti bentuk identik persis; makin besar berarti massa volume terkonsentrasi di posisi
      range yang makin berjauhan (misalnya profil condong bawah vs condong atas).
    - `novelty`: `distance` makin besar berarti bentuk sesi makin menyimpang dari rata-rata `window`
      sesi sebelumnya. `percentile` berada di [0, 1]; nilai 0,90 berarti lebih tidak biasa dari
      90% sesi lampau yang punya riwayat cukup.

Batasan
    - Kemiripan bentuk profile BUKAN ramalan arah harga; sesi yang bentuknya mirip belum tentu
      diikuti gerak harga yang sama esok hari.
    - Normalisasi sengaja membuang informasi lebar range dan besar volume absolut; untuk konteks
      volatilitas, gabungkan dengan metrik range atau rezim HMM.
    - Belum diuji sebagai strategi pada data asli proyek. Tidak ada klaim keuntungan.

Rujukan
    - Peyre & Cuturi (2019), Computational Optimal Transport, https://arxiv.org/abs/1803.00567
    - Horvath, Issa, Muguruza (2021), Clustering Market Regimes using the Wasserstein Distance,
      https://arxiv.org/abs/2110.11848
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.spatial.distance import cdist

# 50 bin berarti tiap bin selebar 2% range sesi: cukup halus menangkap bentuk umum (P, b, D, B)
# tanpa membuat matriks jarak terlalu berat atau berisik oleh celah antar candle 1 menit.
DEFAULT_BINS = 50
_DAY_MS = 86_400_000
_MASS_TOL = 1e-6


@dataclass(frozen=True)
class SessionProfile:
    """Profile volume ternormalisasi untuk satu sesi harian (00.00 UTC / 08.00 WITA).

    date: tanggal sesi UTC format ISO 'YYYY-MM-DD' (dipakai untuk urutan kausal).
    profile: array 1D probabilitas pada grid seragam [0, 1] (nonnegatif, jumlah = 1).
    low: harga terendah sesi asli (satuan harga).
    high: harga tertinggi sesi asli (satuan harga).
    total_volume: total volume sesi asli (satuan volume).
    """

    date: str
    profile: np.ndarray
    low: float
    high: float
    total_volume: float


@dataclass(frozen=True)
class NearestMatch:
    """Satu sesi lampau yang bentuk profilenya paling mirip dengan sesi target.

    date: tanggal sesi lampau (UTC 'YYYY-MM-DD'), selalu lebih awal dari target.
    distance: jarak Wasserstein-1 terhadap target (satuan: fraksi range sesi, [0, 1]).
    profile: array 1D profile ternormalisasi sesi lampau tersebut.
    """

    date: str
    distance: float
    profile: np.ndarray


@dataclass(frozen=True)
class NoveltyResult:
    """Ukuran ketidakbiasaan bentuk profile sesi target terhadap riwayat sebelumnya (kausal).

    distance: jarak Wasserstein-1 target ke profile rata-rata `window` sesi sebelum target ([0, 1]).
    percentile: proporsi nilai novelty kausal lampau yang <= `distance` ([0, 1]); nan bila belum
        ada riwayat novelty sebelumnya (jumlah sesi lampau tepat sama dengan `window`).
    n_history: jumlah nilai novelty lampau yang dipakai menghitung persentil.
    reference_profile: profile rata-rata `window` sesi terakhir sebelum target (jumlah = 1).
    """

    distance: float
    percentile: float
    n_history: int
    reference_profile: np.ndarray


def _validate_int(value: object, name: str, *, minimum: int) -> int:
    """Pastikan parameter bilangan bulat (bukan bool) dan >= minimum."""
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        raise ValueError(f"{name} harus bilangan bulat.")
    ival = int(value)
    if ival < minimum:
        raise ValueError(f"{name} minimal {minimum}, bukan {ival}.")
    return ival


def _validate_profile(profile: object, name: str = "profile") -> np.ndarray:
    """Pastikan array 1D distribusi probabilitas sah: terhingga, nonnegatif, jumlah 1."""
    arr = np.asarray(profile, dtype=float)
    if arr.ndim != 1 or arr.size < 2:
        raise ValueError(f"{name} harus array 1 dimensi dengan minimal 2 bin.")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} berisi NaN atau inf.")
    if np.any(arr < -_MASS_TOL):
        raise ValueError(f"{name} tidak boleh berisi nilai negatif.")
    arr = np.maximum(arr, 0.0)
    total = float(arr.sum())
    if not math.isclose(total, 1.0, rel_tol=0.0, abs_tol=_MASS_TOL):
        raise ValueError(f"Jumlah massa {name} harus 1, bukan {total:.6f}.")
    return arr / total


def _parse_date_key(date_str: str) -> dt.date:
    """Ubah string tanggal ISO 'YYYY-MM-DD' menjadi objek date untuk perbandingan kronologis."""
    if not isinstance(date_str, str):
        raise ValueError(f"Tanggal sesi harus string ISO 'YYYY-MM-DD', bukan {type(date_str).__name__}.")
    try:
        return dt.date.fromisoformat(date_str)
    except ValueError as exc:
        raise ValueError(f"Tanggal sesi tidak sah: {date_str!r}. Gunakan format 'YYYY-MM-DD'.") from exc


def normalize_profile(
    prices: Sequence[float] | np.ndarray,
    volumes: Sequence[float] | np.ndarray,
    *,
    low: float | None = None,
    high: float | None = None,
    bins: int = DEFAULT_BINS,
) -> np.ndarray:
    """Normalisasi profile volume sesi menjadi distribusi pada posisi relatif [0, 1] dengan massa 1.

    Harga dipetakan ke u = (harga - low) / (high - low), sehingga 0 adalah low sesi dan 1 adalah
    high sesi. Volume dijumlahkan per bin seragam pada [0, 1] lalu dibagi total volume. Dengan
    normalisasi ini, perbedaan tingkat harga, lebar range, dan besar volume antar hari (termasuk
    efek nama hari seperti akhir pekan vs hari kerja) hilang; yang tersisa hanya BENTUK distribusi.

    Args:
        prices: deret 1D tingkat harga (satuan harga).
        volumes: deret 1D volume pada tiap tingkat harga (nonnegatif, total > 0).
        low: batas bawah range sesi (satuan harga). Bila None, memakai nilai minimum `prices`.
        high: batas atas range sesi (satuan harga). Bila None, memakai nilai maksimum `prices`.
        bins: jumlah bin seragam pada [0, 1] (minimal 2, bawaan 50).

    Returns:
        Array float64 sepanjang `bins` yang nonnegatif dan berjumlah 1,0.
    """
    n_bins = _validate_int(bins, "bins", minimum=2)
    p = np.asarray(prices, dtype=float)
    v = np.asarray(volumes, dtype=float)
    if p.ndim != 1 or v.ndim != 1:
        raise ValueError("prices dan volumes harus array 1 dimensi.")
    if p.size == 0 or p.size != v.size:
        raise ValueError("prices dan volumes harus tak kosong dan sama panjang.")
    if not np.all(np.isfinite(p)) or not np.all(np.isfinite(v)):
        raise ValueError("prices dan volumes tidak boleh berisi NaN atau inf.")
    if np.any(v < 0.0):
        raise ValueError("volumes tidak boleh negatif.")
    total_vol = float(v.sum())
    if not total_vol > 0.0:
        raise ValueError("Total volume harus lebih besar dari nol.")

    lo = float(np.min(p)) if low is None else float(low)
    hi = float(np.max(p)) if high is None else float(high)
    if not (math.isfinite(lo) and math.isfinite(hi)):
        raise ValueError("low dan high harus terhingga.")
    span = hi - lo
    if not span > 0.0:
        raise ValueError(f"Range sesi harus positif (high={hi} harus > low={lo}).")

    tol = 1e-12 * span
    if np.any(p < lo - tol) or np.any(p > hi + tol):
        raise ValueError("Ada nilai prices di luar rentang [low, high].")

    u = np.clip((p - lo) / span, 0.0, 1.0)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    hist, _ = np.histogram(u, bins=edges, weights=v)
    hist_sum = float(hist.sum())
    if not hist_sum > 0.0:
        raise ValueError("Total volume pada bin nol.")
    return np.asarray(hist, dtype=float) / hist_sum


def profile_distance(p: Sequence[float] | np.ndarray, q: Sequence[float] | np.ndarray) -> float:
    """Hitung jarak Wasserstein-1 antara dua profile ternormalisasi pada grid [0, 1] yang sama.

    Pada grid seragam B bin dengan pusat c_i = (i + 0,5) / B, jarak Wasserstein-1 eksak sama dengan
    (1 / B) * sum_i |CDF_p(i) - CDF_q(i)|. Satuan: fraksi range sesi dalam [0, 1 - 1/B].
    """
    arr_p = _validate_profile(p, "p")
    arr_q = _validate_profile(q, "q")
    if arr_p.size != arr_q.size:
        raise ValueError(f"Jumlah bin p ({arr_p.size}) dan q ({arr_q.size}) harus sama.")
    cdf_p = np.cumsum(arr_p)
    cdf_q = np.cumsum(arr_q)
    return float(np.sum(np.abs(cdf_p - cdf_q)) / arr_p.size)


def distance_matrix(profiles: Sequence[Sequence[float] | np.ndarray] | np.ndarray) -> np.ndarray:
    """Hitung matriks jarak Wasserstein-1 berpasangan (M x M) untuk kumpulan profile ternormalisasi.

    Masukan berupa array 2D (M, B) atau daftar M profile 1D dengan jumlah bin B yang sama.
    Keluaran matriks simetris nonnegatif dengan diagonal persis 0,0 (satuan: fraksi range sesi).
    """
    arr = np.asarray(profiles, dtype=float)
    if arr.ndim != 2 or arr.shape[0] == 0 or arr.shape[1] < 2:
        raise ValueError("profiles harus berbentuk 2D (M, B) dengan M >= 1 dan B >= 2.")
    if not np.all(np.isfinite(arr)):
        raise ValueError("profiles berisi NaN atau inf.")
    if np.any(arr < -_MASS_TOL):
        raise ValueError("profiles tidak boleh berisi nilai negatif.")
    arr = np.maximum(arr, 0.0)
    sums = arr.sum(axis=1)
    if not np.all(np.isclose(sums, 1.0, rtol=0.0, atol=_MASS_TOL)):
        raise ValueError("Setiap baris profiles harus berjumlah 1.")
    arr = arr / sums[:, None]

    cdfs = np.cumsum(arr, axis=1)
    mat = cdist(cdfs, cdfs, metric="cityblock") / arr.shape[1]
    np.fill_diagonal(mat, 0.0)
    return np.asarray(mat, dtype=float)


def _causal_past(history: Sequence[SessionProfile], target: SessionProfile) -> list[SessionProfile]:
    """Ambil hanya sesi di `history` yang tanggalnya strictly < target.date, urut kronologis.

    Sesi pada atau sesudah target.date dibuang agar tidak pernah ada look-ahead. Tanggal duplikat
    pada riwayat lampau ditolak karena membuat definisi urutan jendela ambigu.
    """
    target_key = _parse_date_key(target.date)
    target_prof = _validate_profile(target.profile, "target.profile")
    n_bins = target_prof.size

    keyed: list[tuple[dt.date, SessionProfile]] = []
    seen: set[dt.date] = set()
    for item in history:
        key = _parse_date_key(item.date)
        if key >= target_key:
            continue
        if key in seen:
            raise ValueError(f"Tanggal sesi duplikat di history: {item.date!r}.")
        prof = _validate_profile(item.profile, f"history[{item.date}].profile")
        if prof.size != n_bins:
            raise ValueError(f"Jumlah bin history[{item.date}] ({prof.size}) tidak sama dengan target ({n_bins}).")
        seen.add(key)
        keyed.append((key, item))
    keyed.sort(key=lambda pair: pair[0])
    return [pair[1] for pair in keyed]


def nearest_sessions(
    history: Sequence[SessionProfile],
    target: SessionProfile,
    k: int = 5,
) -> list[NearestMatch]:
    """Cari paling banyak `k` sesi lampau yang bentuk profilenya paling mirip dengan `target`.

    Kausal: hanya sesi di `history` dengan tanggal strictly sebelum `target.date` yang dipakai;
    sesi pada atau sesudah `target.date` otomatis dibuang. Hasil diurutkan dari jarak terkecil
    (bila seri, tanggal lebih awal didahulukan).
    """
    k_int = _validate_int(k, "k", minimum=1)
    past = _causal_past(history, target)
    if not past:
        raise ValueError("Tidak ada sesi lampau sebelum target.date di history.")

    target_prof = _validate_profile(target.profile, "target.profile")
    target_cdf = np.cumsum(target_prof)
    past_cdfs = np.cumsum(np.vstack([_validate_profile(s.profile) for s in past]), axis=1)
    dists = np.sum(np.abs(past_cdfs - target_cdf[None, :]), axis=1) / target_prof.size

    # Urutkan berdasarkan (jarak, tanggal) agar deterministik saat jarak sama persis.
    order = sorted(range(len(past)), key=lambda i: (float(dists[i]), past[i].date))
    top = order[: min(k_int, len(past))]
    return [
        NearestMatch(
            date=past[i].date,
            distance=float(dists[i]),
            profile=np.asarray(past[i].profile, dtype=float).copy(),
        )
        for i in top
    ]


def novelty(
    history: Sequence[SessionProfile],
    target: SessionProfile,
    window: int = 20,
) -> NoveltyResult:
    """Hitung seberapa tidak biasa bentuk `target` dibanding rata-rata `window` sesi sebelumnya.

    Profile acuan adalah rata-rata per bin dari `window` sesi terakhir sebelum `target.date`
    (distribusi sah dengan massa total 1). `distance` adalah jarak Wasserstein-1 target ke
    profile acuan itu. `percentile` adalah posisi `distance` terhadap riwayat nilai novelty
    kausal sesi-sesi lampau di `history` (masing-masing juga hanya memakai `window` sesi
    sebelum dirinya sendiri).

    Sesi di `history` dengan tanggal >= `target.date` dibuang secara otomatis (tanpa look-ahead).
    """
    w = _validate_int(window, "window", minimum=1)
    past = _causal_past(history, target)
    if len(past) < w:
        raise ValueError(f"Sesi lampau kurang dari window: ada {len(past)}, butuh minimal {w}.")

    target_prof = _validate_profile(target.profile, "target.profile")
    n_bins = target_prof.size
    mat = np.vstack([_validate_profile(s.profile) for s in past])  # (M, B), urut kronologis

    # Hitung semua profile rata-rata jendela lewat jalur yang persis sama (tanpa prefix-sum drift)
    # agar target_dist dan hist_dists bebas selisih pembulatan ±1e-16 saat jarak secara matematis sama.
    windows = np.lib.stride_tricks.sliding_window_view(mat, w, axis=0)  # (M - w + 1, B, w)
    ref_profs = np.mean(windows, axis=2)  # (M - w + 1, B)
    ref_profs = ref_profs / ref_profs.sum(axis=1, keepdims=True)

    ref_prof = ref_profs[-1].copy()
    target_dist = profile_distance(target_prof, ref_prof)

    m = mat.shape[0]
    n_hist = m - w
    if n_hist == 0:
        return NoveltyResult(
            distance=target_dist,
            percentile=math.nan,
            n_history=0,
            reference_profile=ref_prof,
        )

    cdfs = np.cumsum(mat[w:m], axis=1)
    hist_ref_cdfs = np.cumsum(ref_profs[:-1], axis=1)
    hist_dists = np.sum(np.abs(cdfs - hist_ref_cdfs), axis=1) / n_bins
    pct = float(np.mean(hist_dists <= target_dist + 1e-12))

    return NoveltyResult(
        distance=target_dist,
        percentile=pct,
        n_history=n_hist,
        reference_profile=ref_prof,
    )


def _extract_utc_dates(candles: pd.DataFrame) -> np.ndarray:
    """Ambil string tanggal sesi UTC ('YYYY-MM-DD', mulai 00.00 UTC / 08.00 WITA) per baris."""
    if "open_time" in candles.columns:
        raw = candles["open_time"]
        if raw.isna().any():
            raise ValueError("Kolom 'open_time' berisi NaN atau nilai kosong.")
        try:
            ot_float = raw.to_numpy(dtype=float)
        except (TypeError, ValueError) as exc:
            raise ValueError("Kolom 'open_time' harus berupa angka epoch milidetik UTC.") from exc
        if not np.all(np.isfinite(ot_float)):
            raise ValueError("Kolom 'open_time' berisi NaN atau inf.")
        ot = ot_float.astype("int64")
        days = ot // _DAY_MS
        # Konversi unik saja agar cepat untuk jutaan baris.
        unique_days, inv = np.unique(days, return_inverse=True)
        try:
            labels = np.array(
                [pd.Timestamp(int(d) * _DAY_MS, unit="ms", tz="UTC").strftime("%Y-%m-%d") for d in unique_days],
                dtype=object,
            )
        except (OverflowError, ValueError, pd.errors.OutOfBoundsDatetime) as exc:
            raise ValueError("Kolom 'open_time' berisi timestamp di luar rentang yang sah.") from exc
        return labels[inv]
    if "datetime" in candles.columns:
        try:
            ts = pd.to_datetime(candles["datetime"], utc=True)
        except (TypeError, ValueError, pd.errors.OutOfBoundsDatetime) as exc:
            raise ValueError("Kolom 'datetime' berisi nilai waktu yang tidak sah.") from exc
        if ts.isna().any():
            raise ValueError("Kolom 'datetime' berisi NaT atau nilai kosong.")
        return ts.dt.strftime("%Y-%m-%d").to_numpy(dtype=object)
    raise ValueError("DataFrame candle wajib memiliki kolom 'open_time' (epoch ms UTC) atau 'datetime'.")


def _spread_candles_to_bins(
    lows: np.ndarray,
    highs: np.ndarray,
    volumes: np.ndarray,
    session_low: float,
    session_high: float,
    n_bins: int,
) -> np.ndarray:
    """Sebar volume tiap candle secara merata pada rentang [low, high] ke `n_bins` bin seragam.

    Untuk candle dengan high > low, porsi volume yang masuk ke bin j sebanding dengan panjang
    irisan [low, high] dan interval bin j. Untuk candle datar (high == low), seluruh volumenya
    masuk ke satu bin yang memuat harga tersebut. Total volume selalu terjaga persis.
    """
    edges = np.linspace(session_low, session_high, n_bins + 1)
    bin_lo = edges[:-1]
    bin_hi = edges[1:]
    span = session_high - session_low

    hist = np.zeros(n_bins, dtype=float)
    widths = highs - lows
    pos_vol = volumes > 0.0

    # Candle datar (high == low): seluruh volume ke bin tempat harga berada.
    flat = pos_vol & (widths == 0.0)
    if np.any(flat):
        u_flat = np.clip((lows[flat] - session_low) / span, 0.0, 1.0)
        idx = np.minimum((u_flat * n_bins).astype(np.int64), n_bins - 1)
        np.add.at(hist, idx, volumes[flat])

    # Candle dengan rentang positif: overlap eksak terhadap tiap bin.
    ranged = pos_vol & (widths > 0.0)
    if np.any(ranged):
        c_lo = lows[ranged, None]
        c_hi = highs[ranged, None]
        overlap = np.maximum(0.0, np.minimum(c_hi, bin_hi[None, :]) - np.maximum(c_lo, bin_lo[None, :]))
        weights = overlap / widths[ranged, None]
        hist += np.sum(weights * volumes[ranged, None], axis=0)

    total = float(hist.sum())
    return hist / total


def session_profiles_from_candles(
    candles: pd.DataFrame,
    *,
    bins: int = DEFAULT_BINS,
    min_bars: int = 1,
) -> list[SessionProfile]:
    """Bangun daftar `SessionProfile` ternormalisasi per sesi harian dari candle 1 menit.

    Batas sesi mengikuti aturan proyek: satu hari UTC (00.00 UTC sampai 23.59 UTC, sama dengan
    08.00 WITA sampai 07.59 WITA esok hari).

    Aturan sebar volume: tiap candle menyebarkan volumenya secara merata pada rentang [low, high]
    (irisan proporsional terhadap tepi bin), sejalan dengan mode fallback OHLCV di `_tpo_compute.py`
    tetapi eksak pada grid [0, 1]. Candle datar (high == low) memasukkan seluruh volumenya ke bin
    tempat harga itu berada. Sesi dengan jumlah candle < `min_bars`, range nol, atau total volume
    nol dilewati.

    Args:
        candles: DataFrame berkolom `high`, `low`, `volume`, serta `open_time` (ms UTC) atau `datetime`.
        bins: jumlah bin seragam pada [0, 1] (minimal 2, bawaan 50).
        min_bars: jumlah minimal candle agar sesi dianggap lengkap (minimal 1, bawaan 1).

    Returns:
        Daftar `SessionProfile` urut kronologis berdasarkan tanggal UTC.
    """
    n_bins = _validate_int(bins, "bins", minimum=2)
    min_b = _validate_int(min_bars, "min_bars", minimum=1)
    required = ("low", "high", "volume")
    missing = [col for col in required if col not in candles.columns]
    if missing:
        raise ValueError(f"Kolom candle tidak lengkap: {missing}.")
    if candles.empty:
        return []

    lows_all = candles["low"].to_numpy(dtype=float)
    highs_all = candles["high"].to_numpy(dtype=float)
    vols_all = candles["volume"].to_numpy(dtype=float)
    if not (np.all(np.isfinite(lows_all)) and np.all(np.isfinite(highs_all)) and np.all(np.isfinite(vols_all))):
        raise ValueError("Kolom low, high, atau volume berisi NaN atau inf.")
    if np.any(highs_all < lows_all):
        raise ValueError("Ada candle dengan high < low.")
    if np.any(vols_all < 0.0):
        raise ValueError("Ada candle dengan volume negatif.")

    dates = _extract_utc_dates(candles)
    results: list[SessionProfile] = []
    for date_str in sorted(set(dates.tolist())):
        mask = dates == date_str
        if int(np.count_nonzero(mask)) < min_b:
            continue
        s_lows = lows_all[mask]
        s_highs = highs_all[mask]
        s_vols = vols_all[mask]
        session_low = float(np.min(s_lows))
        session_high = float(np.max(s_highs))
        total_vol = float(np.sum(s_vols))
        if not (session_high > session_low and total_vol > 0.0):
            continue
        prof = _spread_candles_to_bins(s_lows, s_highs, s_vols, session_low, session_high, n_bins)
        results.append(
            SessionProfile(
                date=str(date_str),
                profile=prof,
                low=session_low,
                high=session_high,
                total_volume=total_vol,
            )
        )
    return results
