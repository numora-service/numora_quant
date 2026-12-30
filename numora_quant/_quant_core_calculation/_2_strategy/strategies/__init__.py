"""Kontrak strategi dan strategi acuan.

Strategi = fungsi murni `(candle, parameter) -> tabel sinyal`. Penjelasan kolom ada di `base.py`.
"""

from . import meta_filter, reference, tsmom  # noqa: F401  (mengisi STRATEGY_REGISTRY)
from .base import (
    BAR_COLUMNS,
    SIGNAL_COLUMNS,
    STRATEGY_REGISTRY,
    PlotFunction,
    SignalError,
    SignalFunction,
    StrategySpec,
    empty_signals,
    get_strategy,
    register_strategy,
    validate_signals,
)

__all__ = [
    "BAR_COLUMNS",
    "SIGNAL_COLUMNS",
    "STRATEGY_REGISTRY",
    "PlotFunction",
    "SignalError",
    "SignalFunction",
    "StrategySpec",
    "empty_signals",
    "get_strategy",
    "register_strategy",
    "validate_signals",
]
