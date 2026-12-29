"""Perintah sekali jalan untuk menyinkronkan atau memeriksa candle Binance.

Dipanggil lewat `python scripts/sync_binance.py ...`. Bukan proses 24/7: jalan, selesai, keluar.
Tidak memakai API key; hanya endpoint publik.

Kode keluar: 0 = selesai dan data bersih, 1 = gagal (jaringan, data rusak, masukan salah),
2 = selesai tetapi ada temuan kualitas (gap, duplikat, urutan).
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pandas as pd

from ..normalize.data_quality import DataQualityError, KlineQualityReport, check_klines
from .base import DataSourceError
from .binance_client import BinanceRestClient
from .kline_store import kline_folder, read_klines
from .kline_sync import SOURCES, sync_klines

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "_offline_data"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sync_binance",
        description="Unduh candle Binance yang belum ada ke parquet store, atau periksa kualitas data tersimpan.",
    )
    p.add_argument("--symbol", default="BTCUSDT")
    p.add_argument("--market", default="futures", choices=("futures", "spot"), help="futures = USD-M")
    p.add_argument("--tf", default="1m", help="Interval candle Binance sampai 1d, mis. 1m, 5m, 1h, 1d")
    p.add_argument("--start", help="Awal rentang UTC (YYYY-MM-DD[ HH:MM]). Kosong = lanjut dari candle terakhir")
    p.add_argument("--end", help="Akhir rentang UTC, inklusif. Kosong = sekarang")
    p.add_argument("--source", default="rest", choices=SOURCES, help="rest = API klines, vision = arsip harian")
    p.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="Folder akar parquet store")
    p.add_argument(
        "--data-only-host",
        action="store_true",
        help="Khusus spot + rest: pakai data-api.binance.vision (hanya data pasar publik)",
    )
    p.add_argument("--check", action="store_true", help="Hanya periksa data tersimpan; tidak mengunduh")
    return p


def _stored_range(folder: Path) -> tuple[pd.Timestamp, pd.Timestamp] | None:
    names = sorted(p.stem for p in folder.glob("*.parquet")) if folder.exists() else []
    if not names:
        return None
    first = pd.Timestamp(names[0], tz="UTC")
    last = pd.Timestamp(names[-1], tz="UTC") + pd.offsets.MonthEnd(1) + pd.Timedelta(days=1)
    return first, last


def check_store(
    data_dir: Path, symbol: str, market: str, timeframe: str, start: Any = None, end: Any = None
) -> KlineQualityReport | None:
    """Periksa candle tersimpan. Mengembalikan None bila belum ada data sama sekali."""
    folder = kline_folder(data_dir, symbol, market, timeframe)
    span = _stored_range(folder)
    if span is None:
        return None
    lo = pd.Timestamp(start, tz="UTC") if start else span[0]
    hi = pd.Timestamp(end, tz="UTC") if end else span[1]
    frame = read_klines(data_dir, symbol, timeframe, lo, hi, derivative=market)
    # Tanpa --start/--end: nilai dari nama file hanya dipakai untuk memilih file, bukan sebagai rentang wajib.
    return check_klines(frame, timeframe, start=lo if start else None, end=None)


def _exit_code(report: KlineQualityReport | None) -> int:
    return 0 if report is None or report.ok else 2


def main(argv: Sequence[str] | None = None, *, out: Callable[[str], None] = print, **sync_kwargs: Any) -> int:
    """Jalankan perintah. `sync_kwargs` diteruskan ke `sync_klines` (dipakai tes: client, session, now)."""
    args = build_parser().parse_args(argv)
    if args.check:
        try:
            report = check_store(args.data_dir, args.symbol, args.market, args.tf, args.start, args.end)
        except ValueError as exc:
            out(f"GAGAL: {exc}")
            return 1
        if report is None:
            out(f"Belum ada data {args.symbol} {args.market} {args.tf} di {args.data_dir}.")
            return 1
        out(report.summary())
        for gap in report.gaps[:20]:
            out(f"  gap {gap.start:%Y-%m-%d %H:%M} s.d. {gap.end:%Y-%m-%d %H:%M} UTC ({gap.missing} candle)")
        if len(report.gaps) > 20:
            out(f"  ... dan {len(report.gaps) - 20} gap lain")
        return _exit_code(report)

    if args.data_only_host:
        if args.market != "spot" or args.source != "rest":
            out("GAGAL: --data-only-host hanya berlaku untuk --market spot --source rest.")
            return 1
        sync_kwargs.setdefault("client", BinanceRestClient("spot_data"))
    try:
        result = sync_klines(
            args.data_dir,
            args.symbol,
            args.tf,
            derivative=args.market,
            start=args.start,
            end=args.end,
            source=args.source,
            **sync_kwargs,
        )
    except DataQualityError as exc:
        out(f"DITOLAK, tidak ada yang ditulis: {exc}")
        return 1
    except (DataSourceError, ValueError) as exc:
        out(f"GAGAL: {exc}")
        return 1
    out(result.summary())
    if result.report_path is not None:
        out(f"Laporan kualitas: {result.report_path}")
    return _exit_code(result.quality)
