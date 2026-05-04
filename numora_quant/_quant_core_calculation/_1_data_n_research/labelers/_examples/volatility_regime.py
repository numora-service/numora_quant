"""
Volatility Regime labeler — kategorisasi low/normal/high berdasarkan ATR percentile.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..registry import register_labeler


def _atr(df: pd.DataFrame, period: int) -> pd.Series:
    high = df["high"]
    low = df["low"]
    close = df["close"]
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            (high - low),
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.rolling(period).mean()


@register_labeler(
    name="volatility_regime",
    labels=["vol_regime", "atr"],
    requires=["high", "low", "close"],
    description="Low / normal / high regime dari ATR percentile rolling",
    tier="A",
    scope="any",
    default_params={"period": 14, "lookback": 60, "low_q": 0.33, "high_q": 0.67},
    aliases=("vol_reg",),
    override=True,
)
def volatility_regime(
    df: pd.DataFrame,
    *,
    period: int = 14,
    lookback: int = 60,
    low_q: float = 0.33,
    high_q: float = 0.67,
) -> pd.DataFrame:
    out = df.copy()
    atr = _atr(out, period)
    out["atr"] = atr

    low_thr = atr.rolling(lookback).quantile(low_q)
    high_thr = atr.rolling(lookback).quantile(high_q)

    label = pd.Series("normal", index=out.index, dtype="object")
    label = label.mask(atr < low_thr, "low")
    label = label.mask(atr > high_thr, "high")
    label = label.where(atr.notna() & high_thr.notna(), pd.NA)
    out["vol_regime"] = label
    return out
