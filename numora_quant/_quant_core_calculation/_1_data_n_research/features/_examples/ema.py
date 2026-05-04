"""
EMA — Exponential Moving Average (multi-period).

Default ship 3 EMA: 9, 21, 50.
Output:
    ema_9, ema_21, ema_50

Mau periode lain? Override params:
    load_features(..., features=["ema"], params={"ema": {"periods": [10, 30, 100]}})
"""

from __future__ import annotations

from typing import Iterable

import pandas as pd

from ..registry import register_feature


_DEFAULT_PERIODS = (9, 21, 50)
_DEFAULT_COLUMNS = [f"ema_{p}" for p in _DEFAULT_PERIODS]


@register_feature(
    name="ema",
    columns=_DEFAULT_COLUMNS,
    requires=["close"],
    description="Exponential Moving Average \u2014 multi-period (default 9/21/50)",
    tier=2,
    default_params={"periods": list(_DEFAULT_PERIODS)},
    override=True,
)
def ema(
    df: pd.DataFrame,
    *,
    periods: Iterable[int] = _DEFAULT_PERIODS,
) -> pd.DataFrame:
    if df.empty:
        out = df.copy()
        for p in periods:
            out[f"ema_{p}"] = pd.NA
        return out

    out = df.copy()
    for p in periods:
        col = f"ema_{p}"
        out[col] = out["close"].ewm(span=int(p), adjust=False).mean()
    return out
