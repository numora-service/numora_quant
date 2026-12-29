"""Sinkronkan candle Binance ke parquet store (sekali jalan, tanpa API key).

Cara pakai (dari root repo):

    python scripts/sync_binance.py --symbol BTCUSDT --market futures --tf 1m
    python scripts/sync_binance.py --market futures --tf 1m --start 2026-12-27 --source vision
    python scripts/sync_binance.py --market futures --tf 1m --check

Penjelasan argumen: `python scripts/sync_binance.py --help`. Logikanya ada di
`numora_quant/_quant_core_calculation/_1_data_n_research/io/sync_cli.py`.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from numora_quant._quant_core_calculation._1_data_n_research.io.sync_cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
