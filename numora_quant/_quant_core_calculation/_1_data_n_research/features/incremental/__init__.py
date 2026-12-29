"""Indikator inkremental (M2): dihitung per candle tutup, hasilnya sama dengan mode batch.

Pemakaian singkat:

    pipeline = FeaturePipeline.from_names(["ema", "atr", "session_stats"], timeframe="1m")
    values = pipeline.update(bar)            # satu candle tutup
    frame = pipeline.run(df)                 # putar ulang DataFrame candle

Menambah indikator: tulis fungsi batch dan class inkremental, daftarkan dengan `register_incremental`.
Uji paritas di `tests/test_incremental_features.py` otomatis ikut mengujinya.
"""

from . import indicators as _indicators  # noqa: F401  (mendaftarkan indikator)
from .bar import Bar, bars_from_frame, epoch_ms, open_times_ms
from .base import (
    INCREMENTAL_REGISTRY,
    IncrementalIndicator,
    IncrementalSpec,
    get_incremental,
    incremental_catalog,
    make_indicator,
    register_incremental,
)
from .indicators import default_indicators
from .parity import ParityReport, check_causality, check_parity, check_resume
from .pipeline import BarGapError, BarOrderError, FeaturePipeline

__all__ = [
    "INCREMENTAL_REGISTRY",
    "Bar",
    "BarGapError",
    "BarOrderError",
    "FeaturePipeline",
    "IncrementalIndicator",
    "IncrementalSpec",
    "ParityReport",
    "bars_from_frame",
    "check_causality",
    "check_parity",
    "check_resume",
    "default_indicators",
    "epoch_ms",
    "get_incremental",
    "incremental_catalog",
    "make_indicator",
    "open_times_ms",
    "register_incremental",
]
