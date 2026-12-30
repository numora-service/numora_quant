"""GARCH(1,1): model prediksi varians (besar gerak harga) dari deret return.

Apa ini
    GARCH(1,1) menebak varians return periode berikutnya dari tiga bagian:
    rata-rata jangka panjang, kejutan terakhir (return kuadrat terakhir), dan tebakan varians terakhir.
    Rumusnya: h[t] = omega + alpha * r[t-1]^2 + beta * h[t-1].
    alpha = seberapa cepat model bereaksi pada gerak besar terbaru.
    beta = seberapa lama varians tinggi atau rendah bertahan.
    alpha + beta = persistence. Makin dekat ke 1, makin lambat varians kembali ke rata-rata jangka panjang.

Kegunaan
    - Pembanding wajib untuk metode prediksi volatilitas lain (misalnya model ML). Metode baru
      baru layak dipakai bila lebih baik dari GARCH pada data yang sama tanpa look-ahead.
    - Ukuran risiko: dasar ukuran posisi atau jarak stop yang mengikuti volatilitas.

Cara membaca keluaran
    - Keluaran adalah VARIANS dalam satuan return kuadrat (return 0.03 = 3 persen; varians 0.0009).
    - Akar varians = volatilitas per periode, satuannya sama dengan return. Contoh: varians 0.0009 pada
      return harian berarti volatilitas sekitar 3 persen per hari.
    - `long_run_variance` = varians rata-rata yang dituju model dalam jangka panjang.

Batasan
    - Mengasumsikan return berdistribusi normal. Return kripto berekor tebal, jadi gerak ekstrem lebih
      sering terjadi daripada yang diperkirakan model.
    - Lambat menangkap lonjakan mendadak: varians baru naik SESUDAH gerak besar terjadi.
    - Hanya menebak besar gerak, bukan arah. Tidak memberi sinyal beli atau jual.
    - Rata-rata return dianggap nol (lihat `fit_garch`).
    - Belum dinilai pada data asli proyek. Tidak ada klaim akurasi atau keuntungan.

Semua fungsi deterministik (tanpa bilangan acak) dan murni numpy/scipy.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.signal import lfilter

# Batas atas persistence saat optimasi, supaya alpha + beta < 1 tegas dan long-run variance terhingga.
_MAX_PERSISTENCE = 1.0 - 1e-6
# Batas bawah omega pada skala internal (varians sampel = 1).
_MIN_OMEGA_SCALED = 1e-8
# Titik awal (alpha, beta) yang dicoba; omega awal dari variance targeting.
_START_POINTS: tuple[tuple[float, float], ...] = ((0.05, 0.90), (0.10, 0.80), (0.03, 0.96))
_LOG_2PI = math.log(2.0 * math.pi)


@dataclass(frozen=True)
class GarchFit:
    """Hasil estimasi GARCH(1,1) dalam satuan return asli.

    omega: konstanta varians (satuan return kuadrat). alpha, beta: tanpa satuan.
    loglik: log-likelihood Gaussian pada data latih (satuan asli). n: jumlah return latih.
    converged: True bila optimizer melapor sukses dan semua kendala terpenuhi.
    """

    omega: float
    alpha: float
    beta: float
    loglik: float
    n: int
    converged: bool

    @property
    def persistence(self) -> float:
        """alpha + beta: seberapa lama kejutan varians bertahan (selalu < 1)."""
        return self.alpha + self.beta

    @property
    def long_run_variance(self) -> float:
        """Varians jangka panjang omega / (1 - alpha - beta), satuan return kuadrat."""
        return self.omega / (1.0 - self.persistence)


def _as_finite_array(returns: object, name: str = "returns") -> np.ndarray:
    """Ubah input menjadi array float 1 dimensi dan tolak NaN atau inf."""
    arr = np.asarray(returns, dtype=float)
    if arr.ndim != 1:
        raise ValueError(f"{name} harus deret 1 dimensi, bukan {arr.ndim} dimensi.")
    bad = ~np.isfinite(arr)
    if bad.any():
        first = int(np.flatnonzero(bad)[0])
        raise ValueError(f"{name} berisi NaN atau inf (pertama di posisi {first}). Bersihkan data dulu.")
    return arr


def _variance_path(r2: np.ndarray, omega: float, alpha: float, beta: float, h0: float) -> np.ndarray:
    """Hitung h[0..n-1] dengan h[0] = h0 dan h[t] = omega + alpha*r2[t-1] + beta*h[t-1].

    Rekursi linear ini dihitung dengan lfilter (cepat, tanpa loop Python).
    """
    x = np.empty_like(r2)
    if x.size == 0:
        return x
    x[0] = h0
    x[1:] = omega + alpha * r2[:-1]
    return np.asarray(lfilter([1.0], [1.0, -beta], x), dtype=float)


def _neg_loglik(params: np.ndarray, r2: np.ndarray, h0: float) -> float:
    """Negatif log-likelihood Gaussian rata-rata nol (dibagi n agar skala fungsi stabil)."""
    omega, alpha, beta = (float(v) for v in params)
    if omega <= 0.0 or alpha < 0.0 or beta < 0.0 or alpha + beta >= 1.0:
        return 1e10
    h = _variance_path(r2, omega, alpha, beta, h0)
    if not np.all(h > 0.0) or not np.all(np.isfinite(h)):
        return 1e10
    return float(0.5 * np.mean(_LOG_2PI + np.log(h) + r2 / h))


def fit_garch(returns: object, *, min_obs: int = 250) -> GarchFit:
    """Estimasi omega, alpha, beta GARCH(1,1) dengan MLE Gaussian.

    Rata-rata return dianggap nol; return TIDAK dikurangi rata-rata sampel. Alasannya: rata-rata return
    harian kripto jauh lebih kecil dari simpangan bakunya, sehingga menaksirnya hanya menambah galat;
    selain itu rata-rata sampel memakai seluruh jendela dan menjadi parameter tambahan yang ikut berubah
    di walk-forward. Ini praktik umum untuk model risiko.

    Kendala: omega > 0, alpha >= 0, beta >= 0, alpha + beta < 1.
    Varians awal h[0] = varians sampel rata-rata nol, yaitu mean(r^2) pada data latih.
    Optimasi dilakukan pada return yang diskalakan agar mean(r^2) = 1 (stabil untuk return kecil seperti
    0.03), lalu omega dan loglik dikembalikan ke satuan asli. Titik awal dari variance targeting:
    omega = mean(r^2) * (1 - alpha - beta). Beberapa titik awal tetap dicoba; yang terbaik dipilih.
    """
    if min_obs < 3:
        raise ValueError("min_obs minimal 3.")
    r = _as_finite_array(returns)
    n = int(r.size)
    if n < min_obs:
        raise ValueError(f"Data terlalu sedikit untuk GARCH: {n} return, minimal {min_obs}.")
    sample_var = float(np.mean(r * r))
    if not sample_var > 0.0:
        raise ValueError("Varians return nol (semua return 0). GARCH tidak bisa diestimasi.")

    # Skala internal: r_s = r / sqrt(sample_var), sehingga mean(r_s^2) = 1.
    r2s = (r * r) / sample_var
    h0s = 1.0
    bounds = [(_MIN_OMEGA_SCALED, 10.0), (0.0, 1.0), (0.0, 1.0)]
    constraints = [{"type": "ineq", "fun": lambda p: _MAX_PERSISTENCE - p[1] - p[2]}]

    best_x: np.ndarray | None = None
    best_f = math.inf
    best_ok = False
    for a0, b0 in _START_POINTS:
        x0 = np.array([1.0 - a0 - b0, a0, b0])
        res = minimize(
            _neg_loglik,
            x0,
            args=(r2s, h0s),
            method="SLSQP",
            bounds=bounds,
            constraints=constraints,
            options={"maxiter": 500, "ftol": 1e-12},
        )
        x = np.asarray(res.x, dtype=float)
        f = _neg_loglik(x, r2s, h0s)
        if f < best_f:
            best_x, best_f, best_ok = x, f, bool(res.success)

    if best_x is None or not math.isfinite(best_f) or best_f >= 1e10:
        raise ValueError("Optimasi GARCH gagal menemukan parameter yang sah.")

    omega_s = max(float(best_x[0]), _MIN_OMEGA_SCALED)
    alpha = min(max(float(best_x[1]), 0.0), 1.0)
    beta = min(max(float(best_x[2]), 0.0), 1.0)
    if alpha + beta > _MAX_PERSISTENCE:
        shrink = _MAX_PERSISTENCE / (alpha + beta)
        alpha, beta = alpha * shrink, beta * shrink

    # Kembali ke satuan asli: h = h_s * sample_var; loglik asli = loglik_s - n/2 * log(sample_var).
    loglik = -best_f * n - 0.5 * n * math.log(sample_var)
    converged = best_ok and omega_s > 0.0 and alpha >= 0.0 and beta >= 0.0 and alpha + beta < 1.0
    return GarchFit(
        omega=omega_s * sample_var,
        alpha=alpha,
        beta=beta,
        loglik=float(loglik),
        n=n,
        converged=converged,
    )


def garch_filter(returns: object, fit: GarchFit, *, initial_variance: float | None = None) -> np.ndarray:
    """Varians bersyarat h[t] untuk tiap return ke-t, hanya dari return SEBELUM t.

    h[0] = initial_variance bila diberikan, bila tidak = fit.long_run_variance. Long-run variance hanya
    bergantung pada parameter, bukan pada data yang sedang disaring, sehingga tidak ada look-ahead selama
    parameter dilatih dari data masa lalu. Satuan: return kuadrat.
    """
    r = _as_finite_array(returns)
    h0 = fit.long_run_variance if initial_variance is None else float(initial_variance)
    if not (math.isfinite(h0) and h0 > 0.0):
        raise ValueError("initial_variance harus angka positif dan terhingga.")
    return _variance_path(r * r, fit.omega, fit.alpha, fit.beta, h0)


def garch_forecast(
    returns: object, fit: GarchFit, horizon: int = 1, *, initial_variance: float | None = None
) -> np.ndarray:
    """Tebakan varians untuk langkah 1..horizon sesudah return terakhir.

    Langkah 1: h1 = omega + alpha * r_terakhir^2 + beta * h_terakhir (h dari `garch_filter`).
    Langkah k: LR + (alpha + beta)^(k-1) * (h1 - LR), LR = long_run_variance. Makin jauh, makin dekat ke LR.
    Satuan: return kuadrat per periode (bukan varians kumulatif).
    """
    if horizon < 1:
        raise ValueError("horizon minimal 1.")
    r = _as_finite_array(returns)
    if r.size == 0:
        raise ValueError("returns kosong; butuh minimal 1 return untuk menebak.")
    h = garch_filter(r, fit, initial_variance=initial_variance)
    h1 = fit.omega + fit.alpha * float(r[-1]) ** 2 + fit.beta * float(h[-1])
    lr = fit.long_run_variance
    steps = np.arange(horizon, dtype=float)
    return lr + fit.persistence**steps * (h1 - lr)


def walk_forward_garch(returns: pd.Series, *, train: int = 730, refit_every: int = 30, min_obs: int = 250) -> pd.Series:
    """Tebakan varians satu langkah ke depan secara walk-forward, tanpa look-ahead.

    Baris i = tebakan varians return ke-(i+1), dibuat saat return i sudah diketahui, hanya dari return <= i.
    Parameter dilatih ulang pada baris pertama yang datanya cukup lalu tiap `refit_every` baris, memakai
    `train` return terakhir (sampai dan termasuk baris itu). Di antara dua refit parameter tetap, dan varians
    disaring mulai dari awal jendela latih terakhir dengan h awal = long_run_variance parameter itu.
    Jadwal refit hanya bergantung pada posisi baris, sehingga memotong data masa depan tidak mengubah hasil lama.

    NaN: NaN di AWAL deret (misalnya dari pct_change) dilewati dan barisnya bernilai NaN. NaN atau inf di
    tengah atau akhir ditolak dengan ValueError, karena melompatinya akan menggeser urutan waktu diam-diam.
    Baris sebelum ada `train` return sah bernilai NaN. Keluaran: Series float, indeks sama dengan input.
    """
    if not isinstance(returns, pd.Series):
        raise ValueError("returns harus pandas Series.")
    if refit_every < 1:
        raise ValueError("refit_every minimal 1.")
    if train < min_obs:
        raise ValueError(f"train ({train}) tidak boleh lebih kecil dari min_obs ({min_obs}).")

    values = returns.to_numpy(dtype=float, na_value=np.nan)
    out = np.full(values.size, np.nan)
    finite = np.isfinite(values)
    # inf selalu ditolak. NaN hanya boleh di awal deret; sesudah return sah pertama semua harus terhingga.
    start = int(np.flatnonzero(finite)[0]) if finite.any() else values.size
    bad = np.flatnonzero(np.isinf(values) | (~finite & (np.arange(values.size) >= start)))
    if bad.size:
        first_bad = int(bad[0])
        raise ValueError(
            f"returns berisi NaN atau inf di tengah deret (posisi {first_bad}). "
            "Hanya NaN di awal deret yang dilewati; bersihkan data dulu."
        )

    if start == values.size:
        return pd.Series(out, index=returns.index, name="garch_variance")
    r = values[start:]
    m = int(r.size)
    first = train - 1  # posisi (relatif ke start) baris pertama yang punya `train` return
    for refit_pos in range(first, m, refit_every):
        fit_start = refit_pos - train + 1
        fit = fit_garch(r[fit_start : refit_pos + 1], min_obs=min_obs)
        block_end = min(refit_pos + refit_every, m)  # eksklusif
        seg = r[fit_start:block_end]
        h = garch_filter(seg, fit)
        h_next = fit.omega + fit.alpha * seg * seg + fit.beta * h
        offset = refit_pos - fit_start
        out[start + refit_pos : start + block_end] = h_next[offset:]
    return pd.Series(out, index=returns.index, name="garch_variance")
