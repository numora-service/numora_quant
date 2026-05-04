"""
api.py — PINTU TUNGGAL akses data Pilar 1.

Public function:
    load_features(symbol, timeframe, start, end, features=[], source="binance",
                  derivative="spot", cache=True, params=None) -> pd.DataFrame

Pipeline (sesuai blueprint 02_PILAR_1_DATA_RESEARCH.md):
    1. ACQUIRE  → coba parquet_store.read_range; fallback ke API live (Binance default).
    2. NORMALIZE → validate_ohlcv (gerbang schema).
    3. ENRICH   → add_deterministic_features (Tier 1 deterministik).
    4. FEATURE TIER 2/3 → registry.apply_features + handler khusus untuk TPO/VP/Footprint.
    5. CACHE    → simpan hasil parametric ke FeatureCache (L1 RAM + L2 disk).
    6. RETURN   → DataFrame siap dipakai Pilar 2 (Strategy).

Convention untuk fitur dengan parameter (TPO/VP/Footprint):
    Pass params lewat argumen `params`, mis:
        params={
            "tpo":  {"block_size": "30min", "ticks_per_row": 1000, "va_percent": 70, "hours_segment": 24},
            "footprint": {"imbalance_threshold": 3.0, "min_volume_per_level": 1.0},
        }
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from .cache import FeatureCache, make_cache_key
from .features.registry import FEATURE_REGISTRY, apply_features
from .io.base import DataSource, DataSourceError
from .io.parquet_store import ParquetStore
from .normalize.schema import (
    add_deterministic_features,
    validate_ohlcv,
)


def _to_utc(ts) -> pd.Timestamp:
    """Konversi apa pun (str/Timestamp naive/aware) ke UTC tz-aware."""
    t = pd.Timestamp(ts)
    if t.tzinfo is None:
        return t.tz_localize("UTC")
    return t.tz_convert("UTC")


# =============================================================================
#  DEFAULTS
# =============================================================================
_DEFAULT_DATA_DIR = Path("./_offline_data")

# Set fitur yang punya handler khusus (butuh segmenting / parameter ekstra).
_PARAMETRIC_SPECIAL = {"tpo", "vp", "volume_profile", "footprint"}

# Default params kalau user tidak menyediakan.
_DEFAULT_PARAMS = {
    "tpo": {
        "block_size": "30min",
        "ticks_per_row": 1000,
        "va_percent": 70,
        "hours_segment": 24,
    },
    "footprint": {
        "imbalance_threshold": 3.0,
        "min_volume_per_level": 1.0,
    },
}


# =============================================================================
#  SOURCE FACTORY
# =============================================================================
def _resolve_source(source: str) -> DataSource:
    """Bangun DataSource adapter berdasarkan nama. Lazy import biar enteng."""
    s = source.lower()
    if s == "binance":
        from .io.binance_api import BinanceAPI  # noqa: WPS433 — lazy
        return BinanceAPI()
    raise DataSourceError(
        f"Sumber '{source}' belum diimplementasi. "
        "Tersedia: 'binance'. (hyperliquid/aster/binance_vision menyusul)"
    )


# =============================================================================
#  TIER 2/3 SPECIAL HANDLERS
# =============================================================================
def _apply_tpo_features(df: pd.DataFrame, params: dict[str, Any]) -> pd.DataFrame:
    """Tambahkan kolom tpo_poc/tpo_vah/tpo_val ke df (forward-fill per segment).

    Pure compute (no Plotly). Pakai Segmented_TPO + Generate_Value_Area dari
    _tpo_compute. Tidak mengubah logika TPO existing — hanya membungkus.
    """
    from .features._tpo_compute import Segmented_TPO  # lazy: hindari Plotly

    if df.empty:
        df = df.assign(tpo_poc=pd.NA, tpo_vah=pd.NA, tpo_val=pd.NA)
        return df

    block_size = params.get("block_size", "30min")
    ticks_per_row = params.get("ticks_per_row", 1000)
    va_percent = params.get("va_percent", 70)
    hours_segment = params.get("hours_segment", 24)

    symbol = (
        str(df["symbol"].iloc[0]) if "symbol" in df.columns and len(df) else "UNKNOWN"
    )

    try:
        segments = Segmented_TPO(
            df, symbol, block_size, ticks_per_row, va_percent, hours_segment
        )
    except Exception:
        df = df.assign(tpo_poc=pd.NA, tpo_vah=pd.NA, tpo_val=pd.NA)
        return df

    out = df.copy()
    out["tpo_poc"] = pd.NA
    out["tpo_vah"] = pd.NA
    out["tpo_val"] = pd.NA
    out["vp_poc"] = pd.NA
    out["vp_vah"] = pd.NA
    out["vp_val"] = pd.NA

    seg_hours = pd.Timedelta(hours=hours_segment)
    for seg in segments:
        try:
            seg_start = pd.to_datetime(seg.get("Anchor_Time"), utc=True)
        except Exception:
            continue
        seg_end = seg_start + seg_hours
        mask = (out["datetime"] >= seg_start) & (out["datetime"] < seg_end)
        out.loc[mask, "tpo_poc"] = seg.get("TPO_Poc")
        out.loc[mask, "tpo_vah"] = seg.get("TPO_Vah")
        out.loc[mask, "tpo_val"] = seg.get("TPO_Val")
        out.loc[mask, "vp_poc"] = seg.get("VP_Poc")
        out.loc[mask, "vp_vah"] = seg.get("VP_Vah")
        out.loc[mask, "vp_val"] = seg.get("VP_Val")

    return out


def _apply_footprint_features(df: pd.DataFrame, params: dict[str, Any]) -> pd.DataFrame:
    """Tambahkan 8 kolom FOOTPRINT_FEATURES ke df."""
    from .features._tpo_compute import Segmented_TPO  # lazy
    from .features.footprint import add_footprint_columns_from_segments

    if df.empty:
        return df

    block_size = params.get("block_size", "30min")
    ticks_per_row = params.get("ticks_per_row", 1000)
    va_percent = params.get("va_percent", 70)
    hours_segment = params.get("hours_segment", 24)
    threshold = params.get("imbalance_threshold", 3.0)
    min_vol = params.get("min_volume_per_level", 1.0)

    symbol = (
        str(df["symbol"].iloc[0]) if "symbol" in df.columns and len(df) else "UNKNOWN"
    )

    try:
        segments = Segmented_TPO(
            df, symbol, block_size, ticks_per_row, va_percent, hours_segment
        )
    except Exception:
        return df

    return add_footprint_columns_from_segments(
        df,
        segments,
        imbalance_threshold=threshold,
        min_volume_per_level=min_vol,
    )


# =============================================================================
#  PUBLIC API
# =============================================================================
@dataclass
class FeatureLoader:
    """Service object yang menyatukan store + cache + sumber.

    Sengaja dibuat class supaya gampang di-mock di test (misal pakai dummy
    DataSource di test_pillar1_tahap3.py) dan punya state cache yang persistent.
    """

    data_dir: Path = _DEFAULT_DATA_DIR
    store: ParquetStore | None = None
    cache: FeatureCache | None = None

    def __post_init__(self) -> None:
        self.data_dir = Path(self.data_dir)
        self.store = self.store or ParquetStore(self.data_dir)
        self.cache = self.cache or FeatureCache(self.data_dir / "_cache")

    # ------------------------------------------------------------------ public
    def load_features(
        self,
        symbol: str,
        timeframe: str,
        start: pd.Timestamp,
        end: pd.Timestamp,
        *,
        features: list[str] | None = None,
        source: str = "binance",
        derivative: str = "spot",
        cache: bool = True,
        params: dict[str, dict[str, Any]] | None = None,
        force_refresh: bool = False,
    ) -> pd.DataFrame:
        features = list(features or [])
        params = params or {}
        start = _to_utc(start)
        end = _to_utc(end)

        # 1. CACHE HIT?
        cache_key = make_cache_key(
            symbol=symbol,
            timeframe=timeframe,
            start=start,
            end=end,
            features=features,
            params=params,
            derivative=derivative,
        )
        if cache and not force_refresh:
            hit = self.cache.get(cache_key)
            if hit is not None:
                return hit

        # 2. ACQUIRE — parquet → fallback API
        df_core = self.store.read_range(
            symbol, timeframe, start, end, derivative=derivative
        )
        if df_core.empty:
            adapter = _resolve_source(source)
            df_core = adapter.fetch_klines(
                symbol, timeframe, start, end, derivative=derivative
            )
            if not df_core.empty:
                # Persistent ke parquet sebagai source-of-truth Tier 1.
                try:
                    self.store.upsert(
                        df_core, symbol, timeframe, derivative=derivative
                    )
                except Exception:
                    pass

        # 3. NORMALIZE & TIER-1 DETERMINISTIC
        if not df_core.empty:
            df_core = validate_ohlcv(df_core, strict=False)
            df_core = add_deterministic_features(df_core)

        # 4. APPLY FEATURES
        out = self._apply_all_features(df_core, features, params)

        # 5. CACHE PUT
        if cache:
            self.cache.put(cache_key, out)

        return out

    # --------------------------------------------------------------- internals
    def _apply_all_features(
        self,
        df: pd.DataFrame,
        features: list[str],
        params: dict[str, dict[str, Any]],
    ) -> pd.DataFrame:
        if df.empty or not features:
            return df

        # Pisahkan registry-feature vs special TPO/VP/Footprint.
        registry_names = [f for f in features if f in FEATURE_REGISTRY]
        special_names = [f for f in features if f in _PARAMETRIC_SPECIAL]

        out = df

        # Registry features (saat ini: aggression z-score)
        if registry_names:
            out = apply_features(out, registry_names, params)

        # Special: TPO
        if any(n in {"tpo"} for n in special_names):
            tpo_params = {**_DEFAULT_PARAMS["tpo"], **params.get("tpo", {})}
            out = _apply_tpo_features(out, tpo_params)

        # Special: Volume Profile (alias vp / volume_profile)
        # Catatan: _apply_tpo_features sudah menulis vp_poc/vp_vah/vp_val
        # sekaligus tpo_*. Jadi kalau user minta VP tanpa TPO, kita panggil
        # _apply_tpo_features sekali dan biarkan kolom tpo_* ada.
        if (
            any(n in {"vp", "volume_profile"} for n in special_names)
            and "vp_poc" not in out.columns
        ):
            vp_params = {**_DEFAULT_PARAMS["tpo"], **params.get("vp", {})}
            out = _apply_tpo_features(out, vp_params)

        # Special: Footprint
        if "footprint" in special_names:
            fp_params = {
                **_DEFAULT_PARAMS["tpo"],
                **_DEFAULT_PARAMS["footprint"],
                **params.get("footprint", {}),
            }
            out = _apply_footprint_features(out, fp_params)

        return out


# =============================================================================
#  MODULE-LEVEL CONVENIENCE
# =============================================================================
_default_loader: FeatureLoader | None = None


def _get_default_loader() -> FeatureLoader:
    global _default_loader
    if _default_loader is None:
        _default_loader = FeatureLoader()
    return _default_loader


def load_features(
    symbol: str,
    timeframe: str,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    features: list[str] | None = None,
    source: str = "binance",
    derivative: str = "spot",
    cache: bool = True,
    params: dict[str, dict[str, Any]] | None = None,
    force_refresh: bool = False,
) -> pd.DataFrame:
    """Module-level shortcut yang pakai FeatureLoader default."""
    return _get_default_loader().load_features(
        symbol,
        timeframe,
        start,
        end,
        features=features,
        source=source,
        derivative=derivative,
        cache=cache,
        params=params,
        force_refresh=force_refresh,
    )


__all__ = ["FeatureLoader", "load_features"]
