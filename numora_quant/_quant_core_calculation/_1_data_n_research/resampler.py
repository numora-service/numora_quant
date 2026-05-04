"""
Resampler — konversi candle 1m (Binance Vision) ke timeframe lain.

Konvensi waktu Numora:
    - 1 daily candle = 08:00 WITA (00:00 UTC) sampai 08:00 keesokan
    - Offset default ``"8h"`` adalah business-day boundary chart Numora
    - Storage tetap UTC, UI tetap Asia/Makassar

Modul ini berisi 2 layer:

1. ``numora_resampler(df, TF, offset, aggression)``
   Pure OHLCV resampler (di-MOVE dari _quant_core_visual/research_chart_figures.py
   tanpa ubah logic — backward-compat 100%). Ini yang dipakai semua kode legacy.

2. ``resample_with_features(df_1m, TF, features=[...], offset="8h")``
   Layer feature-aware di atas (1). Setelah OHLCV di-resample, feature seperti
   VWAP/TPO/VP/Footprint/Bollinger/EMA dihitung ULANG di TF target via
   ``apply_features`` — karena hasil mean/sum sederhana akan salah secara
   matematis untuk feature-feature tersebut.
"""
from __future__ import annotations

from typing import Iterable, Sequence

import pandas as pd


# ---------------------------------------------------------------------------
# Layer 1 — pure OHLCV resampler (move don't rewrite)
# ---------------------------------------------------------------------------

# Schema kolom Binance Vision:
# ['open','high','low','close','volume','close_time','quote_asset_volume',
#  'number_of_trades','taker_buy_base_asset_volume',
#  'taker_buy_quote_asset_volume','ignore','datetime']

_OHLC_AGG_BASE: dict[str, str] = {
    "open": "first",
    "high": "max",
    "low": "min",
    "close": "last",
    "volume": "sum",
}

_AGGRESSION_AGG: dict[str, str] = {
    "number_of_trades": "sum",
    "taker_buy_base_asset_volume": "sum",
    # taker_sell_vol di-derive setelah resample (volume - taker_buy_base_asset_volume)
}


def numora_resampler(
    df: pd.DataFrame,
    TF: str = "30min",
    offset: str = "8h",
    aggression: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Resample candle 1m → ``TF`` dengan offset waktu Numora (default 8h).

    Args:
        df         : DataFrame dengan kolom Binance Vision dan ``datetime`` UTC.
        TF         : Target timeframe pandas (mis. ``"30min"``, ``"1h"``,
                     ``"4h"``, ``"24h"``, ``"1D"``, ``"1W"``).
        offset     : Offset boundary candle. Default ``"8h"`` = jam 08:00 WITA.
        aggression : Bila True, ikut sertakan ``number_of_trades`` &
                     ``taker_buy_base_asset_volume``.

    Returns:
        ``(df_resampled, df_ori)`` — df_ori dikembalikan utk kompatibilitas
        legacy chart yang butuh seri 1m asli.
    """
    ohlc_dict: dict[str, str] = dict(_OHLC_AGG_BASE)
    if aggression:
        ohlc_dict.update(_AGGRESSION_AGG)

    df_ori = df.copy()
    df_ori["datetime"] = pd.to_datetime(df_ori["datetime"])

    df_resampled = (
        df_ori.resample(TF, on="datetime", offset=offset)
        .agg(ohlc_dict)
        .dropna()
        .reset_index()
    )
    return df_resampled, df_ori


# ---------------------------------------------------------------------------
# Layer 2 — feature-aware resample
# ---------------------------------------------------------------------------


def resample_with_features(
    df_1m: pd.DataFrame,
    TF: str = "1D",
    *,
    features: Sequence[str] = (),
    offset: str = "8h",
    feature_params: dict | None = None,
) -> pd.DataFrame:
    """Resample OHLCV ke ``TF`` lalu hitung ulang fitur di TF target.

    Untuk fitur seperti VWAP, TPO, VP, Footprint, EMA, Bollinger — agregasi
    sederhana (mean/sum) **TIDAK** menghasilkan nilai yang benar secara
    matematis. Solusi: resample OHLCV-nya saja, lalu panggil ``apply_features``
    di DataFrame hasil resample.

    Catatan:
        Fitur Tier 3 segmented (TPO/VP/Footprint) butuh seri intrabar untuk
        membentuk segment. Saat dipanggil di TF target ≥ 1D, segmen dibentuk
        per row (1 row = 1 segmen daily) dan TPO/VP dihitung dari distribusi
        OHLC daily — yang useful sebagai context, bukan pengganti VP intraday.

    Args:
        df_1m         : DataFrame 1m (schema Binance Vision).
        TF            : Target timeframe.
        features      : List nama fitur yang mau di-recompute di TF target.
        offset        : Boundary candle (default ``"8h"`` = WITA).
        feature_params: Param spesifik fitur, mis. ``{"vwap": {"anchor": "none"}}``.

    Returns:
        DataFrame TF target dengan kolom OHLCV + kolom fitur yang diminta.
    """
    aggression_needed = any(
        f in {"aggression", "footprint"} for f in features
    ) or "taker_buy_base_asset_volume" in df_1m.columns

    df_resampled, _ = numora_resampler(
        df_1m, TF=TF, offset=offset, aggression=aggression_needed
    )

    if not features:
        return df_resampled

    # Lazy import — hindari circular dengan features package
    from .features.registry import apply_features

    out = apply_features(
        df_resampled,
        list(features),
        params_overrides=feature_params or {},
    )
    return out


__all__ = ["numora_resampler", "resample_with_features"]
