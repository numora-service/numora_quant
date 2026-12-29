"""Pemuat data ringan untuk chart research.

Chart bulanan memakai candle ``futures/1d``; data 1m hanya dimuat untuk hari yang
dipilih. Candle harian Binance (00:00 UTC) = candle 08:00 WITA, sama dengan resampler 8h.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd

from numora_quant._quant_core_calculation._1_data_n_research.io.binance_api import BinanceAPI
from numora_quant._quant_core_calculation._1_data_n_research.io.parquet_store import (
    ParquetStore,
    files_in_window,
)
from numora_quant._quant_core_calculation._1_data_n_research.normalize.schema import (
    add_deterministic_features,
    validate_ohlcv,
)

UI_TZ = "Asia/Makassar"
_STEP = {"1m": pd.Timedelta(minutes=1), "1d": pd.Timedelta(days=1)}


def _now() -> pd.Timestamp:
    return pd.Timestamp.now(tz="UTC")


def file_stamp(data_dir, symbol: str, timeframe: str, start, end) -> tuple[int, int]:
    """(jumlah file, mtime terbaru) — berubah bila data lokal di rentang itu berubah."""
    folder = ParquetStore(data_dir=Path(data_dir)).folder(symbol, "futures", timeframe)
    stats = [fp.stat() for fp in files_in_window(folder, start, end)]
    return len(stats), max((s.st_mtime_ns for s in stats), default=0)


def _utc(df: pd.DataFrame, start, end) -> pd.DataFrame:
    if df.empty:
        return df
    df = df.copy()
    df["datetime"] = pd.to_datetime(df["datetime"], utc=True).astype("datetime64[ms, UTC]")
    return df[(df["datetime"] >= start) & (df["datetime"] <= end)]


def _expected(timeframe: str, start, end) -> int:
    """Jumlah candle yang seharusnya sudah ada (periode masa depan tidak dihitung)."""
    last = min(end, _now())
    return 0 if last < start else int((last - start) // _STEP[timeframe]) + 1


def _read_local(data_dir, symbol: str, timeframe: str, start, end) -> pd.DataFrame:
    store = ParquetStore(data_dir=Path(data_dir))
    return _utc(store.read_range(symbol, timeframe, start, end, derivative="futures"), start, end)


def _download(data_dir, symbol: str, timeframe: str, start, end) -> pd.DataFrame:
    """Ambil dari Binance; hanya candle yang sudah tutup yang disimpan ke parquet."""
    try:
        new = BinanceAPI().fetch_klines(symbol, timeframe, start, end, derivative="futures")
        if new.empty:
            return new
        new = _utc(new, start, end)
        # candle yang belum tutup tidak disimpan supaya tidak membeku di parquet
        closed = new[new["datetime"] + _STEP[timeframe] <= _now()]
        if not closed.empty:
            ParquetStore(data_dir=Path(data_dir)).upsert(closed, symbol, timeframe, derivative="futures")
        return new
    except Exception as e:  # offline / API diblokir: pakai data lokal
        print(f"[chart_loader] gagal unduh {symbol} {timeframe} {start:%Y-%m-%d}: {e}")
        return pd.DataFrame()


def _merge(old: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    """Gabung per waktu; baris dari ``new`` menang."""
    frames = [f for f in (old, new) if not f.empty]
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames)
    return df.drop_duplicates("datetime", keep="last").sort_values("datetime").reset_index(drop=True)


def _to_ui(df: pd.DataFrame) -> pd.DataFrame:
    if not df.empty:
        df = df.copy()
        df["datetime"] = pd.to_datetime(df["datetime"], utc=True).dt.tz_convert(UI_TZ)
    return df


def _load_day(data_dir: str, symbol: str, start, end) -> pd.DataFrame:
    """1m lokal dulu; bila kurang lengkap atau harinya masih berjalan, ambil dari Binance."""
    df = _read_local(data_dir, symbol, "1m", start, end)
    expected = _expected("1m", start, end)
    if expected and (len(df) < expected or end >= _now()):
        df = _merge(df, _download(data_dir, symbol, "1m", start, end))
    if df.empty:
        return df
    return _to_ui(add_deterministic_features(validate_ohlcv(df.reset_index(drop=True), strict=False)))


def _load_month(data_dir: str, symbol: str, start, end) -> pd.DataFrame:
    """Navigator bulanan: 1d lokal -> hari yang kosong dari 1m lokal -> Binance."""
    cols = ["datetime", "open", "high", "low", "close", "volume"]
    df = _read_local(data_dir, symbol, "1d", start, end)
    df = df[cols] if not df.empty else df
    expected = _expected("1d", start, end)

    if len(df) < expected:
        minute = _read_local(data_dir, symbol, "1m", start, end)
        if not minute.empty:
            agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
            built = minute.sort_values("datetime").resample("1D", on="datetime").agg(agg).dropna().reset_index()
            df = _merge(built, df)  # candle 1d asli menang atas hasil resample

    if expected and (len(df) < expected or end >= _now()):
        new = _download(data_dir, symbol, "1d", start, end)
        df = _merge(df, new[cols] if not new.empty else new)
    return _to_ui(df)


_LOADERS = {"1m": _load_day, "1d": _load_month}


@lru_cache(maxsize=32)
def _load_cached(data_dir, symbol, timeframe, start, end, stamp) -> pd.DataFrame:
    df = _LOADERS[timeframe](data_dir, symbol, start, end)
    if df.empty:
        raise LookupError  # hasil kosong tidak di-cache
    return df


def _get(data_dir, symbol: str, timeframe: str, start, end) -> pd.DataFrame:
    if end >= _now():  # periode berjalan selalu segar
        return _LOADERS[timeframe](str(data_dir), symbol, start, end)
    try:
        # navigator bulanan juga bergantung pada file 1m (pengisi hari kosong)
        stamp = tuple(file_stamp(data_dir, symbol, tf, start, end) for tf in {timeframe, "1m"})
        return _load_cached(str(data_dir), symbol, timeframe, start, end, stamp).copy()
    except LookupError:
        return pd.DataFrame()


def month_window(target_date: str) -> tuple[pd.Timestamp, pd.Timestamp]:
    start = pd.Timestamp(f"{target_date[:7]}-01", tz="UTC")
    return start, start + pd.DateOffset(months=1) - pd.Timedelta(seconds=1)


def load_month_daily(data_dir, target_date: str, symbol: str = "BTCUSDT") -> pd.DataFrame:
    """Candle harian satu bulan untuk chart navigator."""
    start, end = month_window(target_date)
    return _get(data_dir, symbol, "1d", start, end)


def load_day_1m(data_dir, start_time, symbol: str = "BTCUSDT") -> pd.DataFrame:
    """Data 1m 24 jam mulai ``start_time`` (candle harian yang dipilih)."""
    start = pd.Timestamp(start_time)
    start = start.tz_localize(UI_TZ) if start.tzinfo is None else start
    start = start.tz_convert("UTC")
    return _get(data_dir, symbol, "1m", start, start + pd.Timedelta(days=1) - pd.Timedelta(seconds=1))


FUTURES_START = pd.Timestamp("2019-09-09", tz="UTC")  # hari penuh pertama BTCUSDT futures


@lru_cache(maxsize=4)
def _history(data_dir: str, symbol: str, today, stamp) -> pd.DataFrame:
    cols = ["datetime", "open", "high", "low", "close", "volume"]
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    end = today - pd.Timedelta(seconds=1)                 # candle yang masih berjalan tidak dihitung

    daily = _read_local(data_dir, symbol, "1d", FUTURES_START, end)
    daily = daily[cols] if not daily.empty else pd.DataFrame(columns=cols)
    have = {t.strftime("%Y-%m-%d") for t in daily["datetime"]}

    # hari yang tidak ada di 1d diisi dari 1m lokal (hanya file yang diperlukan yang dibaca)
    folder = ParquetStore(data_dir=Path(data_dir)).folder(symbol, "futures", "1m")
    frames = [pd.read_parquet(fp, columns=cols) for fp in sorted(folder.glob("*.parquet")) if fp.stem not in have]
    if frames:
        minute = pd.concat(frames)
        minute["datetime"] = pd.to_datetime(minute["datetime"], utc=True)
        minute = minute.drop_duplicates("datetime").sort_values("datetime")
        grouped = minute.resample("1D", on="datetime")
        built = grouped.agg(agg)[grouped.size() >= 1400].dropna().reset_index()   # hari yang (hampir) utuh
        built = built[(built["datetime"] >= FUTURES_START) & (built["datetime"] <= end)]
        daily = _merge(built, daily)

    have = {t.strftime("%Y-%m-%d") for t in daily["datetime"]} if not daily.empty else set()
    missing = [d for d in pd.date_range(FUTURES_START, end, freq="D") if d.strftime("%Y-%m-%d") not in have]
    if missing:
        new = _download(data_dir, symbol, "1d", missing[0], end)
        if not new.empty:
            daily = _merge(daily, new[new["datetime"] <= end][cols])
    return daily


def load_daily_history(data_dir, symbol: str = "BTCUSDT") -> pd.DataFrame:
    """Seluruh candle harian yang sudah tutup (datetime UTC = 08:00 WITA)."""
    today = _now().normalize()
    stamp = tuple(file_stamp(data_dir, symbol, tf, FUTURES_START, today) for tf in ("1d", "1m"))
    return _history(str(data_dir), symbol, today, stamp).copy()
