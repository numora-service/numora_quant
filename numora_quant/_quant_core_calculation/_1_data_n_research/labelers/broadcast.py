"""
Broadcast label daily ke bar intraday (1m/5m/dst) dengan boundary 08:00.

Use case: label hasil ``apply_labelers`` di Feature_Frame daily mau dipakai
sebagai filter di strategy Pilar 2 yang berjalan di 1m. Tinggal forward-fill
ke setiap bar 1m yang masuk dalam daily bucket.
"""
from __future__ import annotations

from typing import Sequence

import pandas as pd


def _bucket_date(dt: pd.Series, offset_hours: int) -> pd.Series:
    if dt.dt.tz is not None:
        local = dt.dt.tz_convert("UTC")
    else:
        local = dt
    shifted = local - pd.Timedelta(hours=offset_hours)
    return shifted.dt.date


def broadcast_label_to_intraday(
    daily_df: pd.DataFrame,
    intraday_df: pd.DataFrame,
    label_columns: Sequence[str],
    *,
    offset_hours: int = 8,
    suffix: str = "",
) -> pd.DataFrame:
    """Forward-fill label daily \u2192 setiap bar intraday di hari yang sama.

    Args:
        daily_df      : DataFrame dengan kolom ``datetime`` di TF \u2265 daily +
                        kolom-kolom label.
        intraday_df   : DataFrame target (1m/5m/dst) dengan kolom ``datetime``.
        label_columns : daftar nama kolom label yang mau di-broadcast.
        offset_hours  : boundary candle (default 8 = jam 08:00 WITA).
        suffix        : suffix opsional untuk kolom output (mis. ``"_d"``)
                        untuk hindari tabrakan dengan kolom existing intraday.

    Returns:
        Copy ``intraday_df`` dengan kolom label tambahan.
    """
    out = intraday_df.copy()
    daily = daily_df.copy()

    daily["__bucket__"] = _bucket_date(
        pd.to_datetime(daily["datetime"]), offset_hours
    )
    out["__bucket__"] = _bucket_date(
        pd.to_datetime(out["datetime"]), offset_hours
    )

    keep = ["__bucket__"] + list(label_columns)
    daily_small = daily[keep].drop_duplicates(subset="__bucket__", keep="last")

    if suffix:
        rename = {c: f"{c}{suffix}" for c in label_columns}
        daily_small = daily_small.rename(columns=rename)

    out = out.merge(daily_small, on="__bucket__", how="left")
    out = out.drop(columns=["__bucket__"])
    return out


__all__ = ["broadcast_label_to_intraday"]
