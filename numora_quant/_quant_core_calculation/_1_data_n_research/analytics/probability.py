"""
Probabilitas kejadian — conditional probability, hit-rate, dan KDE.

Use case riil:
    - "Kalau price tap VAH + delta_zscore > 2, prob harga reverse 0.5%
       dalam 10 bar = 68%"
    - Hit-rate per regime, per kondisi label, dll.
"""
from __future__ import annotations

from typing import Callable, Sequence

import numpy as np
import pandas as pd


def conditional_probability(
    df: pd.DataFrame,
    condition: Callable[[pd.DataFrame], pd.Series] | pd.Series,
    event: Callable[[pd.DataFrame], pd.Series] | pd.Series,
    *,
    return_count: bool = True,
) -> dict:
    """Hitung P(event | condition).

    Args:
        df         : Feature_Frame.
        condition  : callable ``df \u2192 bool Series``, atau bool Series langsung.
        event      : callable ``df \u2192 bool Series``, atau bool Series langsung.
        return_count: Bila True, sertakan ``n_condition`` & ``n_joint``.

    Returns:
        ``{"p_event_given_cond", "p_cond", "p_event", "n_condition", "n_joint"}``
    """
    cond = condition(df) if callable(condition) else condition
    evt = event(df) if callable(event) else event
    cond = cond.fillna(False).astype(bool)
    evt = evt.fillna(False).astype(bool)

    n = len(df)
    n_cond = int(cond.sum())
    n_evt = int(evt.sum())
    n_joint = int((cond & evt).sum())

    p_cond = n_cond / n if n else float("nan")
    p_event = n_evt / n if n else float("nan")
    p_event_given_cond = n_joint / n_cond if n_cond else float("nan")

    out = {
        "p_event_given_cond": p_event_given_cond,
        "p_cond": p_cond,
        "p_event": p_event,
    }
    if return_count:
        out["n_condition"] = n_cond
        out["n_joint"] = n_joint
        out["n_total"] = n
    return out


def hit_rate(
    df: pd.DataFrame,
    group_col: str,
    target_col: str,
    *,
    threshold: float = 0.0,
    direction: str = "greater",
) -> pd.DataFrame:
    """Hit-rate ``target_col {>,<} threshold`` per grup ``group_col``.

    Cocok untuk: per regime label, hit-rate forward return positif.
    """
    if direction == "greater":
        hit = df[target_col] > threshold
    elif direction == "less":
        hit = df[target_col] < threshold
    else:
        raise ValueError("direction must be 'greater' or 'less'")
    grouped = pd.DataFrame({group_col: df[group_col], "hit": hit.astype(int)})
    summary = (
        grouped.groupby(group_col)["hit"]
        .agg(["mean", "sum", "count"])
        .rename(columns={"mean": "hit_rate", "sum": "n_hit", "count": "n_total"})
        .reset_index()
    )
    return summary


def kde_pdf(
    series: pd.Series,
    *,
    points: int = 100,
    bandwidth: str | float = "scott",
) -> pd.DataFrame:
    """Kernel Density Estimation \u2014 pdf empiris untuk visualisasi distribusi.

    Returns DataFrame ``{x, pdf}``. Pakai scipy bila tersedia, fallback
    histogram density bila tidak.
    """
    s = series.dropna().to_numpy()
    if len(s) < 2:
        return pd.DataFrame({"x": [], "pdf": []})
    try:
        from scipy.stats import gaussian_kde

        kde = gaussian_kde(s, bw_method=bandwidth)
        xs = np.linspace(s.min(), s.max(), points)
        pdf = kde(xs)
    except ImportError:
        hist, edges = np.histogram(s, bins=points, density=True)
        xs = (edges[:-1] + edges[1:]) / 2
        pdf = hist
    return pd.DataFrame({"x": xs, "pdf": pdf})


__all__ = ["conditional_probability", "hit_rate", "kde_pdf"]
