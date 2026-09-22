"""CLI kecil untuk cek hari yang hilang di folder parquet.

Cara pakai (dari root repo):

    python scripts/check_parquet_gaps.py BTCUSDT 1m 2025-05-01 2025-08-31 \
        --derivative futures

Output:
    Folder      : .../_offline_data/BTCUSDT/futures/1m
    Expected    : 123 hari
    Found       : 118 hari
    Missing (5) : 2025-05-08, 2025-05-09, ...
    Unreadable  : (kosong / list file corrupt)
"""

from __future__ import annotations

import argparse
from pathlib import Path

from numora_quant._quant_core_calculation._1_data_n_research.io.parquet_store import (
    ParquetStore,
)


def main() -> None:
    p = argparse.ArgumentParser(description="Cek hari yang hilang di folder parquet")
    p.add_argument("symbol")
    p.add_argument("timeframe")
    p.add_argument("start", help="YYYY-MM-DD")
    p.add_argument("end", help="YYYY-MM-DD")
    p.add_argument("--derivative", default="futures", choices=["spot", "futures"])
    p.add_argument(
        "--data-dir",
        default=str(
            Path(__file__).resolve().parent.parent
            / "numora_quant"
            / "_quant_core_calculation"
            / "_1_data_n_research"
            / "_offline_data"
        ),
    )
    args = p.parse_args()

    store = ParquetStore(data_dir=Path(args.data_dir))
    gaps = store.list_gaps(
        args.symbol, args.timeframe, args.start, args.end,
        derivative=args.derivative,
    )

    print(f"Folder     : {gaps['folder']}")
    print(f"Expected   : {gaps['expected_days']} hari ({args.start} → {args.end})")
    print(f"Found      : {gaps['found_days']} hari")

    missing = gaps["missing_dates"]
    if missing:
        preview = ", ".join(missing[:10])
        more = f" (+{len(missing) - 10} lagi)" if len(missing) > 10 else ""
        print(f"Missing ({len(missing)}) : {preview}{more}")
    else:
        print("Missing    : (tidak ada — lengkap ✅)")

    unreadable = gaps["unreadable"]
    if unreadable:
        print(f"Unreadable ({len(unreadable)}) :")
        for name, err in unreadable[:10]:
            print(f"  - {name} → {err}")
        if len(unreadable) > 10:
            print(f"  ... (+{len(unreadable) - 10} lagi)")
    else:
        print("Unreadable : (kosong ✅)")


if __name__ == "__main__":
    main()
