"""Nilai model volatilitas pada candle tersimpan. Hasilnya dicatat ke test tracker.

Cara pakai (dari root repo):

    python scripts/ml_evaluate.py --start 2020-01-01 --end 2026-04-30

Yang dinilai: empat pembanding sederhana (naif, rata-rata hari yang sama, EWMA, HAR biasa), HAR-X, LightGBM,
gabungan keduanya, HAR-X + rezim HMM, dan kalibrasi conformal untuk area harga. Rentang yang menyentuh holdout
ditolak kecuali memakai `--open-holdout --holdout-reason "..."`.

Penjelasan argumen: `python scripts/ml_evaluate.py --help`. Logikanya ada di
`numora_quant/_quant_core_calculation/_1_data_n_research/analytics/ml/`. Cara membaca hasil: `docs/ML.md`.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from numora_quant._quant_core_calculation._1_data_n_research.analytics.ml.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
