"""Hidden Markov Model (HMM) Gaussian satu dimensi untuk rezim volatilitas: tenang atau ramai.

Kegunaan: pasar cenderung bertahan di satu keadaan selama beberapa hari (tenang berhari-hari, lalu ramai
berhari-hari). HMM menebak keadaan yang sedang berlangsung dari deret range harian, dan memberi peluang
keadaan itu berlanjut besok.

Cara baca: `p_high_next` 0,8 berarti model menaksir 80% peluang session besok termasuk keadaan ramai.

Aturan pemilik: range WAJIB dinormalisasi terhadap nama hari lebih dulu. Tanpa itu model hanya memisahkan
Sabtu-Minggu dari Senin-Jumat. Di sini yang masuk ke model adalah log range dikurangi rata-rata log range
nama hari yang sama pada minggu-minggu sebelumnya.

Batasan: jumlah keadaan ditentukan manusia; keadaan baru terlihat setelah beberapa hari (terlambat); dan
peluang yang dipakai hanya yang dihitung dari data sampai hari itu (filter), bukan yang dihaluskan dengan
data sesudahnya.

Ditulis dengan numpy saja supaya tidak menambah dependensi. Sumber algoritme: Rabiner (1989),
"A tutorial on hidden Markov models", algoritme forward-backward dan Baum-Welch dengan penskalaan.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .. import volatility as vol

_TINY = 1e-300


class GaussianHMM:
    """HMM dengan emisi Gaussian satu dimensi. Nilai kosong (NaN) diperlakukan sebagai hari tanpa pengamatan.

    Args:
        n_states: Jumlah keadaan. Setelah dilatih, keadaan diurutkan dari rata-rata terkecil ke terbesar.
        n_iter: Batas iterasi Baum-Welch.
        tol: Berhenti bila kenaikan log-likelihood per iterasi di bawah ini.
        min_var: Batas bawah varians, mencegah satu keadaan menyusut ke satu titik.
    """

    def __init__(self, n_states: int = 2, *, n_iter: int = 100, tol: float = 1e-6, min_var: float = 1e-4) -> None:
        if n_states < 2:
            raise ValueError("n_states minimal 2")
        if n_iter < 1:
            raise ValueError("n_iter minimal 1")
        self.n_states = int(n_states)
        self.n_iter = int(n_iter)
        self.tol = float(tol)
        self.min_var = float(min_var)
        self.means = np.zeros(self.n_states)
        self.variances = np.ones(self.n_states)
        self.transition = np.full((self.n_states, self.n_states), 1.0 / self.n_states)
        self.start = np.full(self.n_states, 1.0 / self.n_states)
        self.log_likelihood = -math.inf
        self.iterations = 0
        self.fitted = False

    # ------------------------------------------------------------------ bagian dalam
    def _emission(self, x: np.ndarray) -> np.ndarray:
        diff = x[:, None] - self.means[None, :]
        dens = np.exp(-0.5 * diff**2 / self.variances[None, :]) / np.sqrt(2.0 * math.pi * self.variances[None, :])
        dens[~np.isfinite(x)] = 1.0  # hari tanpa pengamatan tidak mengubah peluang keadaan
        return np.maximum(dens, _TINY)

    def _forward(self, dens: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        n = dens.shape[0]
        alpha = np.zeros_like(dens)
        scale = np.zeros(n)
        current = self.start * dens[0]
        for t in range(n):
            if t > 0:
                current = (alpha[t - 1] @ self.transition) * dens[t]
            scale[t] = current.sum()
            alpha[t] = current / scale[t]
        return alpha, scale

    def _backward(self, dens: np.ndarray, scale: np.ndarray) -> np.ndarray:
        n = dens.shape[0]
        beta = np.ones_like(dens)
        for t in range(n - 2, -1, -1):
            beta[t] = (self.transition @ (dens[t + 1] * beta[t + 1])) / scale[t + 1]
        return beta

    def _initialize(self, x: np.ndarray) -> None:
        finite = np.sort(x[np.isfinite(x)])
        groups = np.array_split(finite, self.n_states)
        self.means = np.array([g.mean() for g in groups])
        self.variances = np.full(self.n_states, max(float(finite.var()), self.min_var))
        stay = 0.9
        self.transition = np.full((self.n_states, self.n_states), (1.0 - stay) / (self.n_states - 1))
        np.fill_diagonal(self.transition, stay)
        self.start = np.full(self.n_states, 1.0 / self.n_states)

    def _sort_states(self) -> None:
        order = np.argsort(self.means, kind="stable")
        self.means = self.means[order]
        self.variances = self.variances[order]
        self.start = self.start[order]
        self.transition = self.transition[np.ix_(order, order)]

    # ------------------------------------------------------------------ pemakaian
    def fit(self, x: np.ndarray, *, warm_start: bool = False) -> GaussianHMM:
        """Latih dengan Baum-Welch. `warm_start` memakai parameter yang sudah ada sebagai titik awal."""
        x = np.asarray(x, dtype=float)
        observed = np.isfinite(x)
        if int(observed.sum()) < 10 * self.n_states:
            raise ValueError("Data terlalu sedikit untuk melatih HMM.")
        if not (warm_start and self.fitted):
            self._initialize(x)
        filled = np.where(observed, x, 0.0)
        previous = -math.inf
        for iteration in range(1, self.n_iter + 1):
            dens = self._emission(x)
            alpha, scale = self._forward(dens)
            beta = self._backward(dens, scale)
            log_likelihood = float(np.log(scale).sum())
            gamma = alpha * beta
            gamma /= gamma.sum(axis=1, keepdims=True)
            # xi[t, i, j] dijumlahkan sepanjang waktu
            follow = dens[1:] * beta[1:] / scale[1:, None]
            xi_sum = self.transition * (alpha[:-1].T @ follow)
            self.transition = xi_sum / np.maximum(xi_sum.sum(axis=1, keepdims=True), _TINY)
            self.start = gamma[0] / gamma[0].sum()
            weight = gamma * observed[:, None]
            total = np.maximum(weight.sum(axis=0), _TINY)
            self.means = (weight * filled[:, None]).sum(axis=0) / total
            diff = filled[:, None] - self.means[None, :]
            self.variances = np.maximum((weight * diff**2).sum(axis=0) / total, self.min_var)
            self.iterations = iteration
            self.log_likelihood = log_likelihood
            if log_likelihood - previous < self.tol:
                break
            previous = log_likelihood
        self._sort_states()
        self.fitted = True
        return self

    def filter(self, x: np.ndarray) -> np.ndarray:
        """Peluang tiap keadaan di hari t hanya dari data sampai hari t (tidak memakai hari sesudahnya)."""
        if not self.fitted:
            raise RuntimeError("HMM belum dilatih.")
        x = np.asarray(x, dtype=float)
        if x.size == 0:
            return np.zeros((0, self.n_states))
        alpha, _ = self._forward(self._emission(x))
        return alpha

    def predict_next(self, x: np.ndarray) -> np.ndarray:
        """Peluang tiap keadaan untuk hari t+1, dihitung dari data sampai hari t."""
        return self.filter(x) @ self.transition

    def expected_duration(self) -> np.ndarray:
        """Lama rata-rata bertahan di tiap keadaan, dalam hari."""
        stay = np.clip(np.diag(self.transition), 0.0, 1.0 - 1e-12)
        return 1.0 / (1.0 - stay)


def weekday_normalized(days: pd.DataFrame, weeks: int = 52) -> pd.Series:
    """Log range dikurangi rata-rata `weeks` kejadian SEBELUMNYA pada nama hari yang sama."""
    return days["lr"] - vol.weekday_level(days["lr"], days["wd"], weeks)


def regime_walk_forward(
    days: pd.DataFrame,
    *,
    year_from: int,
    n_states: int = 2,
    weeks: int = 52,
    min_train: int = 300,
    n_iter: int = 100,
) -> pd.DataFrame:
    """Rezim volatilitas per session, dihitung maju: model dilatih ulang tiap awal bulan dari masa lalu saja.

    Args:
        days: Tabel session dari `daily_sessions` (butuh kolom `date`, `lr`, `wd`).
        year_from: Tahun pertama yang dihitung.
        n_states: Jumlah keadaan (2 = tenang dan ramai).
        weeks: Jumlah minggu untuk normalisasi nama hari.
        min_train: Jumlah session terkecil untuk melatih.
        n_iter: Batas iterasi pelatihan.

    Returns:
        Tabel berindeks sama dengan `days`:
        `z` (log range setelah normalisasi nama hari), `p_high` (peluang keadaan paling ramai di session itu),
        `p_high_next` (peluang session berikutnya ramai), `state` (keadaan paling mungkin, 0 = paling tenang),
        `stay_high` (peluang ramai bertahan ke hari berikutnya menurut model bulan itu).
        Baris sebelum `year_from` atau sebelum data cukup berisi NaN.
    """
    z = weekday_normalized(days, weeks).to_numpy(dtype=float)
    out = pd.DataFrame(
        {"z": z, "p_high": np.nan, "p_high_next": np.nan, "state": np.nan, "stay_high": np.nan}, index=days.index
    )
    finite = np.flatnonzero(np.isfinite(z))
    if finite.size == 0:
        return out
    origin = int(finite[0])
    model = GaussianHMM(n_states, n_iter=n_iter)
    for first, end in vol.month_starts(days, year_from):
        # z baris `first - 1` sudah diketahui saat session itu tutup, jadi boleh ikut dilatih.
        train = z[origin:first]
        if int(np.isfinite(train).sum()) < min_train:
            continue
        model.fit(train, warm_start=True)
        filtered = model.filter(z[origin:end])[first - origin :]
        ahead = filtered @ model.transition
        rows = days.index[first:end]
        out.loc[rows, "p_high"] = filtered[:, -1]
        out.loc[rows, "p_high_next"] = ahead[:, -1]
        out.loc[rows, "state"] = filtered.argmax(axis=1).astype(float)
        out.loc[rows, "stay_high"] = float(model.transition[-1, -1])
    return out
