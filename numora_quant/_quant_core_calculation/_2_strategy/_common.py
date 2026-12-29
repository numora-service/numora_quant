"""Jembatan ke indikator batch M2 untuk strategi.

Strategi memakai fungsi batch yang sama dengan yang lulus uji paritas terhadap mode inkremental, supaya nilai
indikator di backtest sama dengan yang nanti dihitung live engine.
"""

from __future__ import annotations

import pandas as pd

from .._1_data_n_research.features.incremental import batch


def batch_atr(bars: pd.DataFrame, period: int) -> pd.Series:
    """ATR Wilder `period` candle, dalam satuan harga. Kosong sampai ada `period` candle."""
    return batch.atr(bars, period=period)["atr"]


def batch_donchian(bars: pd.DataFrame, period: int) -> pd.DataFrame:
    """Channel Donchian `period` candle (termasuk candle itu sendiri): kolom `dc_upper` dan `dc_lower`."""
    return batch.donchian(bars, period=period)[["dc_upper", "dc_lower"]]
