"""Hitung ukuran posisi dan periksa batas risiko untuk satu rencana order. Tidak mengirim order.

Cara pakai (dari root repo):

    python scripts/risk_check.py --side long --equity 1000 --entry 90000 --atr 150
    python scripts/risk_check.py --side short --equity 1000 --entry 90000 --stop 90450 --risk-pct 1
    python scripts/risk_check.py --side long --equity 1000 --entry 90000 --atr 150 \
        --step 0.001 --min-qty 0.001 --min-notional 100

Tanpa --step, --min-qty, dan --min-notional, aturan bursa diambil dari endpoint publik Binance (tanpa API key).
Penjelasan argumen: `python scripts/risk_check.py --help`. Logikanya ada di
`numora_quant/_quant_core_calculation/_2_strategy/risk/cli.py`.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from numora_quant._quant_core_calculation._2_strategy.risk.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
