"""Unduh arsip transaksi (aggTrades) Binance Vision ke Parquet, satu berkas per hari UTC.

Dipindahkan dari jalur lama di `parquete_manager.download_and_process_binance_vision_daily` supaya unduhan
transaksi punya hal yang sama dengan unduhan candle: checksum arsip dicocokkan, hari yang sudah ada dilewati,
dan hasilnya dilaporkan per hari. Bentuk berkasnya tetap sama dengan berkas lama (kolom dan zona waktu), jadi
TPO, Volume Profile, Aggression, dan Footprint membacanya tanpa perubahan.

Arsip harian terbit sehari sesudahnya; hari yang belum terbit dijawab 404 dan dicatat di `missing`.

Sumber: https://data.binance.vision/?prefix=data/futures/um/daily/aggTrades/BTCUSDT/

Modul ini murni: tanpa Reflex dan tanpa FastAPI.
"""

from __future__ import annotations

import io
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd

from .base import DataSourceError
from .binance_vision import VISION_BASE
from .kline_store import STORE_TZ, _write_atomic, to_milliseconds
from .metrics_store import fetch_csv
from .trade_store import DAY_MS, day_path, trade_folder

RAW_COLUMNS = (
    "agg_trade_id",
    "price",
    "quantity",
    "first_trade_id",
    "last_trade_id",
    "transact_time",
    "is_buyer_maker",
)
FILE_COLUMNS = (*RAW_COLUMNS, "datetime")
MARKETS = {"futures": "futures/um", "spot": "spot"}
_TRUE = ("true", "1", "t")


def _stem(day_ms: int) -> str:
    return pd.Timestamp(day_ms, unit="ms", tz="UTC").strftime("%Y-%m-%d")


def trades_url(symbol: str, derivative: str, day_ms: int) -> str:
    """Alamat arsip transaksi satu hari UTC."""
    market = MARKETS.get(derivative.lower())
    if market is None:
        raise ValueError(f"Pasar harus salah satu dari {tuple(MARKETS)}.")
    name = symbol.upper()
    return f"{VISION_BASE}/{market}/daily/aggTrades/{name}/{name}-aggTrades-{_stem(day_ms)}.zip"


def parse_trades(content: bytes, day_ms: int) -> pd.DataFrame:
    """Ubah CSV arsip menjadi tabel berbentuk berkas transaksi Numora.

    Arsip futures punya baris judul dan 7 kolom; arsip spot tanpa judul, 8 kolom (kolom terakhir dibuang), dan
    sejak 2025 waktunya dalam mikrodetik. Keduanya disamakan di sini.

    Raises:
        DataSourceError: Kolom kurang, tidak ada baris, atau ada transaksi di luar hari itu.
    """
    raw = pd.read_csv(io.BytesIO(content), header=None, dtype=str)
    if raw.shape[1] < len(RAW_COLUMNS):
        raise DataSourceError(f"Arsip transaksi {_stem(day_ms)} hanya punya {raw.shape[1]} kolom.")
    raw = raw.iloc[:, : len(RAW_COLUMNS)]
    raw.columns = list(RAW_COLUMNS)
    stamp = pd.to_numeric(raw["transact_time"], errors="coerce")
    raw = raw[stamp.notna()].reset_index(drop=True)  # baris judul tidak punya angka waktu
    if raw.empty:
        raise DataSourceError(f"Arsip transaksi {_stem(day_ms)} tidak berisi transaksi.")
    maker = raw["is_buyer_maker"].astype(str).str.lower().isin(_TRUE)
    frame = pd.DataFrame(
        {
            "agg_trade_id": raw["agg_trade_id"].astype(str),
            "price": pd.to_numeric(raw["price"], errors="coerce"),
            "quantity": pd.to_numeric(raw["quantity"], errors="coerce"),
            "first_trade_id": raw["first_trade_id"].astype(str),
            "last_trade_id": raw["last_trade_id"].astype(str),
            "transact_time": to_milliseconds(raw["transact_time"].astype("int64")).astype("int64"),
            "is_buyer_maker": maker.map({True: "true", False: "false"}),
        }
    )
    if frame[["price", "quantity"]].isna().any().any():
        raise DataSourceError(f"Arsip transaksi {_stem(day_ms)} memuat harga atau jumlah yang bukan angka.")
    if not frame["transact_time"].between(day_ms, day_ms + DAY_MS - 1).all():
        raise DataSourceError(f"Arsip transaksi {_stem(day_ms)} memuat waktu di luar hari itu.")
    order = pd.to_numeric(frame["agg_trade_id"], errors="coerce")
    frame = frame.loc[order.sort_values(kind="stable").index].drop_duplicates("agg_trade_id").reset_index(drop=True)
    stamps = pd.to_datetime(frame["transact_time"], unit="ms", utc=True).dt.as_unit("ms")
    frame["datetime"] = stamps.dt.tz_convert(STORE_TZ)
    return frame[list(FILE_COLUMNS)]


