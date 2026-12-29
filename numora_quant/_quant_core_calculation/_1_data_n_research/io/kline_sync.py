"""
io/kline_sync.py - Sinkronisasi candle Binance ke parquet store (historis + inkremental).

Alur satu kali jalan:
    1. Tentukan rentang. Tanpa `start`, lanjut dari candle terakhir yang tersimpan.
    2. Unduh dari REST (`BinanceRestClient`) atau dari arsip bulk (`binance_vision`).
    3. Buang candle yang belum tutup. Candle yang masih berjalan berubah terus;
       bila ikut tersimpan, data historis memuat angka yang belum final.
    4. Periksa kualitas. Bila isinya rusak, tidak ada yang ditulis.
    5. Tulis ke parquet store dalam format yang sudah dipakai aplikasi.
    6. Baca ulang rentang itu dari store, periksa gap, dan simpan laporannya.

Fungsi ini dijalankan sekali lalu selesai. Bukan proses yang berjalan terus.
Menjalankannya dua kali menghasilkan isi file yang sama (tidak ada candle dobel).
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from ..normalize.data_quality import DataQualityError, KlineQualityReport, check_klines
from .binance_client import BinanceRestClient
from .binance_endpoints import INTERVAL_MS, BinanceMarket, get_market
from .binance_vision import fetch_vision_klines
from .kline_store import last_open_time_ms, open_time_ms, read_klines, rows_to_frame, write_klines

_DAY_MS = INTERVAL_MS["1d"]
SOURCES = ("rest", "vision")


@dataclass
class SyncResult:
    """Hasil satu kali sinkronisasi."""

    symbol: str
    derivative: str
    timeframe: str
    source: str
    start_ms: int
    end_ms: int
    last_before_ms: int | None
    downloaded: int = 0
    dropped_open: int = 0
    written: int = 0
    files: list[Path] = field(default_factory=list)
    missing_archives: list[str] = field(default_factory=list)
    quality: KlineQualityReport | None = None
    report_path: Path | None = None

    @property
    def up_to_date(self) -> bool:
        """True bila tidak ada candle baru yang perlu diunduh."""
        return self.start_ms > self.end_ms

    def summary(self) -> str:
        head = f"{self.symbol} {self.derivative} {self.timeframe} [{self.source}]"
        if self.up_to_date:
            return f"{head}: sudah mutakhir, tidak ada candle baru."
        text = (
            f"{head}: {self.downloaded} candle diunduh, {self.dropped_open} belum tutup dibuang, "
            f"{self.written} ditulis ke {len(self.files)} file."
        )
        if self.missing_archives:
            text += f" Arsip belum terbit: {len(self.missing_archives)}."
        if self.quality is not None:
            text += f" Kualitas: {self.quality.summary()}"
        return text


def _to_ms(value: Any) -> int:
    ts = pd.Timestamp(value)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    return int(ts.value // 1_000_000)


def _iso(ms: int) -> str:
    return pd.Timestamp(ms, unit="ms", tz="UTC").isoformat()


def quality_report_path(data_dir: Path | str, symbol: str, derivative: str, timeframe: str) -> Path:
    """Lokasi laporan kualitas terakhir untuk satu rangkaian candle."""
    return Path(data_dir) / symbol.upper() / "analysis" / "quality" / f"{derivative.lower()}_{timeframe.lower()}.json"


def _vision_rows(
    market: BinanceMarket,
    symbol: str,
    timeframe: str,
    start_ms: int,
    end_ms: int,
    session: Any,
) -> tuple[list[list[Any]], list[str]]:
    """Ambil baris klines dari arsip bulk.

    Bulan kalender yang tercakup penuh diambil dari satu arsip bulanan (jauh lebih sedikit permintaan).
    Bila arsip bulanan belum terbit, atau rentangnya hanya sebagian bulan, dipakai arsip harian.
    """
    rows: list[list[Any]] = []
    missing: list[str] = []
    one_day = pd.Timedelta(days=1)
    day = pd.Timestamp(start_ms, unit="ms").normalize()
    last_day = pd.Timestamp(end_ms, unit="ms").normalize()
    while day <= last_day:
        month_end = day + pd.offsets.MonthEnd(0)
        if day.day == 1 and month_end <= last_day:
            got = fetch_vision_klines(symbol, timeframe, day, market=market, monthly=True, session=session)
            if got is not None:
                rows.extend(got)
                day = month_end + one_day
                continue
        got = fetch_vision_klines(symbol, timeframe, day, market=market, session=session)
        if got is None:
            missing.append(day.strftime("%Y-%m-%d"))
        else:
            rows.extend(got)
        day += one_day
    return rows, missing


def sync_klines(
    data_dir: Path | str,
    symbol: str,
    timeframe: str,
    *,
    derivative: str = "futures",
    start: Any = None,
    end: Any = None,
    source: str = "rest",
    client: BinanceRestClient | None = None,
    session: Any = None,
    now: Callable[[], float] = time.time,
    save_report: bool = True,
) -> SyncResult:
    """Unduh candle yang belum ada dan simpan ke parquet store.

    Args:
        data_dir: Folder akar parquet store.
        symbol: Simbol Binance, mis. "BTCUSDT".
        timeframe: Interval candle sampai "1d".
        derivative: "futures" (USD-M) atau "spot".
        start: Awal rentang (UTC). Kosong = lanjut dari candle terakhir yang tersimpan.
        end: Akhir rentang (UTC, inklusif). Kosong = sekarang.
        source: "rest" (API klines) atau "vision" (arsip bulanan/harian data.binance.vision).
        client: `BinanceRestClient` siap pakai. Kosong = dibuat sesuai `derivative`.
        session: Sesi HTTP untuk sumber "vision" (diisi di tes).
        now: Jam dalam detik epoch (diisi di tes).
        save_report: Simpan laporan kualitas sebagai JSON.

    Raises:
        ValueError: masukan tidak sah, atau `start` kosong padahal belum ada data tersimpan.
        DataQualityError: data unduhan rusak; tidak ada yang ditulis.
    """
    if source not in SOURCES:
        raise ValueError(f"source harus salah satu dari {SOURCES}")
    if timeframe not in INTERVAL_MS or INTERVAL_MS[timeframe] > _DAY_MS:
        raise ValueError(f"Timeframe '{timeframe}' tidak didukung untuk sinkronisasi. Pakai 1d atau yang lebih kecil.")
    market = get_market(derivative)
    folder_name = market.folder
    step = INTERVAL_MS[timeframe]
    now_ms = int(now() * 1000)

    last_before = last_open_time_ms(data_dir, symbol, timeframe, derivative=folder_name)
    if start is not None:
        start_ms = _to_ms(start)
    elif last_before is not None:
        start_ms = last_before + step
    else:
        raise ValueError(
            f"Belum ada data {symbol} {folder_name} {timeframe} di store. Isi `start` untuk sinkronisasi pertama."
        )
    start_ms = -(-start_ms // step) * step  # bulatkan ke atas ke kelipatan timeframe
    end_ms = min(_to_ms(end), now_ms) if end is not None else now_ms

    result = SyncResult(
        symbol=symbol.upper(),
        derivative=folder_name,
        timeframe=timeframe,
        source=source,
        start_ms=start_ms,
        end_ms=end_ms,
        last_before_ms=last_before,
    )
    if result.up_to_date:
        return result

    if source == "rest":
        rest = client or BinanceRestClient(market)
        rows: list[list[Any]] = []
        for page in rest.iter_klines(symbol, timeframe, start_ms, end_ms):
            rows.extend(page)
    else:
        rows, result.missing_archives = _vision_rows(market, symbol, timeframe, start_ms, end_ms, session)

    frame = rows_to_frame(rows)
    result.downloaded = len(frame)
    if not frame.empty:
        opened = open_time_ms(frame)
        in_range = (opened >= start_ms) & (opened <= end_ms)
        closed = opened + step <= now_ms
        result.dropped_open = int((in_range & ~closed).sum())
        frame = frame[in_range & closed].reset_index(drop=True)

    if not frame.empty:
        incoming = check_klines(frame, timeframe)
        if incoming.is_corrupt:
            raise DataQualityError(
                f"Data {symbol} {timeframe} dari {source} rusak, tidak disimpan: {incoming.problems()}", incoming
            )
        frame = frame.drop_duplicates(subset=["datetime"], keep="last").sort_values("datetime").reset_index(drop=True)
        result.files = write_klines(data_dir, frame, symbol, timeframe, derivative=folder_name)
        result.written = len(frame)

    last_closed_ms = ((min(end_ms, now_ms - step)) // step) * step
    if last_closed_ms >= start_ms:
        stored = read_klines(data_dir, symbol, timeframe, _iso(start_ms), _iso(last_closed_ms), derivative=folder_name)
        result.quality = check_klines(stored, timeframe, start=_iso(start_ms), end=_iso(last_closed_ms + step))
        if save_report:
            result.report_path = _save_report(data_dir, result, now_ms)
    return result


def _save_report(data_dir: Path | str, result: SyncResult, now_ms: int) -> Path:
    assert result.quality is not None
    path = quality_report_path(data_dir, result.symbol, result.derivative, result.timeframe)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "checked_at": _iso(now_ms),
        "symbol": result.symbol,
        "derivative": result.derivative,
        "timeframe": result.timeframe,
        "source": result.source,
        "window_start": _iso(result.start_ms),
        "window_end": _iso(result.end_ms),
        "downloaded": result.downloaded,
        "dropped_open": result.dropped_open,
        "written": result.written,
        "missing_archives": result.missing_archives,
        "quality": result.quality.to_dict(),
    }
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(path)
    return path


__all__ = ["SOURCES", "SyncResult", "quality_report_path", "sync_klines"]
