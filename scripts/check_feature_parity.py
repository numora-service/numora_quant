"""Uji paritas indikator pada candle tersimpan: mode batch harus sama dengan mode inkremental.

Cara pakai (dari root repo):

    python scripts/check_feature_parity.py --start 2026-03-01 --end 2026-03-31
    python scripts/check_feature_parity.py --tf 1m --start 2025-01-01 --end 2025-12-31 --indicators atr rsi

Penjelasan argumen: `python scripts/check_feature_parity.py --help`. Logikanya ada di
`numora_quant/_quant_core_calculation/_1_data_n_research/features/incremental/parity_cli.py`.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from numora_quant._quant_core_calculation._1_data_n_research.features.incremental.parity_cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
