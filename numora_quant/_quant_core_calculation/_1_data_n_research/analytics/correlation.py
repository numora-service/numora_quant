"""
Korelasi antar fitur — Pearson, Spearman, rolling, dan Mutual Information.

Berguna untuk:
    - Identifikasi fitur redundan (corr > 0.95 \u2192 buang salah satu)
    - Feature selection sebelum dipakai strategy
    - Validasi: apakah dua fitur menangkap informasi berbeda?
"""
from __future__ import annotations

from typing import Sequence

import numpy as np
import pandas as pd


def correlation_matrix(
    df: pd.DataFrame,
    columns: Sequence[str] | None = None,
    *,
    method: str = "pearson",
    min_periods: int = 10,
) -> pd.DataFrame:
    """Korelasi antar kolom numerik.

    Args:
        df         : Feature_Frame.
        columns    : Subset kolom (None = semua kolom numerik).
        method     : ``"pearson"`` / ``"spearman"`` / ``"kendall"``.
        min_periods: Minimum sample non-NaN per pair.
    """
    if columns is None:
        sub = df.select_dtypes(include="number")
    else:
        sub = df[list(columns)].select_dtypes(include="number")
    return sub.corr(method=method, min_periods=min_periods)


def rolling_correlation(
    series_a: pd.Series,
    series_b: pd.Series,
    *,
    window: int = 30,
    method: str = "pearson",
) -> pd.Series:
    """Rolling correlation 2 series. ``method`` ``"pearson"`` / ``"spearman"``."""
    if method == "pearson":
        return series_a.rolling(window).corr(series_b)
    # Spearman: rank dulu, lalu pearson
    a_rank = series_a.rolling(window).apply(
        lambda x: pd.Series(x).rank().iloc[-1], raw=False
    )
    b_rank = series_b.rolling(window).apply(
        lambda x: pd.Series(x).rank().iloc[-1], raw=False
    )
    return a_rank.rolling(window).corr(b_rank)


def mutual_information(
    series_a: pd.Series,
    series_b: pd.Series,
    *,
    bins: int = 16,
) -> float:
    """Mutual Information (bit) antar 2 series via histogram 2D.

    Cocok untuk hubungan non-linear di mana corr Pearson kurang tepat.
    Implementasi sederhana, tanpa dependency tambahan.
    """
    a = series_a.dropna()
    b = series_b.dropna()
    aligned = pd.concat([a, b], axis=1, join="inner").dropna()
    if len(aligned) < bins:
        return float("nan")
    x, y = aligned.iloc[:, 0].to_numpy(), aligned.iloc[:, 1].to_numpy()

    pxy, _, _ = np.histogram2d(x, y, bins=bins)
    pxy = pxy / pxy.sum()
    px = pxy.sum(axis=1, keepdims=True)
    py = pxy.sum(axis=0, keepdims=True)

    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = pxy / (px @ py)
        log_term = np.log2(np.where(ratio > 0, ratio, 1))
    mi = (pxy * log_term).sum()
    return float(mi)


__all__ = ["correlation_matrix", "rolling_correlation", "mutual_information"]
