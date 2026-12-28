"""
io/kline_store.py - Bentuk dan penulisan file candle mentah Binance.

File candle di parquet store ditulis oleh pengunduh di halaman Data dengan format:

    {data_dir}/{SYMBOL}/{futures|spot}/{timeframe}/{YYYY-MM-DD}.parquet   (di bawah 1 hari)
    {data_dir}/{SYMBOL}/{futures|spot}/1d/{YYYY-MM-01}.parquet            (harian, satu file per bulan)

    kolom: open, high, low, close, volume, close_time, quote_asset_volume,
           number_of_trades, taker_buy_base_asset_volume, taker_buy_quote_asset_volume,
           ignore, datetime (waktu buka, zona Asia/Makassar)

Nama file memakai tanggal UTC. Modul ini menulis format yang SAMA persis supaya
TPO, Volume Profile, Aggression, Footprint, dan chart membaca data baru tanpa perubahan.
Bedanya hanya dua: file ditulis lewat file sementara lalu diganti (tidak ada file
setengah jadi bila proses terhenti), dan bila ada candle dobel, data terbaru yang dipakai.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pandas as pd

from .binance_endpoints import INTERVAL_MS
from .parquet_store import files_in_window

# Urutan elemen jawaban klines REST dan file CSV Binance Vision.
RAW_COLUMNS: list[str] = [
    "open_time",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "close_time",
    "quote_asset_volume",
    "number_of_trades",
    "taker_buy_base_asset_volume",
    "taker_buy_quote_asset_volume",
    "ignore",
]

# Urutan kolom di file parquet yang sudah ada.
STORE_COLUMNS: list[str] = [*RAW_COLUMNS[1:], "datetime"]

STORE_TZ = "Asia/Makassar"
_FLOAT_COLUMNS = (
    "open",
    "high",
    "low",
    "close",
    "volume",
    "quote_asset_volume",
    "taker_buy_base_asset_volume",
    "taker_buy_quote_asset_volume",
)
_INT_COLUMNS = ("close_time", "number_of_trades")
_DAY_MS = INTERVAL_MS["1d"]
# Waktu dalam mikrodetik (data bulk Spot sejak 2025) punya lebih dari 13 digit.
_MICROSECOND_THRESHOLD = 10**13


def to_milliseconds(values: pd.Series) -> pd.Series:
    """Ubah waktu epoch ke milidetik. Nilai mikrodetik dibagi 1000."""
    out = pd.to_numeric(values, errors="coerce").astype("Int64")
    micro = out > _MICROSECOND_THRESHOLD
    return out.where(~micro.fillna(False), out // 1000)


def rows_to_frame(rows: list[list[Any]]) -> pd.DataFrame:
    """Ubah baris klines mentah (12 elemen per candle) ke bentuk file parquet store.

    Baris yang waktu bukanya tidak bisa dibaca dibuang. Nilai lain yang tidak bisa
    dibaca menjadi NaN dan akan tertangkap pemeriksaan kualitas.
    """
    if not rows:
        empty = pd.DataFrame({c: pd.Series(dtype="float64") for c in STORE_COLUMNS[:-1]})
        empty["datetime"] = pd.Series(dtype=f"datetime64[ms, {STORE_TZ}]")
        return empty

    raw = pd.DataFrame([list(r)[: len(RAW_COLUMNS)] for r in rows], columns=RAW_COLUMNS)
    raw["open_time"] = to_milliseconds(raw["open_time"])
    raw = raw.dropna(subset=["open_time"]).reset_index(drop=True)

    out = pd.DataFrame(index=raw.index)
    for col in _FLOAT_COLUMNS:
        out[col] = pd.to_numeric(raw[col], errors="coerce").astype("float64")
    out["close_time"] = to_milliseconds(raw["close_time"])
    out["number_of_trades"] = pd.to_numeric(raw["number_of_trades"], errors="coerce").astype("Int64")
    out["ignore"] = pd.to_numeric(raw["ignore"], errors="coerce").fillna(0).astype("float64").round().astype("int64")
    for col in _INT_COLUMNS:
        if not out[col].isna().any():
            out[col] = out[col].astype("int64")
    out["datetime"] = pd.to_datetime(raw["open_time"].astype("int64"), unit="ms", utc=True).dt.tz_convert(STORE_TZ)
    return out[STORE_COLUMNS]


def open_time_ms(df: pd.DataFrame) -> pd.Series:
    """Waktu buka candle dalam milidetik epoch UTC."""
    return pd.to_datetime(df["datetime"], utc=True).dt.as_unit("ms").astype("int64")


def kline_folder(data_dir: Path | str, symbol: str, derivative: str, timeframe: str) -> Path:
    return Path(data_dir) / symbol.upper() / derivative.lower() / timeframe.lower()


def _file_stem(timeframe: str, utc: pd.Series) -> pd.Series:
    if timeframe not in INTERVAL_MS:
        raise ValueError(f"Timeframe '{timeframe}' tidak didukung. Pilihan: {sorted(INTERVAL_MS)}")
    if INTERVAL_MS[timeframe] < _DAY_MS:
        return utc.dt.strftime("%Y-%m-%d")
    if INTERVAL_MS[timeframe] == _DAY_MS:
        return utc.dt.strftime("%Y-%m-01")
    raise ValueError(f"Timeframe '{timeframe}' belum didukung untuk penulisan. Pakai 1d atau yang lebih kecil.")


def _write_atomic(df: pd.DataFrame, path: Path) -> None:
    tmp = path.with_name(path.name + ".tmp")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def write_klines(
    data_dir: Path | str,
    df: pd.DataFrame,
    symbol: str,
    timeframe: str,
    *,
    derivative: str = "futures",
) -> list[Path]:
    """Simpan candle ke parquet store dalam format yang sudah dipakai aplikasi.

    Candle digabung dengan isi file yang sudah ada. Bila waktu bukanya sama,
    candle baru yang dipakai. Mengembalikan daftar file yang ditulis.
    """
    if df.empty:
        return []
    folder = kline_folder(data_dir, symbol, derivative, timeframe)
    folder.mkdir(parents=True, exist_ok=True)

    new = df[STORE_COLUMNS].copy()
    utc = pd.to_datetime(new["datetime"], utc=True)
    new["datetime"] = utc.dt.tz_convert(STORE_TZ)
    stems = _file_stem(timeframe, utc)

    written: list[Path] = []
    for stem, group in new.groupby(stems.to_numpy(), sort=True):
        path = folder / f"{stem}.parquet"
        payload = group
        if path.exists():
            existing = pd.read_parquet(path)
            existing["datetime"] = pd.to_datetime(existing["datetime"], utc=True).dt.tz_convert(STORE_TZ)
            unit = existing["datetime"].dt.unit
            payload = pd.concat(
                [existing, group.assign(datetime=group["datetime"].dt.as_unit(unit))], ignore_index=True
            )
        payload = (
            payload.drop_duplicates(subset=["datetime"], keep="last").sort_values("datetime").reset_index(drop=True)
        )
        _write_atomic(payload, path)
        written.append(path)
    return written


def read_klines(
    data_dir: Path | str,
    symbol: str,
    timeframe: str,
    start: Any,
    end: Any,
    *,
    derivative: str = "futures",
) -> pd.DataFrame:
    """Baca candle mentah dengan waktu buka di [start, end]. Waktu dikembalikan dalam UTC."""
    folder = kline_folder(data_dir, symbol, derivative, timeframe)
    lo, hi = _as_utc(start), _as_utc(end)
    if not folder.exists():
        return pd.DataFrame(columns=STORE_COLUMNS)
    frames = []
    for path in sorted(files_in_window(folder, lo, hi)):
        frame = pd.read_parquet(path)
        frame["datetime"] = pd.to_datetime(frame["datetime"], utc=True).dt.as_unit("ms")
        frames.append(frame)
    if not frames:
        return pd.DataFrame(columns=STORE_COLUMNS)
    out = pd.concat(frames, ignore_index=True)
    out = out[(out["datetime"] >= lo) & (out["datetime"] <= hi)]
    return out.reset_index(drop=True)


def last_open_time_ms(
    data_dir: Path | str,
    symbol: str,
    timeframe: str,
    *,
    derivative: str = "futures",
) -> int | None:
    """Waktu buka candle terakhir yang tersimpan (milidetik UTC), atau None bila belum ada data."""
    folder = kline_folder(data_dir, symbol, derivative, timeframe)
    if not folder.exists():
        return None
    dated = sorted(p for p in folder.glob("*.parquet") if _is_dated(p.stem))
    for path in reversed(dated):
        frame = pd.read_parquet(path, columns=["datetime"])
        if not frame.empty:
            return int(open_time_ms(frame).max())
    return None


def _is_dated(stem: str) -> bool:
    try:
        pd.Timestamp(stem)
    except ValueError:
        return False
    return len(stem) == 10


def _as_utc(value: Any) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


__all__ = [
    "RAW_COLUMNS",
    "STORE_COLUMNS",
    "STORE_TZ",
    "kline_folder",
    "last_open_time_ms",
    "open_time_ms",
    "read_klines",
    "rows_to_frame",
    "to_milliseconds",
    "write_klines",
]
