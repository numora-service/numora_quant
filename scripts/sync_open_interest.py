"""Unduh arsip open interest futures USD-M (tiap 5 menit) ke Parquet. Tanggal UTC termasuk hari akhir. Tanpa API key."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from numora_quant._quant_core_calculation._1_data_n_research.io.metrics_store import (  # noqa: E402
    metrics_summary,
    read_metrics,
    sync_metrics,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.bars import DEFAULT_DATA_DIR  # noqa: E402
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import PROJECT_HOLDOUT, utc_ms  # noqa: E402
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tracker import TestTracker  # noqa: E402


def _progress(done: int, total: int) -> None:
    if done % 100 == 0 or done == total:
        print(f"  {done} dari {total} hari", file=sys.stderr, flush=True)


def main(argv: Sequence[str] | None = None) -> int:
    """Tolak holdout sebelum unduhan kecuali pembukaan evaluasi final tercatat."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--start", type=date.fromisoformat, default=date(2020, 9, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2026, 4, 30))
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--refresh", action="store_true", help="Unduh ulang hari yang sudah ada.")
    parser.add_argument("--open-holdout", action="store_true")
    parser.add_argument("--holdout-reason", default="")
    args = parser.parse_args(argv)
    start, end = args.start, args.end + timedelta(days=1)
    lo = utc_ms(start.year, start.month, start.day)
    hi = utc_ms(end.year, end.month, end.day)
    if hi <= lo:
        parser.error("Tanggal akhir lebih awal dari tanggal awal.")
    permit = None
    if PROJECT_HOLDOUT.overlaps(lo, hi):
        if not args.open_holdout or not args.holdout_reason.strip():
            parser.error("Holdout terkunci. Evaluasi final memerlukan --open-holdout dan --holdout-reason.")
        permit = TestTracker().open_holdout(
            args.holdout_reason,
            f"Unduh open interest {args.symbol} {start} sampai {args.end}",
            family="open_interest",
        )
    try:
        report = sync_metrics(
            args.data_dir, args.symbol, lo, hi, permit=permit, refresh=args.refresh, progress=_progress
        )
        summary = metrics_summary(read_metrics(args.data_dir, args.symbol, lo, hi, permit=permit))
    except (RuntimeError, ValueError, OSError) as exc:
        parser.error(str(exc))
    report["short"] = {"hari": len(report["short"]), "contoh": report["short"][:5]}
    report["missing"] = {"hari": len(report["missing"]), "contoh": report["missing"][:5]}
    print(json.dumps({"unduhan": report, "isi_store_di_rentang_ini": summary}, indent=2))
    return 0 if summary["potret"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
