"""Hitungan dasar yang dipakai bersama oleh `kit.ta` dan mode batch (`features/incremental/batch.py`).

Fungsi di sini DIPINDAH dari `batch.py` tanpa mengubah rumusnya, supaya helper `ta` dan indikator batch memakai
satu rumus yang sama. `batch.py` mengimpornya lagi, jadi `batch.rolling_mean_std` dan kawan-kawan tetap ada.
Modul ini tidak mengimpor bagian lain dari aplikasi.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view


def wilder(values: pd.Series, period: int, first: int = 0) -> pd.Series:
    """Perataan Wilder: nilai awal = rata-rata `period` nilai pertama, lalu `(lama * (n-1) + baru) / n`.

    `first` adalah posisi nilai pertama yang sah (mis. 1 bila baris 0 kosong karena selisih).
    """
    out = pd.Series(np.nan, index=values.index, dtype="float64")
    seed_at = first + period - 1
    if len(values) <= seed_at:
        return out
    chain = values.iloc[seed_at:].astype("float64").copy()
    chain.iloc[0] = float(values.iloc[first : seed_at + 1].mean())
    out.iloc[seed_at:] = chain.ewm(alpha=1.0 / period, adjust=False).mean().to_numpy()
    return out


def rolling_mean_std(
    values: pd.Series, window: int, min_periods: int, *, chunk: int = 65_536
) -> tuple[pd.Series, pd.Series]:
    """Rata-rata dan simpangan baku sampel (ddof=1) bergulir, dihitung ulang dari isi tiap jendela.

    Dipakai sebagai ganti `rolling().mean()` dan `rolling().std()` pandas. pandas menghitung berantai (tambah
    nilai baru, kurangi nilai lama), sehingga galat pembulatannya menumpuk seiring panjang data: pada 3,3 juta
    candle BTCUSDT 1 menit, simpangan baku 20 close yang sama persis keluar 0,0057 padahal seharusnya 0. Di sini
    tiap jendela dihitung sendiri, jadi hasil pada suatu baris tidak bergantung pada panjang data sebelumnya.

    NaN dilewati. Baris dengan nilai sah kurang dari `min_periods` kosong. Jendela yang nilainya sama semua
    memberi simpangan baku tepat 0. `chunk` hanya mengatur pemakaian memori.
    """
    data = values.to_numpy(dtype="float64")
    size = len(data)
    padded = np.concatenate([np.full(window - 1, np.nan), data])
    mean, std = np.full(size, np.nan), np.full(size, np.nan)
    for start in range(0, size, chunk):
        stop = min(start + chunk, size)
        windows = sliding_window_view(padded[start : stop + window - 1], window)
        valid = ~np.isnan(windows)
        count = valid.sum(axis=1)
        low = np.where(valid, windows, np.inf).min(axis=1)
        high = np.where(valid, windows, -np.inf).max(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            centre = np.where(valid, windows, 0.0).sum(axis=1) / count
            spread = np.where(valid, windows - centre[:, None], 0.0)
            variance = (spread**2).sum(axis=1) / (count - 1)
        flat = (count > 0) & (low == high)
        centre = np.where(flat, low, centre)
        variance = np.where(flat, 0.0, variance)
        enough = (count >= min_periods) & (count > 0)
        mean[start:stop] = np.where(enough, centre, np.nan)
        std[start:stop] = np.where(enough & (count > 1), np.sqrt(variance), np.nan)
    return pd.Series(mean, index=values.index), pd.Series(std, index=values.index)


def true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    """True range tiap candle: terbesar dari high - low, |high - close lalu|, |low - close lalu|.

    Candle pertama memakai high - low karena close sebelumnya tidak ada.
    """
    prev_close = close.shift(1)
    ranges = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1)
    return ranges.max(axis=1)


def wilder_rsi(close: pd.Series, period: int) -> pd.Series:
    """RSI Wilder skala 0 sampai 100. Kosong sampai ada `period` perubahan harga; harga diam total = 50."""
    change = close.diff()
    gain = wilder(change.clip(lower=0.0), period, first=1)
    loss = wilder(-change.clip(upper=0.0), period, first=1)
    total = gain + loss
    value = 100.0 * gain / total.where(total != 0.0)
    return value.where(~((total == 0.0) & total.notna()), 50.0)


__all__ = ["rolling_mean_std", "true_range", "wilder", "wilder_rsi"]
