"""Pembaca keluaran ML volatilitas (M5 / tab ML) untuk halaman Execution.

Kegunaan: membaca berkas perkiraan volatilitas yang sudah tersimpan (`forecasts.parquet` dari M5, atau jatuh
ke `result.parquet` dari tab Machine Learning) dan menyiapkan isian untuk SATU sesi yang sedang berjalan.
Modul ini TIDAK melatih ulang model, TIDAK memakai jaringan, TIDAK mengeluarkan deret historis atau metrik
evaluasi, dan TIDAK pernah menampilkan angka dari rentang holdout (1 Mei-25 Des 2026).

Semua model di sini menebak BESAR gerakan sesi (00.00 UTC / 08.00 WITA sampai 08.00 WITA esok hari), bukan
arah harga. Conformal gagal lulus penilaian M5, sehingga batas atas gerak yang dipakai adalah batas awal 90%.
"""

from __future__ import annotations

import math
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .._3_backtest_n_optimizing.bars import DEFAULT_DATA_DIR
from .._3_backtest_n_optimizing.holdout import PROJECT_HOLDOUT, HoldoutPolicy
from . import session_view as sv

DAY_MS = 86_400_000
FORECASTS_FILE = "forecasts.parquet"
RESULT_FILE = "result.parquet"

STATUS_OK = "ok"
STATUS_MISSING = "missing"
STATUS_STALE = "stale"
STATUS_CORRUPT = "corrupt"
STATUS_HOLDOUT = "holdout"
STATUS_NO_OPEN = "no_open"

STATUS_LABELS: dict[str, str] = {
    STATUS_OK: "Tersedia",
    STATUS_STALE: "Perkiraan usang",
    STATUS_MISSING: "Belum ada berkas",
    STATUS_CORRUPT: "Berkas rusak",
    STATUS_HOLDOUT: "Rentang holdout",
    STATUS_NO_OPEN: "Awal session tidak ada",
}

NO_OPEN_MESSAGE = "Awal session tidak ada di data, garis batas tidak digambar."

USAGE_TEXT: dict[str, str] = {
    "kegunaan": (
        "Memperkirakan BESAR rentang gerak harga (tinggi dikurangi rendah) untuk satu sesi berjalan "
        "(08.00 WITA sampai 08.00 WITA esok hari), bukan arah naik atau turun."
    ),
    "cara_baca": (
        "Tebakan range = perkiraan gabungan HAR-X + LightGBM. 'Sudah X% dari tebakan' membandingkan rentang yang "
        "sudah terjadi hari ini terhadap tebakan. Batas atas gerak (90%, batas awal) menunjukkan jarak terjauh "
        "wajar dari harga buka sesi; dua garis putus-putus di chart (bila dinyalakan) adalah batas besar gerak, "
        "BUKAN target harga atau sinyal beli/jual."
    ),
    "batasan": (
        "Tidak menebak arah harga. Membaca berkas yang sudah tersimpan tanpa melatih ulang; bila bukan untuk sesi "
        "hari ini akan ditandai 'perkiraan usang' dan garis tidak digambar. Kalibrasi conformal gagal lulus "
        "penilaian M5, sehingga batas awal (sebelum conformal) yang tetap dipakai. Kejutan berita tetap bisa "
        "menembus batas."
    ),
}

_M5_RANGE_COLS = ("Gabungan HAR-X + LightGBM", "HAR-X")
_TAB_RANGE_COLS = ("pred|Perkiraan", "pred|HAR-X")

# Cache sederhana (path -> (size, mtime_ns, DataFrame)) agar pembacaan 1 detik sekali tidak membuka parquet ulang.
_PARQUET_CACHE: dict[str, tuple[int, int, pd.DataFrame]] = {}


def clear_cache() -> None:
    """Kosongkan cache pembacaan parquet. Dipakai di tes."""
    _PARQUET_CACHE.clear()


def session_date_utc(time_ms: int) -> str:
    """Tanggal sesi UTC (`YYYY-MM-DD`) untuk instan `time_ms` (milidetik epoch UTC).

    Satu sesi dimulai tepat 00.00 UTC (= 08.00 WITA) sampai sebelum 00.00 UTC esok hari.
    """
    return datetime.fromtimestamp(int(time_ms) / 1000.0, tz=UTC).strftime("%Y-%m-%d")


