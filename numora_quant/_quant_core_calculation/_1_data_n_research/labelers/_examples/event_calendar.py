"""
Event Calendar labeler (Tier B) — load CSV dengan kolom (date,label) dan
merge ke Feature_Frame berdasarkan tanggal candle (boundary 08:00 default).

CSV format::

    date,label
    2024-03-13,halving_pre
    2024-03-14,halving_pre
    2024-04-19,halving_day
    2024-11-05,fomc

Kolom output: ``event_label`` (object/NA bila tidak ada event).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from ..registry import register_labeler


def _bucket_date(dt: pd.Series, offset_hours: int) -> pd.Series:
    """Mapping timestamp \u2192 tanggal sesuai offset boundary Numora (default 8h).

    Bar pukul ``08:00 WITA`` masuk tanggal hari yang dimulai pada hari itu.
    """
    if dt.dt.tz is not None:
        local = dt.dt.tz_convert("UTC")
    else:
        local = dt
    shifted = local - pd.Timedelta(hours=offset_hours)
    return shifted.dt.date


@register_labeler(
    name="event_calendar",
    labels=["event_label"],
    requires=["datetime"],
    description="Merge label event dari CSV calendar",
    tier="B",
    scope="any",
    default_params={"path": "configs/event_calendar.csv", "offset_hours": 8},
    aliases=("events",),
    override=True,
)
def event_calendar(
    df: pd.DataFrame,
    *,
    path: str = "configs/event_calendar.csv",
    offset_hours: int = 8,
) -> pd.DataFrame:
    out = df.copy()
    csv_path = Path(path)
    if not csv_path.exists():
        out["event_label"] = pd.array([pd.NA] * len(out), dtype="object")
        return out

    cal = pd.read_csv(csv_path)
    cal["date"] = pd.to_datetime(cal["date"]).dt.date
    cal_map = dict(zip(cal["date"], cal["label"]))

    bucket = _bucket_date(pd.to_datetime(out["datetime"]), offset_hours)
    out["event_label"] = bucket.map(cal_map).astype("object")
    return out
