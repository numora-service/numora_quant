"""
Forward Return labeler — bin return ``n_bar`` ke depan jadi quantile/threshold.

Output:
    fr_return_<n>  : float forward return (close[t+n] / close[t] - 1)
    fr_label       : kategorikal (default 3 quantile: -1 / 0 / +1)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..registry import register_labeler


@register_labeler(
    name="forward_return",
    labels=["fr_return", "fr_label"],
    requires=["close"],
    description="Forward return + quantile label",
    tier="A",
    scope="any",
    default_params={"n_bar": 1, "n_quantile": 3, "labels": (-1, 0, 1)},
    aliases=("fr",),
    override=True,
)
def forward_return(
    df: pd.DataFrame,
    *,
    n_bar: int = 1,
    n_quantile: int = 3,
    labels: tuple = (-1, 0, 1),
) -> pd.DataFrame:
    out = df.copy()
    fwd = out["close"].shift(-n_bar) / out["close"] - 1
    out["fr_return"] = fwd

    valid = fwd.dropna()
    if len(valid) >= n_quantile and len(set(labels)) == n_quantile:
        try:
            cats = pd.qcut(valid, q=n_quantile, labels=list(labels), duplicates="drop")
            out["fr_label"] = pd.Series(pd.NA, index=out.index, dtype="object")
            out.loc[cats.index, "fr_label"] = cats.astype("int64")
            out["fr_label"] = out["fr_label"].astype("Int64")
        except ValueError:
            out["fr_label"] = pd.array([pd.NA] * len(out), dtype="Int64")
    else:
        out["fr_label"] = pd.array([pd.NA] * len(out), dtype="Int64")
    return out
