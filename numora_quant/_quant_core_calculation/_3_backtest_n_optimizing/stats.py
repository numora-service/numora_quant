"""Statistik untuk menilai apakah sebuah hasil backtest bisa dibedakan dari kebetulan.

Semua fungsi murni dan hanya memakai numpy dan scipy.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
from scipy import stats as sps

EULER_GAMMA = 0.5772156649015329


def t_test_mean_positive(values: Sequence[float] | np.ndarray) -> tuple[float, float]:
    """Uji t satu sisi: apakah rata-rata `values` lebih besar dari nol.

    Mengembalikan `(t, p)`. p kecil berarti rata-rata positif itu sulit dijelaskan oleh kebetulan saja.
    Kurang dari 2 nilai, atau semua nilai sama, mengembalikan `(nan, 1.0)`.
    """
    data = np.asarray(values, dtype=float)
    data = data[np.isfinite(data)]
    if data.size < 2:
        return math.nan, 1.0
    sd = float(data.std(ddof=1))
    if sd == 0.0:
        return math.nan, 1.0
    t = float(data.mean()) / (sd / math.sqrt(data.size))
    return t, float(sps.t.sf(t, df=data.size - 1))


def bonferroni(p_value: float, n_tests: int) -> float:
    """Koreksi Bonferroni: p dikali jumlah pengujian, paling besar 1."""
    if n_tests < 1:
        raise ValueError("n_tests minimal 1")
    if not math.isfinite(p_value):
        return 1.0
    return min(1.0, max(0.0, p_value) * n_tests)


def holm(p_values: Sequence[float]) -> list[float]:
    """Koreksi Holm (lebih longgar dari Bonferroni, tetap menjaga peluang salah temuan keluarga).

    Mengembalikan p terkoreksi dalam urutan masukan.
    """
    p = np.asarray([1.0 if not math.isfinite(v) else v for v in p_values], dtype=float)
    m = p.size
    if m == 0:
        return []
    order = np.argsort(p, kind="stable")
    adjusted = np.empty(m)
    running = 0.0
    for rank, index in enumerate(order):
        running = max(running, (m - rank) * p[index])
        adjusted[index] = min(1.0, running)
    return [float(v) for v in adjusted]


def benjamini_hochberg(p_values: Sequence[float]) -> list[float]:
    """Koreksi Benjamini-Hochberg (mengendalikan porsi temuan palsu, bukan peluang satu temuan palsu)."""
    p = np.asarray([1.0 if not math.isfinite(v) else v for v in p_values], dtype=float)
    m = p.size
    if m == 0:
        return []
    order = np.argsort(p, kind="stable")
    adjusted = np.empty(m)
    running = 1.0
    for rank in range(m - 1, -1, -1):
        index = order[rank]
        running = min(running, p[index] * m / (rank + 1))
        adjusted[index] = running
    return [float(v) for v in adjusted]


def sharpe_ratio(returns: Sequence[float] | np.ndarray) -> float:
    """Sharpe per periode (rata-rata dibagi simpangan baku), tanpa disetahunkan. nan bila tidak bisa dihitung."""
    data = np.asarray(returns, dtype=float)
    data = data[np.isfinite(data)]
    if data.size < 2:
        return math.nan
    sd = float(data.std(ddof=1))
    if sd == 0.0:
        return math.nan
    return float(data.mean()) / sd


def probabilistic_sharpe_ratio(sharpe: float, n_obs: int, skew: float, kurt: float, benchmark: float = 0.0) -> float:
    """Peluang Sharpe yang sebenarnya di atas `benchmark` (Bailey dan Lopez de Prado, 2012).

    `sharpe` dan `benchmark` per periode (tidak disetahunkan), `kurt` adalah kurtosis biasa (normal = 3).
    """
    if n_obs < 2 or not all(math.isfinite(v) for v in (sharpe, skew, kurt, benchmark)):
        return math.nan
    variance = 1.0 - skew * sharpe + (kurt - 1.0) / 4.0 * sharpe * sharpe
    if variance <= 0:
        return math.nan
    z = (sharpe - benchmark) * math.sqrt(n_obs - 1) / math.sqrt(variance)
    return float(sps.norm.cdf(z))


def expected_max_sharpe(n_trials: int, sharpe_std: float) -> float:
    """Sharpe tertinggi yang diharapkan muncul dari `n_trials` percobaan TANPA keunggulan sama sekali.

    `sharpe_std` adalah simpangan baku Sharpe antar percobaan. Makin banyak percobaan, makin tinggi Sharpe
    terbaik yang muncul hanya karena kebetulan.
    """
    if n_trials < 1:
        raise ValueError("n_trials minimal 1")
    if n_trials == 1 or not math.isfinite(sharpe_std) or sharpe_std <= 0:
        return 0.0
    a = sps.norm.ppf(1.0 - 1.0 / n_trials)
    b = sps.norm.ppf(1.0 - 1.0 / (n_trials * math.e))
    return float(sharpe_std * ((1.0 - EULER_GAMMA) * a + EULER_GAMMA * b))


def deflated_sharpe_ratio(
    returns: Sequence[float] | np.ndarray, n_trials: int, sharpe_std: float | None = None
) -> float:
    """Deflated Sharpe Ratio (Bailey dan Lopez de Prado, 2014): peluang Sharpe ini nyata setelah
    memperhitungkan jumlah percobaan, panjang data, kemencengan, dan ekor tebal.

    `sharpe_std` adalah simpangan baku Sharpe antar percobaan. Bila kosong, dipakai galat baku Sharpe ini
    sendiri, `1 / sqrt(n - 1)`, sebagai perkiraan. Nilai di atas 0,95 lazim dianggap meyakinkan.
    """
    data = np.asarray(returns, dtype=float)
    data = data[np.isfinite(data)]
    sharpe = sharpe_ratio(data)
    if not math.isfinite(sharpe):
        return math.nan
    spread = sharpe_std if sharpe_std is not None else 1.0 / math.sqrt(data.size - 1)
    benchmark = expected_max_sharpe(n_trials, spread)
    skew = float(sps.skew(data))
    kurt = float(sps.kurtosis(data, fisher=False))
    return probabilistic_sharpe_ratio(sharpe, int(data.size), skew, kurt, benchmark)
