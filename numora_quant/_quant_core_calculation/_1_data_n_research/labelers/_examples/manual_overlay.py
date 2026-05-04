"""
Manual Overlay labeler (Tier C) — load anotasi manual dari YAML dan
override label sebelumnya. Untuk edge case yang tidak bisa di-automate.

YAML format::

    overlays:
      - start: 2024-11-05  # inclusive (boundary 08:00 default)
        end:   2024-11-06  # exclusive
        label: us_election
      - start: 2024-12-31
        end:   2025-01-02
        label: year_end_window

Kolom output: ``manual_label`` (object/NA).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from ..registry import register_labeler


def _bucket_date(dt: pd.Series, offset_hours: int) -> pd.Series:
    if dt.dt.tz is not None:
        local = dt.dt.tz_convert("UTC")
    else:
        local = dt
    shifted = local - pd.Timedelta(hours=offset_hours)
    return shifted.dt.date


@register_labeler(
    name="manual_overlay",
    labels=["manual_label"],
    requires=["datetime"],
    description="Manual annotation overlay dari YAML",
    tier="C",
    scope="any",
    default_params={"path": "configs/manual_overlay.yaml", "offset_hours": 8},
    aliases=("manual",),
    override=True,
)
def manual_overlay(
    df: pd.DataFrame,
    *,
    path: str = "configs/manual_overlay.yaml",
    offset_hours: int = 8,
) -> pd.DataFrame:
    out = df.copy()
    out["manual_label"] = pd.array([pd.NA] * len(out), dtype="object")

    yaml_path = Path(path)
    if not yaml_path.exists():
        return out

    try:
        import yaml
    except ImportError:
        return out

    cfg = yaml.safe_load(yaml_path.read_text()) or {}
    overlays = cfg.get("overlays", [])
    if not overlays:
        return out

    bucket = _bucket_date(pd.to_datetime(out["datetime"]), offset_hours)
    for entry in overlays:
        start = pd.to_datetime(entry["start"]).date()
        end = pd.to_datetime(entry["end"]).date()
        mask = (bucket >= start) & (bucket < end)
        if mask.any():
            out.loc[mask, "manual_label"] = entry["label"]
    return out
