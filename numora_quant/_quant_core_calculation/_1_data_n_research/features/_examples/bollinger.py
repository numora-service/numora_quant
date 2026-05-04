"""
Bollinger Bands — moving average ± k × std.

Output:
    bb_mid    : SMA(period)
    bb_upper  : SMA + num_dev × rolling std
    bb_lower  : SMA - num_dev × rolling std
    bb_width  : (upper - lower) / mid \u2014 normalized volatility proxy
"""

from __future__ import annotations

import pandas as pd

from ..registry import register_feature


@register_feature(
    name="bollinger",
    aliases=["bb"],
    columns=["bb_mid", "bb_upper", "bb_lower", "bb_width"],
    requires=["close"],
    description="Bollinger Bands \u2014 SMA \u00b1 k\u00b7std + width",
    tier=2,
    default_params={"period": 20, "num_dev": 2.0},
    override=True,
)
def bollinger(
    df: pd.DataFrame,
    *,
    period: int = 20,
    num_dev: float = 2.0,
) -> pd.DataFrame:
    if df.empty:
        return df.assign(bb_mid=pd.NA, bb_upper=pd.NA, bb_lower=pd.NA, bb_width=pd.NA)

    out = df.copy()
    rolling = out["close"].rolling(window=period, min_periods=max(2, period // 4))
    mid = rolling.mean()
    std = rolling.std()

    out["bb_mid"] = mid
    out["bb_upper"] = mid + num_dev * std
    out["bb_lower"] = mid - num_dev * std
    out["bb_width"] = (out["bb_upper"] - out["bb_lower"]) / mid.replace(0, pd.NA)
    return out
