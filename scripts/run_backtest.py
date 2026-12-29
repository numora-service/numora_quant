"""Backtest atau walk-forward satu strategi pada candle tersimpan. Hasilnya dicatat ke test tracker.

Cara pakai (dari root repo). Angka aturan bursa diambil dari `python scripts/risk_check.py` di mesin sendiri:

    python scripts/run_backtest.py --strategy donchian_breakout --tf 60 \\
        --start 2024-01-01 --end 2026-04-30 --step 0.001 --min-qty 0.001 --min-notional 50 \\
        --hypothesis "Breakout Donchian 60 menit menutup biaya; lulus bila checklist LAYAK"

    python scripts/run_backtest.py --strategy donchian_breakout --tf 60 --walk-forward \\
        --grid entry_period=20,55 --grid atr_mult=2,3 --train-days 365 --test-days 90 \\
        --start 2020-01-01 --end 2026-04-30 --step 0.001 --min-qty 0.001 --min-notional 50 \\
        --hypothesis "..."

Penjelasan argumen: `python scripts/run_backtest.py --help`. Logikanya ada di
`numora_quant/_quant_core_calculation/_3_backtest_n_optimizing/cli.py`. Cara membaca hasil: `docs/BACKTEST.md`.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from numora_quant._quant_core_calculation._3_backtest_n_optimizing.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
