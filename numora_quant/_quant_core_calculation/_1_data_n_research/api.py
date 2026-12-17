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
        self.data_dir   = Path(self.data_dir)
        self.store      = self.store or ParquetStore(self.data_dir)
        self.cache      = self.cache or FeatureCache(self.data_dir / "_cache")

    # ------------------------------------------------------------------ public
    def load_features(
        self,
        symbol          : str,
        timeframe       : str,
        start           : pd.Timestamp,
        end             : pd.Timestamp,
        *,
        features        : list[str] | None                  = None,
        source          : str                               = "binance",
        derivative      : str                               = "spot",
        cache           : bool                              = True,
        params          : dict[str, dict[str, Any]] | None  = None,
        force_refresh   : bool                              = False,
        
    ) -> pd.DataFrame:
        """ Ambil Dataframe + fitur tambahan
        
        Pipeline:
            1. Membuat Cache Key berdasarkan parameter input
            2. Ambil data parquete offline
            3. Normalize Data Parquete
            4. Menambahkan fitur untuk di analisis
            5. Menyimpan data ke cache dengan Cache Key

        Args:
            symbol (str): _description_
            timeframe (str): _description_
            start (pd.Timestamp): _description_
            end (pd.Timestamp): _description_
            features (list[str] | None, optional): _description_. Defaults to None.
            source (str, optional): _description_. Defaults to "binance".
            derivative (str, optional): _description_. Defaults to "spot".
            cache (bool, optional): _description_. Defaults to True.
            params (dict[str, dict[str, Any]] | None, optional): _description_. Defaults to None.
            force_refresh (bool, optional): _description_. Defaults to False.

        Returns:
            pd.DataFrame: _description_
        """
        
        features    = list(features or [])
        params      = params or {}
        start       = _to_utc(start)
        end         = _to_utc(end)

        # 1. CACHE HIT?
        cache_key = make_cache_key(
            symbol      = symbol,
            timeframe   = timeframe,
            start       = start,
            end         = end,
            features    = features,
            params      = params,
            derivative  =derivative,
        )
        if cache and not force_refresh:
            hit = self.cache.get(cache_key)
            if hit is not None:
                return hit

        # 2. ACQUIRE — parquet → fallback API (PENGAMBILAN PARQUETE OFFLINE)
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


# ===========================================================================
# apply_labels — thin wrapper di atas labelers.run.run_labelers_pipeline
# ===========================================================================
def apply_labels(
    symbol: str,
    timeframe: str,
    start: str | pd.Timestamp,
    end: str | pd.Timestamp,
    labelers: list[str],
    *,
    params: dict[str, dict[str, Any]] | None = None,
    features: list[str] | None = None,
    source: str = "binance",
    derivative: str = "spot",
    cache: bool = True,
    base_dir: str | Path | None = None,
    save: bool = True,
    yearly_backtest: bool = True,
    backtest_label_col: str | None = None,
    flow_columns: set[str] | None = None,
    ohlc_columns: set[str] | None = None,
    offline_only: bool = False,
) -> dict[str, pd.DataFrame]:
    """End-to-end pipeline: load → (optional features) → apply labelers → persist.

    Args:
        symbol           : pair, mis. "BTCUSDT".
        timeframe        : timeframe data, mis. "1D", "1h", "15m".
        start, end       : range tanggal (string ISO atau pd.Timestamp).
        labelers         : daftar nama labeler dari registry,
                           mis. ["forward_return", "mp_shape"].
        params           : per-labeler kwargs override.
        features         : feature dependency yang dihitung sebelum labeler.
                           Mis. ["vwap", "ema", "bollinger"].
        source           : data source (default "binance").
        derivative       : "spot" atau "futures".
        cache            : kalau True, cache di RAM.
        base_dir         : root folder labeled/. Default _offline_data/labeled.
        save             : persist hasil ke parquet (TASK 1 spec).
        yearly_backtest  : simulasi backtest tahunan untuk labeler ber-label int.
        backtest_label_col: nama kolom label untuk backtest (auto kalau None).
        flow_columns     : kolom yang dipaksa disimpan di flow/.
        ohlc_columns     : kolom yang dipaksa disimpan di ohlc/.
        offline_only     : kalau True, hanya baca parquet (tanpa Binance API).

    Returns:
        Dict[labeler_name, DataFrame] — slice OHLCV + kolom output per labeler.

    Contoh:
        >>> from numora_quant._quant_core_calculation._1_data_n_research.api \\
        ...     import apply_labels
        >>> result = apply_labels(
        ...     "BTCUSDT", "1D", "2025-01-01", "2025-12-31",
        ...     labelers=["forward_return", "mp_shape"],
        ...     features=["vwap", "ema", "bollinger"],
        ...     derivative="futures",
        ...     offline_only=True,
        ... )
        >>> result["mp_shape"][["datetime", "close", "mp_shape"]].head()
    """
    # Lazy import (hindari circular bila labelers/run sendiri butuh api).
    from .labelers.run import run_labelers_pipeline

    # Resolve loader: kalau default loader tidak menemukan folder symbol
    # (sering terjadi karena path relatif './_offline_data' tidak match
    # CWD), fallback ke path absolut _offline_data di sebelah api.py.
    loader = _get_default_loader()
    symbol_folder = (
        loader.store.data_dir / symbol.upper() / derivative / timeframe
    )
    if not symbol_folder.exists():
        local_offline = Path(__file__).parent / "_offline_data"
        if (local_offline / symbol.upper() / derivative / timeframe).exists():
            loader = FeatureLoader(data_dir=local_offline)

    if offline_only:
        df = loader.store.read_range(
            symbol, timeframe, start, end, derivative=derivative
        )
        if not df.empty:
            from .normalize.schema import (
                add_deterministic_features,
                validate_ohlcv,
            )
            df = validate_ohlcv(df, strict=False)
            df = add_deterministic_features(df)
            if features:
                # Hitung feature manual lewat resampler (tanpa fetch).
                from .resampler import resample_with_features
                df = resample_with_features(
                    df,
                    TF=loader._tf_to_pandas_freq(timeframe)
                    if hasattr(loader, "_tf_to_pandas_freq")
                    else timeframe,
                    features=list(features),
                )
    else:
        df = loader.load_features(
            symbol,
            timeframe,
            start,
            end,
            features=list(features) if features else [],
            source=source,
            derivative=derivative,
            cache=cache,
            params=params,
        )

    if df.empty:
        return {name: df.copy() for name in labelers}

    return run_labelers_pipeline(
        df,
        symbol=symbol,
        timeframe=timeframe,
        labelers=list(labelers),
        params=params,
        base_dir=base_dir,
        save=save,
        yearly_backtest=yearly_backtest,
        backtest_label_col=backtest_label_col,
        flow_columns=flow_columns,
        ohlc_columns=ohlc_columns,
    )


__all__ = ["FeatureLoader", "load_features", "apply_labels"]
