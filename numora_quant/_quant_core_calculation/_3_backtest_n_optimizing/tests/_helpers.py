"""Pembuat data buatan untuk tes backtest. Semua bertanggal 2024, di luar holdout."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import numpy as np
import pandas as pd

from numora_quant._quant_core_calculation._2_strategy.risk import SymbolFilters
from numora_quant._quant_core_calculation._2_strategy.strategies.base import empty_signals

T0 = 1_704_067_200_000  # 2024-01-01 00:00 UTC
MINUTE = 60_000
HOUR = 3_600_000
DAY = 86_400_000
FILTERS = SymbolFilters("BTCUSDT", Decimal("0.1"), Decimal("0.001"), Decimal("0.001"), Decimal("5"))
FLAT = (100.0, 100.0, 100.0, 100.0)


def make_bars(rows: list[tuple[float, float, float, float]], *, step: int = HOUR, start: int = T0) -> pd.DataFrame:
    """Tabel candle dari daftar (open, high, low, close)."""
    frame = pd.DataFrame(rows, columns=["open", "high", "low", "close"], dtype=float)
    frame.insert(0, "open_time", start + np.arange(len(rows), dtype="int64") * step)
    frame["volume"] = 1.0
    return frame


def make_signals(bars: pd.DataFrame, entries: dict[int, dict[str, Any]]) -> pd.DataFrame:
    """Tabel sinyal: `entries[i]` berisi kolom yang diisi di baris i."""
    out = empty_signals(bars.index)
    for index, values in entries.items():
        for column, value in values.items():
            out.loc[index, column] = value
    return out


def random_bars(n: int, *, seed: int = 1, step: int = HOUR, start: int = T0, vol: float = 0.004) -> pd.DataFrame:
    """Jalan acak tanpa arah: tidak ada keunggulan yang bisa ditemukan di sini."""
    rng = np.random.default_rng(seed)
    close = 30_000.0 * np.exp(np.cumsum(rng.normal(0.0, vol, n)))
    open_ = np.r_[close[0], close[:-1]]
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0.0, vol / 4, n)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0.0, vol / 4, n)))
    return pd.DataFrame(
        {
            "open_time": start + np.arange(n, dtype="int64") * step,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": 1.0,
        }
    )


def raw_klines(bars: pd.DataFrame, step: int = MINUTE) -> list[list[Any]]:
    """Ubah tabel candle ke baris klines mentah Binance (12 elemen) untuk ditulis ke store sementara."""
    rows: list[list[Any]] = []
    for row in bars.itertuples(index=False):
        rows.append(
            [
                int(row.open_time),
                str(row.open),
                str(row.high),
                str(row.low),
                str(row.close),
                "1.0",
                int(row.open_time) + step - 1,
                "100.0",
                10,
                "0.5",
                "50.0",
                "0",
            ]
        )
    return rows