def _date_start_ms(session_date: str) -> int:
    parsed = datetime.strptime(session_date, "%Y-%m-%d").replace(tzinfo=UTC)
    return int(parsed.timestamp() * 1000)


def is_holdout_date(session_date: str, holdout: HoldoutPolicy | None = PROJECT_HOLDOUT) -> bool:
    """True bila tanggal sesi (`YYYY-MM-DD`, UTC) berada di dalam rentang holdout."""
    if holdout is None:
        return False
    try:
        start_ms = _date_start_ms(session_date)
    except ValueError:
        return False
    return holdout.overlaps(start_ms, start_ms + DAY_MS)


def _finite_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _truthy_flag(value: Any) -> bool:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return False
    return bool(value)


def session_stats_from_candles(
    candles: Sequence[Mapping[str, Any]],
    forming: Mapping[str, Any] | None = None,
    *,
    as_of_ms: int | None = None,
) -> dict[str, Any]:
    """Hitung harga buka, tinggi, rendah, dan range yang SUDAH terjadi pada sesi berjalan (tanpa look-ahead).

    Args:
        candles: Daftar candle tutup (masing-masing memuat `open_time` ms UTC, `open`, `high`, `low`).
        forming: Candle yang sedang berjalan saat ini (opsional).
        as_of_ms: Batas waktu maksimum (`open_time <= as_of_ms`). Bila diisi, candle sesudahnya diabaikan.

    Returns:
        Dict berisi `session_date` (UTC), `open_price`, `high_price`, `low_price`, `realized_range_price`,
        `realized_range_pct` (persen dari harga buka), dan `candle_count`.
    """
    items: list[tuple[int, float, float, float]] = []
    combined: list[Mapping[str, Any]] = list(candles)
    if forming is not None:
        combined.append(forming)

    for row in combined:
        open_time = row.get("open_time")
        if not isinstance(open_time, (int, float)) or isinstance(open_time, bool):
            continue
        ts = int(open_time)
        if as_of_ms is not None and ts > as_of_ms:
            continue
        o = _finite_float(row.get("open"))
        h = _finite_float(row.get("high"))
        lo = _finite_float(row.get("low"))
        if o is None or h is None or lo is None:
            continue
        items.append((ts, o, h, lo))

    if not items:
        return {
            "session_date": session_date_utc(as_of_ms) if as_of_ms is not None else None,
            "has_session_open": False,
            "open_price": None,
            "high_price": None,
            "low_price": None,
            "realized_range_price": None,
            "realized_range_pct": None,
            "candle_count": 0,
        }

    items.sort(key=lambda item: item[0])
    latest_ts = items[-1][0]
    day_start = (latest_ts // DAY_MS) * DAY_MS
    day_end = day_start + DAY_MS
    day_items = [item for item in items if day_start <= item[0] < day_end]

    has_session_open = bool(day_items) and day_items[0][0] == day_start
    if not has_session_open:
        return {
            "session_date": session_date_utc(latest_ts),
            "has_session_open": False,
            "open_price": None,
            "high_price": None,
            "low_price": None,
            "realized_range_price": None,
            "realized_range_pct": None,
            "candle_count": len(day_items),
        }

    open_price = day_items[0][1]
    high_price = max(item[2] for item in day_items)
    low_price = min(item[3] for item in day_items)
    realized_price = max(0.0, high_price - low_price)
    realized_pct = (realized_price / open_price) * 100.0 if open_price > 0 else None

    return {
        "session_date": session_date_utc(latest_ts),
        "has_session_open": True,
        "open_price": open_price,
        "high_price": high_price,
        "low_price": low_price,
        "realized_range_price": realized_price,
        "realized_range_pct": realized_pct,
        "candle_count": len(day_items),
    }


def resolve_forecast_path(
    symbol: str,
    *,
    data_dir: str | Path | None = None,
    path: str | Path | None = None,
) -> Path | None:
    """Cari berkas keluaran ML untuk `symbol`: cek `forecasts.parquet` (M5) dulu, lalu `result.parquet` (tab ML)."""
    if path is not None:
        return Path(path)
    root = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    vol_dir = root / symbol.upper() / "analysis" / "vol"
    for name in (FORECASTS_FILE, RESULT_FILE):
        candidate = vol_dir / name
        if candidate.is_file():
            return candidate
    return None


def _read_parquet_cached(path: Path) -> tuple[pd.DataFrame, int]:
    stat = path.stat()
    key = str(path.resolve())
    cached = _PARQUET_CACHE.get(key)
    mtime_ms = int(stat.st_mtime * 1000)
    if cached is not None and cached[0] == stat.st_size and cached[1] == stat.st_mtime_ns:
        return cached[2], mtime_ms
    df = pd.read_parquet(path)
    _PARQUET_CACHE[key] = (stat.st_size, stat.st_mtime_ns, df)
    return df, mtime_ms


def _empty_snapshot(
    *,
    status: str,
    symbol: str,
    session_date: str,
    message: str,
    source_file: str = "",
    created_ms: int | None = None,
    age_seconds: float | None = None,
    latest_date: str = "",
) -> dict[str, Any]:
    return {
        "status": status,
        "symbol": symbol.upper(),
        "session_date": session_date,
        "source_file": source_file,
        "created_ms": created_ms,
        "age_seconds": age_seconds,
        "latest_date": latest_date,
        "model_used": "",
        "range_pct": None,
        "range_price": None,
        "bound_pct": None,
        "conformal_bound_pct": None,
        "upper_bound_price": None,
        "lower_bound_price": None,
        "regime": None,
        "regime_prob_high_pct": None,
        "session_open": None,
        "realized_range_pct": None,
        "realized_range_price": None,
        "used_of_forecast_pct": None,
        "lines": [],
        "message": message,
    }


def _extract_format(df: pd.DataFrame) -> tuple[str, pd.Series] | None:
    """Kenali format berkas (`m5` atau `tab`) dan kembalikan seri `target_date` (`YYYY-MM-DD`)."""
    cols = set(df.columns)
    if "target_date" in cols and any(col in cols for col in _M5_RANGE_COLS):
        target = pd.to_datetime(df["target_date"], errors="coerce").dt.strftime("%Y-%m-%d")
        return "m5", target
    if "date" in cols and any(col in cols for col in _TAB_RANGE_COLS):
        dates = pd.to_datetime(df["date"], errors="coerce")
        target = (dates + pd.Timedelta(days=1)).dt.strftime("%Y-%m-%d")
        return "tab", target
    return None


def _pick_first_finite(row: pd.Series, columns: Sequence[str]) -> tuple[str, float | None]:
    for col in columns:
        if col in row.index:
            val = _finite_float(row[col])
            if val is not None:
                return col, val
    return "", None


def _extract_regime(row: pd.Series) -> tuple[str | None, float | None]:
    if "p_high_next" in row.index:
        prob = _finite_float(row["p_high_next"])
        if prob is not None and 0.0 <= prob <= 1.0:
            return ("Ramai" if prob >= 0.5 else "Tenang"), prob * 100.0
    if "state" in row.index:
        state = _finite_float(row["state"])
        if state is not None:
            return ("Ramai" if int(round(state)) >= 1 else "Tenang"), None
    return None, None


def load_session_ml_forecast(
    symbol: str,
    *,
    session_date: str,
    session_open: float | None = None,
    session_high: float | None = None,
    session_low: float | None = None,
    has_session_open: bool = True,
    data_dir: str | Path | None = None,
    path: str | Path | None = None,
    now_ms: int | None = None,
    holdout: HoldoutPolicy | None = PROJECT_HOLDOUT,
) -> dict[str, Any]:
    """Baca perkiraan volatilitas tersimpan untuk SATU sesi berjalan (`session_date` UTC `YYYY-MM-DD`).

    Args:
        symbol: Simbol instrumen, mis. `BTCUSDT`.
        session_date: Tanggal sesi berjalan dalam UTC (`YYYY-MM-DD`, mulai 08.00 WITA).
        session_open: Harga buka sesi berjalan (satuan harga, opsional).
        session_high: Harga tertinggi sesi berjalan sejauh ini (satuan harga, opsional).
        session_low: Harga terendah sesi berjalan sejauh ini (satuan harga, opsional).
        data_dir: Folder akar `_offline_data` (bawaan `DEFAULT_DATA_DIR`).
        path: Jalur berkas parquet eksplisit (opsional, untuk tes).
        now_ms: Waktu sekarang dalam milidetik epoch UTC (untuk hitung umur berkas; bawaan jam sistem).
        holdout: Aturan holdout. Tanggal di dalam rentang holdout selalu ditolak tanpa menampilkan angka.

    Returns:
        Dict siap olah untuk satu sesi saja, termasuk `lines` (kosong bila bukan `ok`).
    """
    sym = symbol.upper() if symbol else "BTCUSDT"
    try:
        _date_start_ms(session_date)
    except ValueError:
        return _empty_snapshot(
            status=STATUS_CORRUPT,
            symbol=sym,
            session_date=session_date,
            message=f"Tanggal sesi tidak sah: {session_date}.",
        )

    if is_holdout_date(session_date, holdout):
        label = holdout.label if holdout and holdout.label else "1 Mei-25 Des 2026"
        return _empty_snapshot(
            status=STATUS_HOLDOUT,
            symbol=sym,
            session_date=session_date,
            message=f"Tanggal sesi ({session_date}) berada di rentang holdout ({label}); perkiraan tidak ditampilkan.",
        )

    resolved = resolve_forecast_path(sym, data_dir=data_dir, path=path)
    if resolved is None or not resolved.is_file():
        return _empty_snapshot(
            status=STATUS_MISSING,
            symbol=sym,
            session_date=session_date,
            message=(
                f"Berkas tebakan ML untuk {sym} belum ditemukan "
                f"({FORECASTS_FILE} atau {RESULT_FILE} di _offline_data/{sym}/analysis/vol/)."
            ),
        )

    try:
        df, created_ms = _read_parquet_cached(resolved)
    except Exception:
        return _empty_snapshot(
            status=STATUS_CORRUPT,
            symbol=sym,
            session_date=session_date,
            source_file=resolved.name,
            message=f"Berkas {resolved.name} tidak bisa dibaca atau rusak.",
        )

    now_val = int(time.time() * 1000) if now_ms is None else int(now_ms)
    age_seconds = max(0.0, (now_val - created_ms) / 1000.0)

    if df.empty:
        return _empty_snapshot(
            status=STATUS_CORRUPT,
            symbol=sym,
            session_date=session_date,
            source_file=resolved.name,
            created_ms=created_ms,
            age_seconds=age_seconds,
            message=f"Berkas {resolved.name} kosong (tidak ada baris tebakan).",
        )

    detected = _extract_format(df)
    if detected is None:
        return _empty_snapshot(
            status=STATUS_CORRUPT,
            symbol=sym,
            session_date=session_date,
            source_file=resolved.name,
            created_ms=created_ms,
            age_seconds=age_seconds,
            message=f"Format kolom berkas {resolved.name} tidak dikenali sebagai keluaran M5 atau tab ML.",
        )

    fmt, target_dates = detected
    valid_dates = target_dates.dropna()
    latest_date = str(valid_dates.max()) if not valid_dates.empty else ""

    matches = df.loc[target_dates == session_date]
    if matches.empty:
        detail = (
            f"tebakan terbaru di berkas adalah untuk sesi {latest_date}" if latest_date else "tidak ada tanggal sah"
        )
        return _empty_snapshot(
            status=STATUS_STALE,
            symbol=sym,
            session_date=session_date,
            source_file=resolved.name,
            created_ms=created_ms,
            age_seconds=age_seconds,
            latest_date=latest_date,
            message=(
                f"Perkiraan usang: {detail}, bukan untuk sesi berjalan ({session_date}). "
                "Angka sesi lain tidak ditampilkan dan garis tidak digambar."
            ),
        )

    if not has_session_open:
        return _empty_snapshot(
            status=STATUS_NO_OPEN,
            symbol=sym,
            session_date=session_date,
            source_file=resolved.name,
            created_ms=created_ms,
            age_seconds=age_seconds,
            latest_date=latest_date,
            message=NO_OPEN_MESSAGE,
        )

    row = matches.iloc[-1]
    range_cols = _M5_RANGE_COLS if fmt == "m5" else _TAB_RANGE_COLS
    model_used, range_log = _pick_first_finite(row, range_cols)
    if range_log is None:
        return _empty_snapshot(
            status=STATUS_CORRUPT,
            symbol=sym,
            session_date=session_date,
            source_file=resolved.name,
            created_ms=created_ms,
            age_seconds=age_seconds,
            latest_date=latest_date,
            message=f"Baris tebakan untuk sesi {session_date} di {resolved.name} tidak memiliki nilai range yang sah.",
        )

    bound_col = "outer" if fmt == "m5" else "pred|outer"
    bound_log = _finite_float(row[bound_col]) if bound_col in row.index else None

    conformal_pct: float | None = None
    if fmt == "m5" and "outer_conformal" in row.index:
        calibrated = True if "outer_calibrated" not in row.index else _truthy_flag(row["outer_calibrated"])
        conf_log = _finite_float(row["outer_conformal"]) if calibrated else None
        if conf_log is not None:
            conformal_pct = math.exp(conf_log) * 100.0

    regime, regime_prob_high_pct = _extract_regime(row)

    range_fraction = math.exp(range_log)
    range_pct = range_fraction * 100.0

    open_val = _finite_float(session_open)
    if open_val is not None and open_val <= 0:
        open_val = None
    range_price = open_val * range_fraction if open_val is not None else None

    bound_pct: float | None = None
    upper_price: float | None = None
    lower_price: float | None = None
    lines: list[dict[str, Any]] = []
    if bound_log is not None:
        bound_fraction = math.exp(bound_log)
        bound_pct = bound_fraction * 100.0
        if open_val is not None:
            upper_price = open_val * (1.0 + bound_fraction)
            lower_price = max(0.0, open_val * (1.0 - bound_fraction))
            lines = [
                {
                    "kind": "ml_bound",
                    "price": upper_price,
                    "title": "Batas atas gerak ML (bukan target)",
                },
                {
                    "kind": "ml_bound",
                    "price": lower_price,
                    "title": "Batas bawah gerak ML (bukan target)",
                },
            ]

    high_val = _finite_float(session_high)
    low_val = _finite_float(session_low)
    realized_price: float | None = None
    realized_pct: float | None = None
    used_pct: float | None = None
    if open_val is not None and high_val is not None and low_val is not None and high_val >= low_val:
        realized_price = high_val - low_val
        realized_pct = (realized_price / open_val) * 100.0
        if range_pct > 0:
            used_pct = (realized_pct / range_pct) * 100.0

    return {
        "status": STATUS_OK,
        "symbol": sym,
        "session_date": session_date,
        "source_file": resolved.name,
        "created_ms": created_ms,
        "age_seconds": age_seconds,
        "latest_date": latest_date,
        "model_used": model_used.removeprefix("pred|"),
        "range_pct": range_pct,
        "range_price": range_price,
        "bound_pct": bound_pct,
        "conformal_bound_pct": conformal_pct,
        "upper_bound_price": upper_price,
        "lower_bound_price": lower_price,
        "regime": regime,
        "regime_prob_high_pct": regime_prob_high_pct,
        "session_open": open_val,
        "realized_range_pct": realized_pct,
        "realized_range_price": realized_price,
        "used_of_forecast_pct": used_pct,
        "lines": lines,
        "message": "",
    }


def load_ml_for_view(
    view: Mapping[str, Any],
    *,
    data_dir: str | Path | None = None,
    path: str | Path | None = None,
    now_ms: int | None = None,
    holdout: HoldoutPolicy | None = PROJECT_HOLDOUT,
) -> dict[str, Any]:
    """Baca perkiraan ML untuk sesi berjalan yang sedang tampil di `session_view.load_view`.

    Memakai `view["session_ohlc"]` (OHLC utuh satu hari UTC sebelum dipotong `max_bars`) bila tersedia,
    agar harga buka 00.00 UTC dan range berjalan tetap tepat meskipun jendela chart lebih pendek dari 1 hari.
    """
    identity = view.get("identity") or {}
    symbol = str(identity.get("symbol") or "BTCUSDT")
    ohlc = view.get("session_ohlc")
    if isinstance(ohlc, Mapping):
        stats: Mapping[str, Any] = ohlc
    else:
        candles = view.get("candles") or []
        forming = view.get("forming")
        stats = session_stats_from_candles(candles, forming)
    now_val = int(time.time() * 1000) if now_ms is None else int(now_ms)
    session_date = str(stats.get("session_date") or session_date_utc(now_val))
    return load_session_ml_forecast(
        symbol,
        session_date=session_date,
        session_open=_finite_float(stats.get("open_price")),
        session_high=_finite_float(stats.get("high_price")),
        session_low=_finite_float(stats.get("low_price")),
        has_session_open=bool(stats.get("has_session_open", False)),
        data_dir=data_dir,
        path=path,
        now_ms=now_val,
        holdout=holdout,
    )


def _format_age(age_seconds: float | None) -> str:
    if age_seconds is None or age_seconds < 0:
        return ""
    secs = int(age_seconds)
    if secs < 60:
        return f"umur {secs} detik"
    mins = secs // 60
    if mins < 60:
        return f"umur {mins} menit"
    hours = mins // 60
    if hours < 48:
        return f"umur {hours} jam"
    days = hours // 24
    return f"umur {days} hari"


def display_ml_fields(snapshot: Mapping[str, Any]) -> dict[str, str]:
    """Ubah hasil `load_session_ml_forecast` menjadi teks siap tampil di halaman Execution."""
    status = str(snapshot.get("status") or STATUS_MISSING)
    session_date = str(snapshot.get("session_date") or "-")
    source = str(snapshot.get("source_file") or "-")
    created_ms = snapshot.get("created_ms")
    age_text = _format_age(_finite_float(snapshot.get("age_seconds")))
    if isinstance(created_ms, (int, float)):
        wita_str = f"{sv.wita(created_ms)} WITA"
        created_text = f"{wita_str} ({age_text})" if age_text else wita_str
    else:
        created_text = "-"

    range_pct = _finite_float(snapshot.get("range_pct"))
    range_price = _finite_float(snapshot.get("range_price"))
    if range_pct is not None:
        range_text = f"{sv.num(range_pct, 2)}%"
        if range_price is not None:
            range_text = f"{range_text} ({sv.num(range_price, 2)})"
    else:
        range_text = "-"

    bound_pct = _finite_float(snapshot.get("bound_pct"))
    upper = _finite_float(snapshot.get("upper_bound_price"))
    lower = _finite_float(snapshot.get("lower_bound_price"))
    if bound_pct is not None:
        bound_text = f"±{sv.num(bound_pct, 2)}%"
        if lower is not None and upper is not None:
            bound_text = f"{bound_text} ({sv.num(lower, 2)} - {sv.num(upper, 2)})"
    else:
        bound_text = "-"

    conf_pct = _finite_float(snapshot.get("conformal_bound_pct"))
    if conf_pct is not None:
        conformal_text = f"±{sv.num(conf_pct, 2)}% (tidak dipakai, conformal gagal uji)"
    elif status == STATUS_OK:
        conformal_text = "- (tidak dipakai, conformal gagal uji)"
    else:
        conformal_text = "-"

    regime = snapshot.get("regime")
    prob_high = _finite_float(snapshot.get("regime_prob_high_pct"))
    if isinstance(regime, str) and regime:
        if prob_high is not None:
            regime_text = f"{regime} (peluang ramai {sv.num(prob_high, 0)}%)"
        else:
            regime_text = regime
    else:
        regime_text = "-"

    used_pct = _finite_float(snapshot.get("used_of_forecast_pct"))
    realized_pct = _finite_float(snapshot.get("realized_range_pct"))
    realized_price = _finite_float(snapshot.get("realized_range_price"))
    if used_pct is not None and realized_pct is not None:
        extra = f"{sv.num(realized_pct, 2)}%"
        if realized_price is not None:
            extra = f"{extra} / {sv.num(realized_price, 2)}"
        suffix = " (melewati tebakan)" if used_pct > 100.0 else ""
        progress_text = f"Sudah {sv.num(used_pct, 0)}% dari tebakan{suffix} ({extra})"
    else:
        progress_text = "-"

    return {
        "status": status,
        "status_label": STATUS_LABELS.get(status, status),
        "session_date": f"{session_date} (mulai 08.00 WITA)" if session_date != "-" else "-",
        "source": source,
        "created": created_text,
        "range_text": range_text,
        "bound_text": bound_text,
        "conformal_text": conformal_text,
        "regime_text": regime_text,
        "progress_text": progress_text,
        "message": str(snapshot.get("message") or ""),
    }
