"""Unduh arsip opsi Binance (EOHSummary) dan hitung gamma exposure per jam. Tanggal UTC termasuk hari akhir.

Arsip BTCUSDT hanya ada untuk 18 Mei 2023 sampai 23 Oktober 2023. Tanpa API key.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from numora_quant._quant_core_calculation._1_data_n_research.io.option_store import (  # noqa: E402
    gex_summary,
    read_gex,
    sync_gex,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.bars import DEFAULT_DATA_DIR  # noqa: E402
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import PROJECT_HOLDOUT, utc_ms  # noqa: E402
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tracker import TestTracker  # noqa: E402


def _progress(done: int, total: int) -> None:
    if done % 50 == 0 or done == total:
        print(f"  {done} dari {total} hari", file=sys.stderr, flush=True)


def main(argv: Sequence[str] | None = None) -> int:
    """Tolak holdout sebelum unduhan kecuali pembukaan evaluasi final tercatat."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--start", type=date.fromisoformat, default=date(2023, 5, 18))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2023, 10, 23))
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
            f"Unduh arsip opsi {args.symbol} {start} sampai {args.end}",
            family="gamma_exposure",
        )
    try:
        report = sync_gex(args.data_dir, args.symbol, lo, hi, permit=permit, refresh=args.refresh, progress=_progress)
        # Potret jam terakhir hari akhir bercap 00.00 hari berikutnya; hanya ikut dibaca bila tidak menyentuh holdout.
        summary = gex_summary(read_gex(args.data_dir, args.symbol, lo, hi, permit=permit))
    except (RuntimeError, ValueError, OSError) as exc:
        parser.error(str(exc))
    report["missing"] = {"hari": len(report["missing"]), "tanggal": report["missing"]}
    print(json.dumps({"unduhan": report, "gex_per_jam_di_rentang_ini": summary}, indent=2))
    return 0 if summary["potret"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
