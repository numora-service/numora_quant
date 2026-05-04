"""
io/base.py — Protocol untuk semua adapter sumber data.

Filosofi:
    Setiap exchange (Binance, Hyperliquid, Aster, Binance Vision) wajib
    mengimplementasikan interface ini supaya bisa dipakai bergantian oleh
    `api.load_features()` tanpa mengubah pipeline downstream.

Output dari fetch_klines() WAJIB lolos `validate_ohlcv()` di normalize.schema
sebelum dikembalikan, supaya tier 1 selalu konsisten antar sumber.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

import pandas as pd


# =============================================================================
#  EXCEPTIONS
# =============================================================================
class DataSourceError(RuntimeError):
    """Error generik dari adapter sumber data."""


class RateLimitError(DataSourceError):
    """Adapter kena rate limit dari exchange."""


class SymbolNotFoundError(DataSourceError):
    """Symbol/timeframe tidak tersedia di exchange ini."""


# =============================================================================
#  PROTOCOL
# =============================================================================
@runtime_checkable
class DataSource(Protocol):
    """Kontrak minimum yang harus dipenuhi setiap adapter sumber data.

    Implementasi konkret ada di:
        - io/binance_api.py    (Binance Spot + USDⓈ-M Futures REST)
        - io/binance_vision.py (Binance Vision bulk CSV — eksperimental)
        - io/hyperliquid.py
        - io/aster.py
    """

    name: str  # "binance", "binance_vision", "hyperliquid", "aster"

    def fetch_klines(
        self,
        symbol: str,
        timeframe: str,
        start: pd.Timestamp,
        end: pd.Timestamp,
        *,
        derivative: str = "spot",
    ) -> pd.DataFrame:
        """Ambil candle OHLCV dari exchange.

        Args:
            symbol: Pasar (mis. "BTCUSDT").
            timeframe: Interval candle ("1m", "5m", "1h", "1d", ...).
            start, end: Inclusive UTC tz-aware.
            derivative: "spot" | "usdm" | "coinm".

        Returns:
            DataFrame dengan kolom REQUIRED_OHLCV_COLUMNS dari schema.py:
            datetime (UTC tz-aware), open, high, low, close, volume,
            taker_buy_base_asset_volume, symbol, timeframe.
            (`trades` opsional, ditambahkan kalau exchange menyediakan).

            DataFrame harus sudah lewat validate_ohlcv() — caller bisa
            langsung pakai add_deterministic_features().

        Raises:
            DataSourceError | RateLimitError | SymbolNotFoundError
        """
        ...


__all__ = [
    "DataSource",
    "DataSourceError",
    "RateLimitError",
    "SymbolNotFoundError",
]
