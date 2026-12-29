"""Perintah uji paritas pada candle tersimpan: mode batch dibandingkan dengan mode inkremental.

Dijalankan lewat `scripts/check_feature_parity.py`. Hanya menghitung nilai indikator; tidak menghitung
return, sinyal, atau hasil strategi apa pun.
"""

from __future__ import annotations

import argparse
import time
from collections.abc import Callable, Sequence
from pathlib import Path

import pandas as pd

from ...io.binance_endpoints import INTERVAL_MS
from ...io.kline_store import read_klines
from .base import INCREMENTAL_REGISTRY, get_incremental, make_indicator
from .parity import ParityReport, batch_frame, compare_column
from .pipeline import FeaturePipeline

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[2] / "_offline_data"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="check_feature_parity",
        description="Bandingkan indikator mode batch dan mode inkremental pada candle tersimpan.",
    )
    p.add_argument("--symbol", default="BTCUSDT")
    p.add_argument("--market", default="futures", choices=("futures", "spot"))
    p.add_argument("--tf", default="1m", help="Timeframe candle tersimpan, mis. 1m, 5m, 1h")
    p.add_argument("--start", required=True, help="Awal rentang UTC (YYYY-MM-DD)")
    p.add_argument("--end", required=True, help="Akhir rentang UTC, inklusif (YYYY-MM-DD)")
    p.add_argument("--indicators", nargs="*", default=None, help="Nama indikator. Kosong = semua yang terdaftar")
    p.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="Folder akar parquet store")
    return p


def run_parity(df: pd.DataFrame, names: Sequence[str], timeframe: str | None = None) -> tuple[list[ParityReport], dict]:
    """Putar ulang `df` lewat satu `FeaturePipeline`, lalu bandingkan tiap indikator dengan mode batch-nya.

    Mengembalikan laporan per indikator dan catatan jalan (jumlah candle, lubang, kecepatan).
    """
    pipeline = FeaturePipeline([make_indicator(name) for name in names], timeframe=timeframe, on_gap="allow")
    started = time.perf_counter()
    live = pipeline.run(df)
    elapsed = time.perf_counter() - started
    reports = []
    for name in names:
        spec = get_incremental(name)
        expected = batch_frame(name, df)
        report = ParityReport(name, len(df))
        for column in expected.columns:
            report.columns.append(
                compare_column(column, expected[column], live[column], rtol=spec.rtol, atol=spec.atol)
            )
        reports.append(report)
    stats = {
        "rows": len(df),
        "gaps": pipeline.gaps,
        "missing_bars": pipeline.missing_bars,
        "seconds": elapsed,
        "bars_per_second": len(df) / elapsed if elapsed > 0 else float("inf"),
    }
    return reports, stats


def main(argv: Sequence[str] | None = None, *, out: Callable[[str], None] = print) -> int:
    """Kode keluar: 0 = semua sama, 1 = masukan salah atau data kosong, 2 = ada indikator yang berbeda."""
    args = build_parser().parse_args(argv)
    names = sorted(INCREMENTAL_REGISTRY) if not args.indicators else list(args.indicators)
    unknown = [name for name in names if name not in INCREMENTAL_REGISTRY]
    if unknown:
        known = ", ".join(sorted(INCREMENTAL_REGISTRY))
        out(f"GAGAL: indikator tidak dikenal: {', '.join(unknown)}. Yang ada: {known}.")
        return 1
    if args.tf not in INTERVAL_MS:
        out(f"GAGAL: timeframe '{args.tf}' tidak dikenal.")
        return 1
    end = pd.Timestamp(args.end, tz="UTC") + pd.Timedelta(days=1) - pd.Timedelta(milliseconds=1)
    df = read_klines(
        args.data_dir, args.symbol, args.tf, pd.Timestamp(args.start, tz="UTC"), end, derivative=args.market
    )
    if df.empty:
        what = f"{args.symbol} {args.market} {args.tf}"
        out(f"Tidak ada candle {what} pada {args.start} s.d. {args.end} di {args.data_dir}.")
        return 1
    df = df.sort_values("datetime").drop_duplicates("datetime").reset_index(drop=True)

    reports, stats = run_parity(df, names, args.tf)
    out(
        f"{args.symbol} {args.market} {args.tf}: {stats['rows']:,} candle, "
        f"{df['datetime'].iloc[0]:%Y-%m-%d %H:%M} s.d. {df['datetime'].iloc[-1]:%Y-%m-%d %H:%M} UTC, "
        f"{stats['gaps']} lubang ({stats['missing_bars']} candle hilang)"
    )
    out(f"Mode inkremental: {stats['seconds']:.1f} detik, {stats['bars_per_second']:,.0f} candle per detik")
    out(f"{'indikator':<20}{'kolom':<22}{'selisih mutlak':>16}{'selisih relatif':>17}{'beda':>8}  hasil")
    for report in reports:
        for column in report.columns:
            different = column.mismatches + column.nan_mismatch
            out(
                f"{report.name:<20}{column.column:<22}{column.max_abs_diff:>16.3e}{column.max_rel_diff:>17.3e}"
                f"{different:>8}  {'sama' if column.ok else 'BEDA'}"
            )
    bad = [report.name for report in reports if not report.ok]
    if bad:
        out(f"TIDAK LULUS: {', '.join(bad)} berbeda antara batch dan inkremental.")
        return 2
    out(f"LULUS: {len(reports)} indikator sama antara batch dan inkremental.")
    return 0


__all__ = ["build_parser", "main", "run_parity"]
