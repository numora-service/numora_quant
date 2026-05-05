"""
MP Shape labeler — klasifikasi pola Volume Profile per candle (D/P/b/B/I).

Output kolom:
    ``mp_shape`` : object — salah satu dari "D", "P", "b", "B", "I"

Sumber data:
    - Kalau df sudah punya kolom VP (``vp_poc``, ``vp_vah``, ``vp_val``,
      dan ``vp_profile`` opsional): pakai langsung.
    - Kalau hanya ada kolom OHLCV (``open, high, low, close, volume``):
      hitung Volume Profile per row dgn pendekatan candle-internal:
          fallback rel_pos = (close - low) / (high - low),
          tanpa profile array yang sebenarnya, kita pakai distribusi
          aproksimasi dari [open, high, low, close] supaya
          classifier tetap deterministik.

Catatan: untuk hasil paling akurat (terutama "B" = bimodal), feed
df yang sudah punya ``vp_profile`` (np.ndarray) per baris, mis. dari
``generate_developing_vp`` di ``features/tpovp.py``.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..registry import register_labeler
from ...features.mp_shape_classifier import classify_mp_shape


def _approx_profile_from_ohlcv(o: float, h: float, l: float, c: float, v: float) -> np.ndarray:
    """Aproksimasi profile 5 bin dari OHLC + volume.

    Skema sederhana: bagi range [l, h] jadi 5 bin, alokasikan volume
    proporsional ke jarak tiap bin terhadap (open, close).
    Hasil tidak presisi tapi cukup untuk klasifikasi alfabet
    skala kasar saat profile aktual tidak tersedia.
    """
    if not np.isfinite([o, h, l, c, v]).all() or h <= l or v <= 0:
        return np.zeros(5, dtype=float)

    bins = np.linspace(l, h, 6)  # 5 bin
    centers = 0.5 * (bins[:-1] + bins[1:])

    # Berat: gabungan 1/(jarak ke open) + 1/(jarak ke close)
    eps = max((h - l) * 1e-3, 1e-9)
    w_open = 1.0 / (np.abs(centers - o) + eps)
    w_close = 1.0 / (np.abs(centers - c) + eps)
    w = w_open + w_close
    w = w / w.sum()
    return w * v


def _rel_pos(close: float, val: float, vah: float) -> float:
    if not np.isfinite([close, val, vah]).all() or vah <= val:
        return 0.5
    return float((close - val) / (vah - val))


@register_labeler(
    name="mp_shape",
    labels=["mp_shape"],
    requires=["close"],
    description="Klasifikasi pola Market Profile per candle (D/P/b/B/I)",
    tier="A",
    scope="any",
    default_params={
        "narrow_va_threshold": 0.3,
        "bimodal_min_gap": 3,
        "bimodal_min_ratio": 0.5,
        "skew_threshold": 0.6,
    },
    aliases=("mps", "market_profile_shape"),
    override=True,
)
def mp_shape(
    df: pd.DataFrame,
    *,
    narrow_va_threshold: float = 0.3,
    bimodal_min_gap: int = 3,
    bimodal_min_ratio: float = 0.5,
    skew_threshold: float = 0.6,
) -> pd.DataFrame:
    out = df.copy()

    has_vp_cols = {"vp_poc", "vp_vah", "vp_val"}.issubset(out.columns)
    has_tpo_cols = {"tpo_poc", "tpo_vah", "tpo_val"}.issubset(out.columns)
    has_profile = "vp_profile" in out.columns
    has_ohlcv = {"open", "high", "low", "close", "volume"}.issubset(out.columns)

    if has_vp_cols:
        poc_col, vah_col, val_col = "vp_poc", "vp_vah", "vp_val"
    elif has_tpo_cols:
        poc_col, vah_col, val_col = "tpo_poc", "tpo_vah", "tpo_val"
    else:
        poc_col = vah_col = val_col = None

    shapes: list[str] = []
    for i in range(len(out)):
        # 1. Profile array
        if has_profile:
            try:
                prof = np.asarray(out["vp_profile"].iloc[i], dtype=float).ravel()
            except Exception:
                prof = np.zeros(5)
        elif has_ohlcv:
            row = out.iloc[i]
            prof = _approx_profile_from_ohlcv(
                float(row["open"]),
                float(row["high"]),
                float(row["low"]),
                float(row["close"]),
                float(row.get("volume", 1.0) or 1.0),
            )
        else:
            shapes.append("D")
            continue

        # 2. POC rel pos
        if poc_col and val_col and vah_col:
            poc = float(out[poc_col].iloc[i])
            vah = float(out[vah_col].iloc[i])
            val = float(out[val_col].iloc[i])
            range_va = vah - val
            rel = (poc - val) / range_va if range_va > 0 else 0.5
        elif has_ohlcv:
            row = out.iloc[i]
            rel = _rel_pos(
                float(row["close"]), float(row["low"]), float(row["high"])
            )
        else:
            rel = 0.5

        shapes.append(
            classify_mp_shape(
                prof,
                rel,
                narrow_va_threshold=narrow_va_threshold,
                bimodal_min_gap=bimodal_min_gap,
                bimodal_min_ratio=bimodal_min_ratio,
                skew_threshold=skew_threshold,
            )
        )

    out["mp_shape"] = pd.array(shapes, dtype="object")
    return out
