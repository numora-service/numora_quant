"""
Clustering — regime detection di atas Feature_Frame.

Output utama: Series label cluster yang aligned dengan ``df.index``,
siap di-merge balik atau dipakai sebagai filter di Pilar 2.
"""
from __future__ import annotations

from typing import Sequence

import numpy as np
import pandas as pd


def _prepare(df: pd.DataFrame, columns: Sequence[str]) -> tuple[np.ndarray, pd.Index, np.ndarray]:
    """Pilih kolom, drop NaN, z-score, return (X_scaled, valid_index, mean/std)."""
    sub = df[list(columns)].dropna()
    mean = sub.mean()
    std = sub.std().replace(0, 1)
    X = ((sub - mean) / std).to_numpy()
    return X, sub.index, np.column_stack([mean.to_numpy(), std.to_numpy()])


def kmeans_regime(
    df: pd.DataFrame,
    columns: Sequence[str],
    *,
    n_clusters: int = 3,
    random_state: int = 42,
) -> pd.Series:
    """KMeans regime label.

    Args:
        df         : Feature_Frame.
        columns    : Subset fitur yang dipakai untuk clustering.
        n_clusters : Jumlah regime (default 3 = bullish/sideways/bearish).
        random_state: seed.

    Returns:
        ``Series`` label cluster ``int`` aligned dengan ``df.index``,
        nilai ``NaN`` di baris yang punya NaN pada kolom input.
    """
    try:
        from sklearn.cluster import KMeans
    except ImportError as e:
        raise ImportError(
            "kmeans_regime butuh scikit-learn. Install: pip install scikit-learn"
        ) from e

    X, idx, _ = _prepare(df, columns)
    if len(X) < n_clusters:
        return pd.Series(index=df.index, dtype="float64")
    km = KMeans(n_clusters=n_clusters, random_state=random_state, n_init=10)
    labels = km.fit_predict(X)
    out = pd.Series(np.nan, index=df.index, dtype="float64")
    out.loc[idx] = labels
    return out.astype("Int64")


def dbscan_regime(
    df: pd.DataFrame,
    columns: Sequence[str],
    *,
    eps: float = 0.5,
    min_samples: int = 5,
) -> pd.Series:
    """DBSCAN \u2014 density-based, label ``-1`` = outlier."""
    try:
        from sklearn.cluster import DBSCAN
    except ImportError as e:
        raise ImportError("Install scikit-learn untuk dbscan_regime") from e

    X, idx, _ = _prepare(df, columns)
    if len(X) == 0:
        return pd.Series(index=df.index, dtype="Int64")
    labels = DBSCAN(eps=eps, min_samples=min_samples).fit_predict(X)
    out = pd.Series(np.nan, index=df.index, dtype="float64")
    out.loc[idx] = labels
    return out.astype("Int64")


def gmm_regime(
    df: pd.DataFrame,
    columns: Sequence[str],
    *,
    n_components: int = 3,
    random_state: int = 42,
) -> pd.Series:
    """Gaussian Mixture Model \u2014 soft clustering, return hard label."""
    try:
        from sklearn.mixture import GaussianMixture
    except ImportError as e:
        raise ImportError("Install scikit-learn untuk gmm_regime") from e

    X, idx, _ = _prepare(df, columns)
    if len(X) < n_components:
        return pd.Series(index=df.index, dtype="Int64")
    gmm = GaussianMixture(n_components=n_components, random_state=random_state)
    labels = gmm.fit(X).predict(X)
    out = pd.Series(np.nan, index=df.index, dtype="float64")
    out.loc[idx] = labels
    return out.astype("Int64")


__all__ = ["kmeans_regime", "dbscan_regime", "gmm_regime"]
