"""Ukuran ketepatan prediksi dan uji beda dua model.

Kegunaan: menjawab "apakah model A benar-benar lebih tepat dari model B, atau hanya kebetulan?".
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy import stats as sps


def _pair(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if a.shape != b.shape:
        raise ValueError("Panjang kedua deret harus sama.")
    keep = np.isfinite(a) & np.isfinite(b)
    return a[keep], b[keep]


def r2_score(actual: np.ndarray, pred: np.ndarray) -> float:
    """Bagian naik turun `actual` yang tertebak. 1 = sempurna, 0 = setara menebak rata-rata, negatif = lebih buruk."""
    a, p = _pair(actual, pred)
    if a.size < 3:
        return math.nan
    spread = float(((a - a.mean()) ** 2).sum())
    return math.nan if spread == 0 else 1.0 - float(((a - p) ** 2).sum()) / spread


def mean_abs_miss_pp(actual_log: np.ndarray, pred_log: np.ndarray) -> float:
    """Rata-rata meleset dalam poin persen range (input dalam log)."""
    a, p = _pair(actual_log, pred_log)
    return math.nan if a.size == 0 else float(np.abs(np.exp(a) - np.exp(p)).mean() * 100.0)


def coverage(actual: np.ndarray, bound: np.ndarray) -> float:
    """Bagian kejadian yang `actual`-nya tidak melewati `bound`."""
    a, b = _pair(actual, bound)
    return math.nan if a.size == 0 else float((a <= b).mean())


def pinball_loss(actual: np.ndarray, pred: np.ndarray, q: float) -> float:
    """Kerugian kuantil: makin kecil makin baik untuk tebakan kuantil `q`."""
    if not 0.0 < q < 1.0:
        raise ValueError("q harus di antara 0 dan 1")
    a, p = _pair(actual, pred)
    if a.size == 0:
        return math.nan
    diff = a - p
    return float(np.maximum(q * diff, (q - 1.0) * diff).mean())


@dataclass(frozen=True)
class DMResult:
    """Hasil uji Diebold-Mariano.

    Attributes:
        statistic: Positif berarti model A lebih tepat.
        p_value: Peluang melihat selisih sebesar ini bila sebenarnya A tidak lebih tepat (satu sisi).
        mean_diff: Rata-rata (kerugian B - kerugian A).
        n: Jumlah pasangan.
        lag: Jumlah lag yang dipakai untuk mengoreksi kesalahan yang berurutan saling terkait.
    """

    statistic: float
    p_value: float
    mean_diff: float
    n: int
    lag: int


def diebold_mariano(loss_a: np.ndarray, loss_b: np.ndarray, *, lag: int | None = None) -> DMResult:
    """Uji apakah model A punya kerugian lebih kecil dari model B (satu sisi).

    Memakai varians Newey-West (kernel Bartlett) dan koreksi sampel kecil Harvey-Leybourne-Newbold untuk
    tebakan satu langkah ke depan. Sumber: Diebold dan Mariano (1995); Harvey, Leybourne, Newbold (1997).

    Args:
        loss_a: Kerugian model A per kejadian (misalnya kesalahan kuadrat).
        loss_b: Kerugian model B pada kejadian yang sama.
        lag: Jumlah lag autokorelasi. Kosong = pembulatan ke bawah dari akar pangkat tiga jumlah data.
    """
    a, b = _pair(loss_a, loss_b)
    n = a.size
    if n < 10:
        return DMResult(math.nan, math.nan, math.nan, n, 0)
    d = b - a
    mean = float(d.mean())
    use_lag = int(n ** (1.0 / 3.0)) if lag is None else int(lag)
    if use_lag < 0 or use_lag >= n:
        raise ValueError("lag tidak masuk akal")
    centered = d - mean
    variance = float(centered @ centered) / n
    for k in range(1, use_lag + 1):
        gamma = float(centered[k:] @ centered[:-k]) / n
        variance += 2.0 * (1.0 - k / (use_lag + 1.0)) * gamma
    if variance <= 0:
        return DMResult(math.nan, math.nan, mean, n, use_lag)
    statistic = mean / math.sqrt(variance / n) * math.sqrt((n - 1.0) / n)
    return DMResult(statistic, float(sps.t.sf(statistic, df=n - 1)), mean, n, use_lag)