def fetch_trades_day(
    symbol: str,
    derivative: str,
    day_ms: int,
    session: Any = None,
    sleep: Callable[[float], None] = time.sleep,
) -> pd.DataFrame | None:
    """Unduh dan periksa transaksi satu hari. None bila arsip hari itu belum terbit (HTTP 404).

    Raises:
        DataSourceError: Jawaban selain 200 dan 404, atau isi arsip rusak.
        ChecksumError: Berkas `.CHECKSUM` hilang atau tidak cocok.
    """
    content = fetch_csv(trades_url(symbol, derivative, day_ms), session, sleep)
    return None if content is None else parse_trades(content, day_ms)


def sync_trades(
    data_dir: Path | str,
    symbol: str,
    derivative: str,
    start_ms: int,
    end_ms: int,
    *,
    refresh: bool = False,
    session: Any = None,
    sleep: Callable[[float], None] = time.sleep,
    progress: Callable[[int, int, str], None] | None = None,
) -> dict[str, Any]:
    """Unduh hari UTC di `[start_ms, end_ms)` ke `<folder aggtrades>/YYYY-MM-DD.parquet`.

    Hari dikerjakan satu per satu (satu hari BTCUSDT bisa jutaan baris), dan hari yang sudah ada dilewati.

    Args:
        refresh: True = unduh ulang hari yang sudah ada.
        progress: Dipanggil `(selesai, total, tanggal)` sebelum tiap hari dan sekali di akhir.

    Returns:
        `written` dan `skipped` (jumlah hari), `rows` (transaksi yang ditulis), `missing` (tanggal yang arsipnya
        belum terbit), dan `errors` (tanggal yang gagal beserta sebabnya; hari lain tetap dikerjakan).

    Raises:
        ValueError: Simbol tidak sah, pasar tidak dikenal, atau batas rentang bukan 00.00 UTC.
    """
    if not symbol.isascii() or not symbol.isalnum():
        raise ValueError("Simbol transaksi tidak sah.")
    if derivative.lower() not in MARKETS:
        raise ValueError(f"Pasar harus salah satu dari {tuple(MARKETS)}.")
    if not 0 <= start_ms < end_ms or start_ms % DAY_MS or end_ms % DAY_MS:
        raise ValueError("Rentang transaksi harus dari 00.00 UTC sampai 00.00 UTC, awal sebelum akhir.")
    days = list(range(start_ms, end_ms, DAY_MS))
    todo = [day for day in days if refresh or not day_path(data_dir, symbol, derivative, day).exists()]
    report: dict[str, Any] = {
        "written": 0,
        "skipped": len(days) - len(todo),
        "rows": 0,
        "missing": [],
        "errors": [],
    }
    trade_folder(data_dir, symbol, derivative).mkdir(parents=True, exist_ok=True)
    for done, day in enumerate(todo):
        if progress is not None:
            progress(done, len(todo), _stem(day))
        try:
            frame = fetch_trades_day(symbol, derivative, day, session, sleep)
        except DataSourceError as exc:
            report["errors"].append(f"{_stem(day)}: {exc}")
            continue
        if frame is None:
            report["missing"].append(_stem(day))
            continue
        _write_atomic(frame, day_path(data_dir, symbol, derivative, day))
        report["written"] += 1
        report["rows"] += len(frame)
    if progress is not None:
        progress(len(todo), len(todo), "selesai")
    return report


__all__ = ["FILE_COLUMNS", "RAW_COLUMNS", "fetch_trades_day", "parse_trades", "sync_trades", "trades_url"]
