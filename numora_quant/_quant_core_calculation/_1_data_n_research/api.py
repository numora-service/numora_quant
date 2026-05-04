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
# Penting: import package `features` (bukan langsung registry) untuk memicu
# side-effect side: registrasi TPO/VP/Footprint + auto-discovery custom plugin.
from . import features as _features_pkg  # noqa: F401
from .features.registry import (
    FEATURE_REGISTRY,
    UnknownFeatureError,
    apply_features,
    get_feature,
    list_features,
    resolve_name,
)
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

# Default segment params (dipakai untuk Segmented_TPO satu kali, di-share antar
# TPO/VP/Footprint dan plugin segmented lain). User bisa override via
# params={"_segment": {...}} atau lewat default_params spec masing-masing.
_SEGMENT_DEFAULTS = {
    "block_size": "30min",
    "ticks_per_row": 1000,
    "va_percent": 70,
    "hours_segment": 24,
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
#  SEGMENTED RUNNER (TPO/VP/Footprint + plugin segmented user)
# =============================================================================
def _build_segments(
    df: pd.DataFrame, segment_params: dict[str, Any]
) -> list[dict[str, Any]] | None:
    """Compute Segmented_TPO sekali — di-share semua feature segmented."""
    from .features._tpo_compute import Segmented_TPO  # lazy: avoid Plotly

    if df.empty:
        return None

    p = {**_SEGMENT_DEFAULTS, **segment_params}
    symbol = (
        str(df["symbol"].iloc[0]) if "symbol" in df.columns and len(df) else "UNKNOWN"
    )
    try:
        return Segmented_TPO(
            df,
            symbol,
            p["block_size"],
            p["ticks_per_row"],
            p["va_percent"],
            p["hours_segment"],
        )
    except Exception:
        return None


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
        """Generic plug-and-play runner.

        Alur:
            1. Resolve nama (alias → canonical), skip yang tidak dikenal.
            2. Pisahkan column-wise vs segmented berdasarkan spec.is_segmented.
            3. Apply column-wise via apply_features().
            4. Kalau ada segmented, build Segmented_TPO 1x → loop apply.
        """
        if df.empty or not features:
            return df

        column_specs = []
        segmented_specs = []
        for raw in features:
            try:
                spec = get_feature(raw)
            except UnknownFeatureError:
                continue
            if spec.is_segmented:
                segmented_specs.append(spec)
            else:
                column_specs.append(spec)

        out = df

        # ---- Column-wise (Tier 2 generik) ----
        if column_specs:
            out = apply_features(
                out, [s.name for s in column_specs], params, skip_segmented=True
            )

        # ---- Segmented (Tier 3) ----
        if segmented_specs:
            seg_params = {**_SEGMENT_DEFAULTS, **params.get("_segment", {})}
            # User boleh override via params["tpo"]["block_size"] dst — ambil yang ada.
            for key in ("block_size", "ticks_per_row", "va_percent", "hours_segment"):
                for fname in ("tpo", "vp", "footprint"):
                    if fname in params and key in params[fname]:
                        seg_params[key] = params[fname][key]

            segments = _build_segments(out, seg_params)
            if segments is None:
                # Tetap tulis kolom NA supaya schema downstream stabil.
                for spec in segmented_specs:
                    spec.validate_input(out)
                    for col in spec.columns:
                        if col not in out.columns:
                            out[col] = pd.NA
                return out

            for spec in segmented_specs:
                spec.validate_input(out)
                merged_params = {
                    **spec.default_params,
                    **seg_params,
                    **params.get(spec.name, {}),
                }
                out = spec.apply(out, segments, **merged_params)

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
