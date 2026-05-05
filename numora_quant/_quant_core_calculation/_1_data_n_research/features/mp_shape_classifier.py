"""
mp_shape_classifier.py
======================

Klasifikasi pola Market Profile (TPO/Volume Profile) jadi alfabet:

    "D" — Normal distribution     : VA wide, POC tengah, distribusi simetris
    "P" — Price extension bullish : POC tinggi (atas), volume condong ke atas
    "b" — Price extension bearish : POC rendah (bawah), volume condong ke bawah
    "B" — Double distribution     : 2 puncak volume terpisah (bimodal)
    "I" — Iso/narrow range        : VA sempit, distribusi seragam (low entropy spread)

Algoritma murni numpy/scipy-free, deterministik (sama input → sama output).

Public API:

    classify_mp_shape(
        vp_volume_array: np.ndarray,
        poc_rel_pos: float,
        *,
        narrow_va_threshold: float = 0.3,
        bimodal_min_gap: int = 3,
        bimodal_min_ratio: float = 0.5,
        skew_threshold: float = 0.55,
    ) -> str

    classify_from_vp_dict(vp: dict) -> str
        # vp = output generate_volume_profile (kunci: profile, poc, vah, val, row_size)
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _normalize(arr: np.ndarray) -> np.ndarray:
    """Normalisasi volume → distribusi probabilitas."""
    s = arr.sum()
    if s <= 0 or not np.isfinite(s):
        return np.zeros_like(arr, dtype=float)
    return arr.astype(float) / float(s)


def _value_area_width_ratio(profile: np.ndarray, va_percent: float = 0.7) -> float:
    """Ratio lebar Value Area terhadap full range price bin (0..1).

    Semakin kecil ratio → distribusi semakin sempit (kandidat "I").
    """
    n = len(profile)
    if n == 0:
        return 0.0
    p = _normalize(profile)
    if p.sum() == 0:
        return 0.0

    # Sort indeks dari volume terbesar, akumulasi sampai >= va_percent.
    order = np.argsort(p)[::-1]
    cum = 0.0
    chosen = []
    for idx in order:
        chosen.append(idx)
        cum += p[idx]
        if cum >= va_percent:
            break
    if not chosen:
        return 0.0
    width = max(chosen) - min(chosen) + 1
    return float(width) / float(n)


def _detect_bimodal(
    profile: np.ndarray,
    *,
    min_gap: int = 3,
    min_ratio: float = 0.5,
) -> bool:
    """Deteksi 2 puncak terpisah (double distribution).

    Strategi:
        1. Cari peak utama (argmax).
        2. Mask area sekitar peak utama (±2 bin) → cari peak ke-2.
        3. Bimodal kalau:
           - peak2 jauh dari peak1 (jarak ≥ min_gap), DAN
           - tinggi peak2 ≥ min_ratio * peak1 (peak ke-2 punya massa signifikan).
    """
    if len(profile) < min_gap + 2:
        return False
    p = profile.astype(float)
    if p.sum() <= 0:
        return False

    peak1 = int(np.argmax(p))
    peak1_val = p[peak1]
    if peak1_val <= 0:
        return False

    masked = p.copy()
    lo, hi = max(0, peak1 - 2), min(len(p), peak1 + 3)
    masked[lo:hi] = 0.0

    peak2 = int(np.argmax(masked))
    peak2_val = masked[peak2]
    if peak2_val <= 0:
        return False

    gap = abs(peak2 - peak1)
    ratio = peak2_val / peak1_val
    return gap >= min_gap and ratio >= min_ratio


def _skewness_index(profile: np.ndarray) -> float:
    """Skewness sederhana berbasis cumulative mass.

    Return value 0..1:
        ~0.5 → simetris
        >0.5 → berat ke atas (skew positif → "P" candidate)
        <0.5 → berat ke bawah (skew negatif → "b" candidate)

    Dihitung sebagai ratio center-of-mass terhadap setengah panjang.
    """
    n = len(profile)
    if n == 0:
        return 0.5
    p = _normalize(profile)
    if p.sum() == 0:
        return 0.5
    idx = np.arange(n)
    com = float((idx * p).sum())  # center-of-mass (0..n-1)
    return com / max(1, n - 1)


# ---------------------------------------------------------------------------
# Public classifier
# ---------------------------------------------------------------------------

def classify_mp_shape(
    vp_volume_array: np.ndarray | pd.Series | list,
    poc_rel_pos: float,
    *,
    narrow_va_threshold: float = 0.3,
    bimodal_min_gap: int = 3,
    bimodal_min_ratio: float = 0.5,
    skew_threshold: float = 0.6,
) -> str:
    """Klasifikasi pola Market Profile.

    Args:
        vp_volume_array : np.ndarray volume per price bin (urut dari low → high price).
        poc_rel_pos     : float 0..1 — posisi POC relatif (0 = VAL, 1 = VAH).
                          Boleh > 1 atau < 0 (POC di luar VA).
        narrow_va_threshold: ambang ratio VA-width untuk klasifikasi "I".
        bimodal_min_gap   : jarak minimum antar peak untuk klasifikasi "B".
        bimodal_min_ratio : tinggi peak2/peak1 minimum untuk klasifikasi "B".
        skew_threshold    : ambang skewness center-of-mass (0..1) untuk "P"/"b".

    Returns:
        Salah satu dari: "D", "P", "b", "B", "I"

    Aturan keputusan (urutan prioritas):
        1. Distribusi degenerate (semua nol) → "D" (default).
        2. POC di luar VA atas (poc_rel_pos > 1) → "P".
           POC di luar VA bawah (poc_rel_pos < 0) → "b".
        3. VA sempit (ratio width / total bins < threshold) → "I"
           (single-print / range tipis lebih dominan dari skew).
        4. Bimodal (2 peak signifikan terpisah) → "B".
        5. Skew berat ke atas → "P". Skew berat ke bawah → "b".
        6. Default → "D" (normal).
    """
    arr = np.asarray(vp_volume_array, dtype=float).ravel()
    if arr.size == 0 or arr.sum() <= 0:
        return "D"

    # 1. POC di luar Value Area — indikator price extension paling kuat.
    if poc_rel_pos > 1.0:
        return "P"
    if poc_rel_pos < 0.0:
        return "b"

    # 2. Narrow VA dulu (sebelum skew) — single-print bar / iso range.
    va_ratio = _value_area_width_ratio(arr, va_percent=0.7)
    if va_ratio < narrow_va_threshold:
        return "I"

    # 3. Bimodal?
    if _detect_bimodal(
        arr, min_gap=bimodal_min_gap, min_ratio=bimodal_min_ratio
    ):
        return "B"

    # 4. Skewness check.
    skew = _skewness_index(arr)
    if skew >= skew_threshold:
        return "P"
    if skew <= (1.0 - skew_threshold):
        return "b"

    # 5. Default normal.
    return "D"


def classify_from_vp_dict(vp: dict[str, Any]) -> str:
    """Adapter dari output ``generate_volume_profile`` di tpovp.py.

    Expects ``vp`` punya kunci:
        - ``profile`` : pd.Series indexed by price-bin → volume
        - ``poc``     : float (harga POC)
        - ``vah``     : float (Value Area High)
        - ``val``     : float (Value Area Low)
    """
    profile = vp.get("profile")
    poc = vp.get("poc")
    vah = vp.get("vah")
    val = vp.get("val")

    if profile is None or poc is None or vah is None or val is None:
        return "D"

    if isinstance(profile, pd.Series):
        arr = profile.values
    else:
        arr = np.asarray(profile)

    # poc_rel_pos: 0 di VAL, 1 di VAH; >1 di atas VAH; <0 di bawah VAL.
    range_va = float(vah) - float(val)
    if range_va > 0:
        rel = (float(poc) - float(val)) / range_va
    else:
        rel = 0.5  # degenerate

    return classify_mp_shape(arr, rel)


__all__ = [
    "classify_mp_shape",
    "classify_from_vp_dict",
]
