"""Pembanding sederhana untuk prediksi range session berikutnya.

Kegunaan: model ML baru boleh dipakai bila mengalahkan tebakan sederhana. Semua fungsi mengembalikan deret
berindeks sama dengan `days`: nilai di baris i adalah tebakan log range session i+1 yang dibuat saat session
i tutup, hanya dari data sampai session i.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .. import volatility as vol


def naive_forecast(days: pd.DataFrame) -> pd.Series:
    """Naif: range besok sama dengan range hari ini."""
    return days["lr"].astype(float).copy()


def weekday_mean_forecast(days: pd.DataFrame, weeks: int = 52) -> pd.Series:
    """Rata-rata `weeks` kejadian terakhir pada nama hari yang sama dengan session besok (tanpa ML)."""
    return vol.usual_range(days, weeks)


def ewma_forecast(days: pd.DataFrame, lam: float = 0.94) -> pd.Series:
    """Rata-rata bergerak eksponensial log range. Hari terbaru berbobot `1 - lam`. Tidak tahu nama hari.

    Tanggal yang bolong dilewati (nilai terakhir dibawa terus).
    """
    if not 0.0 < lam < 1.0:
        raise ValueError("lam harus di antara 0 dan 1")
    values = days["lr"].to_numpy(dtype=float)
    out = np.full(values.size, np.nan)
    level = np.nan
    for i, value in enumerate(values):
        if np.isfinite(value):
            level = value if np.isnan(level) else lam * level + (1.0 - lam) * value
        out[i] = level
    return pd.Series(out, index=days.index)


def walk_forward_ols(
    days: pd.DataFrame,
    X: pd.DataFrame,
    target: np.ndarray,
    *,
    year_from: int,
    train_days: int,
    min_train: int = vol.MIN_TRAIN,
) -> pd.Series:
    """Regresi linear yang dilatih ulang tiap awal bulan, hanya dari baris yang hasilnya sudah diketahui.

    Aturannya sama persis dengan HAR-X di `volatility.predict`: baris terakhir sebelum awal bulan tidak ikut
    dilatih (hasilnya baru diketahui setelah session pertama bulan itu tutup), dan data latih dibatasi
    `train_days` hari terakhir (minimal `min_train` baris).

    Args:
        days: Tabel session (untuk tanggal).
        X: Fitur, berindeks sama dengan `days`. Baris i hanya boleh berisi data sampai session i.
        target: Nilai yang ditebak; `target[i]` adalah hasil session i+1.
        year_from: Tahun pertama yang ditebak.
        train_days: Panjang jendela latih dalam hari.
    """
    values = X.to_numpy(dtype=float)
    target = np.asarray(target, dtype=float)
    usable = np.isfinite(values).all(axis=1)
    known = usable & np.isfinite(target)
    out = np.full(len(days), np.nan)
    for first, end in vol.month_starts(days, year_from):
        past = np.flatnonzero(known[: max(first - 1, 0)])
        rows = np.arange(first, end)[usable[first:end]]
        if len(past) < min_train or not len(rows):
            continue
        recent = past[past >= first - train_days]
        if len(recent) < min_train:
            recent = past[-min_train:]
        out[rows] = vol._ols(values[recent], target[recent], values[rows])
    return pd.Series(out, index=days.index)


def har_forecast(days: pd.DataFrame, *, year_from: int, train_days: int) -> pd.Series:
    """HAR biasa: regresi log range besok pada rata-rata log range 1, 7, dan 30 session terakhir.

    Ini pembanding baku di literatur volatilitas. Tidak memakai nama hari maupun fitur tambahan.
    """
    X = vol.features(days)[["r1", "r7", "r30"]]
    return walk_forward_ols(days, X, next_log_range(days), year_from=year_from, train_days=train_days)


def next_log_range(days: pd.DataFrame) -> np.ndarray:
    """Target: log range session berikutnya (`target[i]` milik session i+1)."""
    return days["lr"].shift(-1).to_numpy(dtype=float)


def harx_columns(X: pd.DataFrame) -> list[str]:
    """Kolom HAR-X yang dipakai aplikasi: volatilitas 1, 7, 30 session dan nama hari session berikutnya."""
    return ["v1", "v7", "v30"] + [c for c in X.columns if c.startswith("d_")]
