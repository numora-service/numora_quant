"""
Feature Registry — central catalog dari semua fitur turunan yang bisa
ditambahkan ke Feature_Frame.

Filosofi:
    UI Pilar 1 menampilkan checkbox feature; user toggle → load_features()
    membaca registry untuk tahu fungsi enrich mana yang perlu dipanggil.

    Setiap entry registry berisi:
        - name        : key publik (mis. "tpo", "footprint", "vp", "aggression")
        - tier        : 1 (deterministik, pre-computed di parquet)
                        2 (parametrik, on-the-fly + cache)
                        3 (footprint, fitur penuh)
        - default_params : kwargs default
        - apply       : callable(df, **params) -> df_with_new_columns
        - columns     : list nama kolom yang dihasilkan
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import pandas as pd

from . import aggression as _aggression


# =============================================================================
#  ENTRY DEFINITION
# =============================================================================
@dataclass(frozen=True)
class FeatureSpec:
    name: str
    tier: int
    columns: list[str]
    apply: Callable[..., pd.DataFrame]
    default_params: dict = field(default_factory=dict)


# =============================================================================
#  ADAPTER FUNCTIONS
#  Setiap adapter membungkus modul existing supaya signature-nya seragam:
#      apply(df, **params) -> df dengan kolom baru
# =============================================================================
def _apply_aggression_zscore(df: pd.DataFrame, *, lookback: int = 100) -> pd.DataFrame:
    """Wrapper di atas Aggression existing — TIDAK mengubah logika asli."""
    df = df.copy()

    if "delta" not in df.columns:
        # Bila belum ada delta (compute deterministic tier 1), hitung dulu
        if "taker_buy_base_asset_volume" in df.columns and "volume" in df.columns:
            df["taker_sell_vol"] = df["volume"] - df["taker_buy_base_asset_volume"]
            df["delta"] = df["taker_buy_base_asset_volume"] - df["taker_sell_vol"]

    if "delta" not in df.columns:
        df["delta_zscore"] = pd.NA
        df["is_buy_spike"] = False
        df["is_sell_spike"] = False
        return df

    # Z-score rolling — replikasi logic numora_aggression_function tapi rolling
    rolling = df["delta"].rolling(window=lookback, min_periods=max(10, lookback // 4))
    mean = rolling.mean()
    std = rolling.std()

    df["delta_zscore"] = (df["delta"] - mean) / std.replace(0, pd.NA)
    df["is_buy_spike"]  = df["delta_zscore"] >= 3
    df["is_sell_spike"] = df["delta_zscore"] <= -3
    return df


# =============================================================================
#  REGISTRY
# =============================================================================
FEATURE_REGISTRY: dict[str, FeatureSpec] = {
    "aggression": FeatureSpec(
        name="aggression",
        tier=2,
        columns=["delta_zscore", "is_buy_spike", "is_sell_spike"],
        apply=_apply_aggression_zscore,
        default_params={"lookback": 100},
    ),
    # Catatan: TPO, VP, Footprint butuh "segmenting" (Segmented_TPO)
    # yang tidak fit ke pola apply(df) sederhana — mereka di-handle khusus
    # di api.load_features() karena butuh parameter tambahan
    # (block_size, ticks_per_row, va_percent, hours).
}


# =============================================================================
#  PUBLIC HELPERS
# =============================================================================
def list_features(tier: int | None = None) -> list[str]:
    """Daftar nama feature yang terdaftar, opsional filter by tier."""
    if tier is None:
        return sorted(FEATURE_REGISTRY.keys())
    return sorted(name for name, spec in FEATURE_REGISTRY.items() if spec.tier == tier)


def apply_features(
    df: pd.DataFrame,
    feature_names: list[str],
    params_overrides: dict[str, dict] | None = None,
) -> pd.DataFrame:
    """Apply daftar feature ke df secara berurutan.

    Args:
        df: DataFrame dasar (sudah ter-validasi schema).
        feature_names: list nama feature dari registry.
        params_overrides: opsional, override default_params per feature.
                          Contoh: {"aggression": {"lookback": 200}}

    Returns:
        df copy dengan kolom-kolom feature ditambahkan.
    """
    out = df.copy()
    overrides = params_overrides or {}

    for name in feature_names:
        spec = FEATURE_REGISTRY.get(name)
        if spec is None:
            continue
        params = {**spec.default_params, **overrides.get(name, {})}
        out = spec.apply(out, **params)

    return out
