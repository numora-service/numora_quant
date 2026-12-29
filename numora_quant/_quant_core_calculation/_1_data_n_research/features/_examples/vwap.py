"""
VWAP — Volume-Weighted Average Price + bands

Hitung VWAP dengan reset harian (anchor "day"), session, atau no-reset.
Output kolom:
    vwap          : harga rata-rata tertimbang volume
    vwap_upper    : VWAP + num_dev * std (deviasi tertimbang)
    vwap_lower    : VWAP - num_dev * std
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..registry import register_feature


@register_feature(
    name="vwap",
    columns=["vwap", "vwap_upper", "vwap_lower"],
    requires=["datetime", "high", "low", "close", "volume"],
    description="Volume-Weighted Average Price + bands (anchor harian / session)",
    tier=2,
    default_params={"anchor": "day", "num_dev": 1.0},
    override=True,
)
def vwap(
    df: pd.DataFrame,
    *,
    anchor: str = "day",
    num_dev: float = 1.0,
) -> pd.DataFrame:
    """Compute VWAP dengan band ± num_dev × std tertimbang volume.

    Args:
        anchor : "day" (reset tiap hari kalender), "session" (8 jam window),
                 "none" (kumulatif sepanjang DataFrame).
        num_dev: jumlah deviasi standar untuk upper/lower band.
    """
    if df.empty:
        return df.assign(vwap=pd.NA, vwap_upper=pd.NA, vwap_lower=pd.NA)

    out = df.copy()
    typical = (out["high"] + out["low"] + out["close"]) / 3.0
    pv = typical * out["volume"]

    if anchor == "day":
        # Group by tanggal (gunakan datetime di tz apa pun \u2014 .dt.date OK)
        bucket = out["datetime"].dt.tz_convert("UTC").dt.date if out["datetime"].dt.tz is not None else out["datetime"].dt.date
    elif anchor == "session":
        # Bucket per 8 jam UTC (sesi Asia/Eropa/US kasar). Satuan kolom disamakan ke milidetik dulu:
        # astype("int64") memberi angka dalam satuan kolom (store memakai ms), jadi pembagi nanodetik
        # membuat semua baris jatuh ke satu bucket dan VWAP tidak pernah reset.
        stamps = out["datetime"]
        if stamps.dt.tz is not None:
            stamps = stamps.dt.tz_convert("UTC").dt.tz_localize(None)
        bucket = stamps.dt.as_unit("ms").astype("int64") // (8 * 3600 * 1000)
    else:
        # No reset: bucket dummy konstan
        bucket = pd.Series(0, index=out.index)

    cum_pv = pv.groupby(bucket).cumsum()
    cum_vol = out["volume"].groupby(bucket).cumsum().replace(0, np.nan)
    out["vwap"] = cum_pv / cum_vol

    # Volume-weighted variance ala Roger-Satchell sederhana
    diff_sq = (typical - out["vwap"]) ** 2 * out["volume"]
    cum_diff = diff_sq.groupby(bucket).cumsum()
    weighted_var = cum_diff / cum_vol
    weighted_std = np.sqrt(weighted_var.fillna(0))
    out["vwap_upper"] = out["vwap"] + num_dev * weighted_std
    out["vwap_lower"] = out["vwap"] - num_dev * weighted_std
    return out
