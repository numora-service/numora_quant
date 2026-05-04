"""
features/segmented.py — Plug-and-play wrappers untuk feature segment-based
(TPO / Volume Profile / Footprint).

Dulu (Tahap 3-5) handler segment-based di-hardcode di `api.py`. Sekarang mereka
jadi `SegmentedFeatureSpec` biasa di registry — tambah indikator segment-based
baru sama mudahnya dengan tambah indikator column-wise.

Convention `SegmentedFeatureSpec.apply`:
    fn(df, segments, **params) -> df_with_columns
    `segments` = list[dict] hasil Segmented_TPO

Runner di `api.py` akan:
    1. Cek ada tidaknya feature segment-based dalam request user
    2. Compute Segmented_TPO SEKALI (share antar TPO/VP/Footprint)
    3. Loop tiap SegmentedFeatureSpec → apply(df, segments, **params)
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from .registry import register_feature


# =============================================================================
#  TPO  (Time-Price Opportunity profile)
# =============================================================================
@register_feature(
    name="tpo",
    columns=["tpo_poc", "tpo_vah", "tpo_val"],
    requires=["datetime", "high", "low", "close"],
    description="Time-Price Opportunity profile — POC/VAH/VAL per segment",
    tier=3,
    segmented=True,
    default_params={
        "block_size": "30min",
        "ticks_per_row": 1000,
        "va_percent": 70,
        "hours_segment": 24,
    },
    override=True,
)
def _apply_tpo(
    df: pd.DataFrame,
    segments: list[dict[str, Any]],
    *,
    hours_segment: int = 24,
    **_kwargs: Any,
) -> pd.DataFrame:
    """Forward-fill TPO POC/VAH/VAL ke setiap baris yang masuk window segment."""
    out = df.copy()
    for col in ("tpo_poc", "tpo_vah", "tpo_val"):
        if col not in out.columns:
            out[col] = pd.NA

    seg_window = pd.Timedelta(hours=hours_segment)
    for seg in segments:
        try:
            seg_start = pd.to_datetime(seg.get("Anchor_Time"), utc=True)
        except Exception:
            continue
        seg_end = seg_start + seg_window
        mask = (out["datetime"] >= seg_start) & (out["datetime"] < seg_end)
        out.loc[mask, "tpo_poc"] = seg.get("TPO_Poc")
        out.loc[mask, "tpo_vah"] = seg.get("TPO_Vah")
        out.loc[mask, "tpo_val"] = seg.get("TPO_Val")
    return out


# =============================================================================
#  VOLUME PROFILE
# =============================================================================
@register_feature(
    name="vp",
    aliases=["volume_profile"],
    columns=["vp_poc", "vp_vah", "vp_val"],
    requires=["datetime", "high", "low", "close", "volume"],
    description="Volume Profile — POC/VAH/VAL per segment",
    tier=3,
    segmented=True,
    default_params={
        "block_size": "30min",
        "ticks_per_row": 1000,
        "va_percent": 70,
        "hours_segment": 24,
    },
    override=True,
)
def _apply_vp(
    df: pd.DataFrame,
    segments: list[dict[str, Any]],
    *,
    hours_segment: int = 24,
    **_kwargs: Any,
) -> pd.DataFrame:
    out = df.copy()
    for col in ("vp_poc", "vp_vah", "vp_val"):
        if col not in out.columns:
            out[col] = pd.NA

    seg_window = pd.Timedelta(hours=hours_segment)
    for seg in segments:
        try:
            seg_start = pd.to_datetime(seg.get("Anchor_Time"), utc=True)
        except Exception:
            continue
        seg_end = seg_start + seg_window
        mask = (out["datetime"] >= seg_start) & (out["datetime"] < seg_end)
        out.loc[mask, "vp_poc"] = seg.get("VP_Poc")
        out.loc[mask, "vp_vah"] = seg.get("VP_Vah")
        out.loc[mask, "vp_val"] = seg.get("VP_Val")
    return out


# =============================================================================
#  FOOTPRINT (full feature)
# =============================================================================
@register_feature(
    name="footprint",
    columns=[
        "fp_anchor_time",
        "fp_total_volume",
        "fp_delta",
        "fp_imbalance_buy_max",
        "fp_imbalance_sell_max",
        "fp_stacked_buy_count",
        "fp_stacked_sell_count",
        "fp_pace_score",
    ],
    requires=["datetime", "high", "low", "close", "volume"],
    description="Footprint metrics — delta, stacked imbalance, pace score per segment",
    tier=3,
    segmented=True,
    default_params={
        "block_size": "30min",
        "ticks_per_row": 1000,
        "va_percent": 70,
        "hours_segment": 24,
        "imbalance_threshold": 3.0,
        "min_volume_per_level": 1.0,
    },
    override=True,
)
def _apply_footprint(
    df: pd.DataFrame,
    segments: list[dict[str, Any]],
    *,
    imbalance_threshold: float = 3.0,
    min_volume_per_level: float = 1.0,
    **_kwargs: Any,
) -> pd.DataFrame:
    from .footprint import add_footprint_columns_from_segments

    return add_footprint_columns_from_segments(
        df,
        segments,
        imbalance_threshold=imbalance_threshold,
        min_volume_per_level=min_volume_per_level,
    )


__all__ = ["_apply_tpo", "_apply_vp", "_apply_footprint"]
