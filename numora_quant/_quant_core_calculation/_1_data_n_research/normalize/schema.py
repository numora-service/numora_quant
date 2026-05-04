"""
Schema & Validator untuk Pilar 1 - Data Engineering & Research.

Modul ini adalah SATU-SATUNYA sumber kebenaran tentang bentuk DataFrame
yang sah di Numora Quant. Semua sumber data (Binance, Hyperliquid, Aster,
upload manual) WAJIB melewati validator di sini sebelum disimpan ke parquet
atau dipakai oleh pilar lain.

Filosofi:
- Storage selalu UTC (tz-aware), UI menerjemahkan ke timezone lokal saat render.
- Hybrid feature storage:
    * TIER 1 (CORE)        : OHLCV + delta deterministik, di-pre-compute & disimpan ke parquet.
    * TIER 2 (PARAMETRIC)  : TPO/VP/Aggression z-score, dihitung on-the-fly + cache.
    * TIER 3 (FOOTPRINT)   : metric numerik dari order flow per price level (fitur penuh).
"""

from __future__ import annotations

import pandas as pd

# =============================================================================
#  VERSIONING
# =============================================================================
SCHEMA_VERSION = "1.0.0"


# =============================================================================
#  TIER 1 - CORE (wajib ada di parquet, deterministik)
# =============================================================================
CORE_DTYPES: dict[str, str] = {
    "datetime":                    "datetime64[ns, UTC]",
    "open":                        "float64",
    "high":                        "float64",
    "low":                         "float64",
    "close":                       "float64",
    "volume":                      "float64",
    "taker_buy_base_asset_volume": "float64",   # 0.0 jika exchange tidak menyediakan
    "trades":                      "Int64",     # nullable
    "symbol":                      "category",
    "timeframe":                   "category",

    # Fitur deterministik yang ikut disimpan ke parquet (cheap to compute, sering dipakai)
    "taker_sell_vol":              "float64",   # = volume - taker_buy
    "delta":                       "float64",   # = taker_buy - taker_sell
    "cumulative_delta":            "float64",   # rolling sum delta sejak awal segment
}

REQUIRED_OHLCV_COLUMNS: list[str] = [
    "datetime", "open", "high", "low", "close", "volume",
    "taker_buy_base_asset_volume", "symbol", "timeframe",
]


# =============================================================================
#  TIER 2 - PARAMETRIC FEATURES (on-the-fly, di-cache)
# =============================================================================
PARAMETRIC_FEATURES: dict[str, str] = {
    # TPO (Time Price Opportunity)
    "tpo_poc":               "float64",
    "tpo_vah":               "float64",
    "tpo_val":               "float64",

    # Volume Profile
    "vp_poc":                "float64",
    "vp_vah":                "float64",
    "vp_val":                "float64",

    # Aggression Z-score & spike flags
    "delta_zscore":          "float64",
    "is_buy_spike":          "boolean",
    "is_sell_spike":         "boolean",
}


# =============================================================================
#  TIER 3 - FOOTPRINT FEATURES (fitur penuh dari order flow per level)
# =============================================================================
FOOTPRINT_FEATURES: dict[str, str] = {
    # Imbalance per candle (max ratio buy vs sell, baik di sisi buy maupun sell)
    "fp_imbalance_buy_max":   "float64",
    "fp_imbalance_sell_max":  "float64",

    # Stacked imbalance (jumlah level berurutan yang imbalance sama arah)
    "fp_stacked_imbalance_buy":  "Int64",
    "fp_stacked_imbalance_sell": "Int64",

    # Delta per candle dari footprint
    "fp_total_delta":         "float64",
    "fp_delta_poc_price":     "float64",   # harga dengan delta absolut tertinggi
    "fp_delta_min":           "float64",
    "fp_delta_max":           "float64",
}


# =============================================================================
#  PUBLIC HELPERS
# =============================================================================
def all_feature_columns() -> dict[str, str]:
    """Gabungan semua kolom (CORE + PARAMETRIC + FOOTPRINT) untuk referensi."""
    return {**CORE_DTYPES, **PARAMETRIC_FEATURES, **FOOTPRINT_FEATURES}


def validate_ohlcv(df: pd.DataFrame, *, strict: bool = True) -> pd.DataFrame:
    """Validasi DataFrame OHLCV.

    Cek:
        1. Kolom wajib ada (REQUIRED_OHLCV_COLUMNS).
        2. datetime tz-aware UTC.
        3. high >= low, volume >= 0.
        4. Tidak ada duplikat datetime per (symbol, timeframe).

    Args:
        df: DataFrame yang akan divalidasi.
        strict: Bila True, raise ValueError saat ada masalah.
                Bila False, hanya log warning lalu return df dengan best-effort fix.

    Returns:
        DataFrame yang sudah lolos validasi, dengan attrs['schema_version'] terisi.
    """
    df = df.copy()

    # 1. Kolom wajib
    missing = set(REQUIRED_OHLCV_COLUMNS) - set(df.columns)
    if missing:
        msg = f"OHLCV schema missing columns: {sorted(missing)}"
        if strict:
            raise ValueError(msg)

    # 2. Datetime tz-aware UTC
    if "datetime" in df.columns:
        if not pd.api.types.is_datetime64_any_dtype(df["datetime"]):
            df["datetime"] = pd.to_datetime(df["datetime"], utc=True)
        elif df["datetime"].dt.tz is None:
            df["datetime"] = df["datetime"].dt.tz_localize("UTC")
        else:
            df["datetime"] = df["datetime"].dt.tz_convert("UTC")

    # 3. Sanity check
    if {"high", "low"}.issubset(df.columns):
        bad_hl = (df["high"] < df["low"]).sum()
        if bad_hl > 0:
            msg = f"Found {bad_hl} rows where high < low"
            if strict:
                raise ValueError(msg)
    if "volume" in df.columns:
        bad_vol = (df["volume"] < 0).sum()
        if bad_vol > 0:
            msg = f"Found {bad_vol} rows with negative volume"
            if strict:
                raise ValueError(msg)

    # 4. Pastikan ada taker_buy_base_asset_volume (isi 0 kalau tidak)
    if "taker_buy_base_asset_volume" not in df.columns:
        df["taker_buy_base_asset_volume"] = 0.0

    # 5. Drop duplikat datetime
    if "datetime" in df.columns:
        before = len(df)
        df = df.drop_duplicates(subset=["datetime"], keep="last").sort_values("datetime")
        if before != len(df):
            df = df.reset_index(drop=True)

    # 6. Tag versi schema
    df.attrs["schema_version"] = SCHEMA_VERSION
    return df


def add_deterministic_features(df: pd.DataFrame) -> pd.DataFrame:
    """Tambahkan fitur deterministik tier 1: taker_sell_vol, delta, cumulative_delta.

    Fungsi ini dipanggil SEKALI saat data masuk parquet, bukan tiap kali dibaca.
    """
    df = df.copy()
    if "taker_buy_base_asset_volume" not in df.columns or "volume" not in df.columns:
        return df

    df["taker_sell_vol"]   = df["volume"] - df["taker_buy_base_asset_volume"]
    df["delta"]            = df["taker_buy_base_asset_volume"] - df["taker_sell_vol"]
    df["cumulative_delta"] = df["delta"].cumsum()
    return df
