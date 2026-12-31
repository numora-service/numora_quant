"""Satu candle yang sudah tutup, dalam bentuk yang dipakai indikator inkremental."""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from ..kit._time import epoch_ms, open_times_ms


@dataclass(frozen=True, slots=True)
class Bar:
    """Candle yang sudah tutup.

    Attributes:
        open_time: Waktu buka dalam milidetik sejak epoch (UTC).
        open, high, low, close: Harga.
        volume: Volume aset dasar (mis. BTC).
        taker_buy_base: Volume beli agresif dalam aset dasar. NaN bila sumbernya tidak punya kolom ini.
    """

    open_time: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    taker_buy_base: float = math.nan

    @classmethod
    def from_kline_event(cls, event: Any) -> Bar:
        """Buat dari `KlineEvent` (pesan kline WebSocket yang sudah dibaca `binance_ws.parse_kline`)."""
        return cls(
            open_time=int(event.open_time),
            open=float(event.open),
            high=float(event.high),
            low=float(event.low),
            close=float(event.close),
            volume=float(event.volume),
            taker_buy_base=float(event.taker_buy_base),
        )


def bars_from_frame(df: pd.DataFrame) -> Iterator[Bar]:
    """Jalan baris demi baris di DataFrame candle (format file store) dan hasilkan `Bar`."""
    if df.empty:
        return
    times = open_times_ms(df).to_numpy()
    columns = [df[name].to_numpy(dtype="float64") for name in ("open", "high", "low", "close", "volume")]
    if "taker_buy_base_asset_volume" in df.columns:
        taker = df["taker_buy_base_asset_volume"].to_numpy(dtype="float64")
    else:
        taker = np.full(len(df), np.nan)
    for i in range(len(df)):
        yield Bar(
            int(times[i]),
            float(columns[0][i]),
            float(columns[1][i]),
            float(columns[2][i]),
            float(columns[3][i]),
            float(columns[4][i]),
            float(taker[i]),
        )


__all__ = ["Bar", "bars_from_frame", "epoch_ms", "open_times_ms"]
