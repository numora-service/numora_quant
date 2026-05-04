"""
VP Context labeler — posisi close terhadap Value Area (VAH/VAL/POC).

Output kolom: ``vpc_label`` dengan nilai:
    "above_VAH"     : close > VAH
    "inside_value"  : VAL <= close <= VAH (di dalam value area)
    "below_VAL"     : close < VAL
    "at_POC"        : |close - POC| <= tol * (VAH - VAL)

Membutuhkan kolom ``vp_poc, vp_vah, vp_val`` (dari feature ``vp``) atau
``tpo_poc, tpo_vah, tpo_val`` sebagai fallback.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..registry import register_labeler


@register_labeler(
    name="vp_context",
    labels=["vpc_label"],
    requires=["close"],  # POC/VAH/VAL dicek manual karena fallback ke TPO
    description="Posisi close terhadap Value Area (above/inside/below/at POC)",
    tier="A",
    scope="daily",
    default_params={"poc_tolerance": 0.05},
    aliases=("vpc",),
    override=True,
)
def vp_context(df: pd.DataFrame, *, poc_tolerance: float = 0.05) -> pd.DataFrame:
    out = df.copy()
    if {"vp_poc", "vp_vah", "vp_val"}.issubset(out.columns):
        poc = out["vp_poc"]; vah = out["vp_vah"]; val = out["vp_val"]
    elif {"tpo_poc", "tpo_vah", "tpo_val"}.issubset(out.columns):
        poc = out["tpo_poc"]; vah = out["tpo_vah"]; val = out["tpo_val"]
    else:
        out["vpc_label"] = pd.array([pd.NA] * len(out), dtype="object")
        return out

    close = out["close"]
    width = (vah - val).replace(0, np.nan)
    near_poc = (close - poc).abs() <= poc_tolerance * width

    label = pd.Series("inside_value", index=out.index, dtype="object")
    label = label.mask(close > vah, "above_VAH")
    label = label.mask(close < val, "below_VAL")
    label = label.mask(near_poc.fillna(False), "at_POC")
    label = label.where(poc.notna(), pd.NA)
    out["vpc_label"] = label
    return out
