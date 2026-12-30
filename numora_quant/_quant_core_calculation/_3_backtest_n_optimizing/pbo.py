"""Probability of Backtest Overfitting (PBO) lewat Combinatorially Symmetric Cross-Validation (CSCV).

Apa ini
    Ketika kita mencoba N konfigurasi parameter pada satu riwayat data, konfigurasi terbaik di
    data latih (in-sample / IS) bisa saja unggul semata karena kebetulan. CSCV membagi matriks
    return (T periode waktu x N konfigurasi) menjadi S blok waktu yang sama panjang (S genap),
    lalu menguji semua C(S, S/2) cara membagi blok menjadi separuh latih dan separuh uji
    (out-of-sample / OOS). Pada tiap pembagian:
    1. Pilih konfigurasi terbaik di separuh IS menurut Sharpe ratio (`stats.sharpe_ratio`).
    2. Cari peringkat OOS konfigurasi tersebut di antara semua N konfigurasi (1 = terburuk, N = terbaik).
    3. Hitung peringkat relatif omega = rank / (N + 1) dalam (0, 1) dan logit lambda = ln(omega / (1 - omega)).
    4. PBO adalah proporsi pembagian dengan lambda <= 0 (konfigurasi terbaik IS berada di atau
       di bawah median OOS), sesuai F(0) = integral_{-inf}^0 f(lambda) d lambda pada makalah.

Kegunaan
    - Menaksir risiko overfitting saat memilih satu kombinasi parameter terbaik dari sekumpulan
      kandidat yang diuji pada rentang waktu yang sama.
    - Pelengkap walk-forward dan Deflated Sharpe Ratio.

Cara membaca keluaran
    - `pbo` berada di [0, 1]: makin dekat ke 0 makin kecil indikasi overfitting; sekitar 0,5 berarti
      pilihan terbaik IS tidak lebih baik dari tebakan acak di luar sampel; di atas 0,5 berarti
      pemilihan IS cenderung merugikan di luar sampel.
    - `logits`: sebaran nilai lambda per kombinasi. Positif = terbaik IS tetap di atas median OOS;
      negatif = jatuh di bawah median OOS.
    - `degradation_slope`: kemiringan regresi linear Sharpe OOS terhadap Sharpe IS terbaik. Nilai
      negatif menunjukkan makin tinggi Sharpe IS justru makin buruk Sharpe OOS.

Batasan
    - Membutuhkan matriks return per periode dari SEMUA konfigurasi yang pernah dicoba. Bila
      konfigurasi yang kalah dibuang sebelum masuk matriks, PBO akan terlihat terlalu kecil.
    - Mengasumsikan blok waktu kira-kira dapat dipertukarkan; autokorelasi kuat atau perubahan
      rezim besar antar blok dapat memengaruhi taksiran.
    - Jumlah kombinasi C(S, S/2) tumbuh sangat cepat (S=16 -> 12.870; S=20 -> 184.756), sehingga
      dibatasi oleh `max_combinations`.
    - Alat diagnostik validasi, bukan jaminan strategi menguntungkan. PBO rendah tidak otomatis
      berarti strategi layak atau untung setelah biaya.

Rujukan
    - Bailey, Borwein, Lopez de Prado, Zhu (2017), The probability of backtest overfitting,
      Journal of Computational Finance 20(4), 39-69. https://doi.org/10.21314/JCF.2016.322
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats as sps

from .stats import sharpe_ratio

# Batas bawaan jumlah kombinasi C(S, S/2). S=16 menghasilkan 12.870 kombinasi (masih di bawah batas);
# S=18 menghasilkan 48.620 kombinasi dan ditolak kecuali pemanggil menaikkan batas secara sadar.
DEFAULT_MAX_COMBINATIONS = 20_000


@dataclass(frozen=True)
class PboResult:
    """Hasil estimasi PBO dengan metode CSCV.

    pbo: proporsi kombinasi dengan logit <= 0 (satuan: probabilitas 0..1).
    logits: array 1D float64 berisi nilai logit lambda_c untuk tiap kombinasi c.
    n_combinations: jumlah kombinasi C(S, S/2) yang dievaluasi.
    n_blocks: jumlah blok waktu S (genap).
    n_configs: jumlah konfigurasi N (kolom matriks return).
    n_obs_used: jumlah baris waktu yang dipakai (kelipatan S terdekat <= T; sisa baris akhir dibuang).
    degradation_slope: kemiringan regresi linear OLS Sharpe OOS terhadap Sharpe IS terbaik
        (nan bila Sharpe IS terbaik konstan di semua kombinasi).
    """

    pbo: float
    logits: np.ndarray
    n_combinations: int
    n_blocks: int
    n_configs: int
    n_obs_used: int
    degradation_slope: float


def _validate_int(value: object, name: str, *, minimum: int) -> int:
    """Pastikan argumen bilangan bulat (bukan bool) dan >= minimum."""
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        raise ValueError(f"{name} harus bilangan bulat.")
    ival = int(value)
    if ival < minimum:
        raise ValueError(f"{name} minimal {minimum}, bukan {ival}.")
    return ival


def _subset_sharpes(blocks: np.ndarray, indices: tuple[int, ...]) -> np.ndarray:
    """Hitung vektor Sharpe per konfigurasi pada gabungan blok `indices` memakai `stats.sharpe_ratio`."""
    # blocks berbentuk (S, block_len, N); gabungkan blok terpilih menjadi (half_len, N).
    sample = blocks[list(indices)].reshape(-1, blocks.shape[2])
    n_configs = blocks.shape[2]
    out = np.empty(n_configs, dtype=float)
    for col in range(n_configs):
        val = sharpe_ratio(sample[:, col])
        if not math.isfinite(val):
            raise ValueError(
                f"Sharpe konfigurasi kolom {col} tidak terdefinisi (simpangan baku nol) pada subset blok {indices}."
            )
        out[col] = val
    return out


def _ols_slope(x: np.ndarray, y: np.ndarray) -> float:
    """Kemiringan regresi linear OLS y = a + b * x; nan bila varians x nol."""
    x_centered = x - float(np.mean(x))
    denom = float(np.dot(x_centered, x_centered))
    if denom <= 0.0:
        return math.nan
    y_centered = y - float(np.mean(y))
    return float(np.dot(x_centered, y_centered) / denom)


def compute_pbo(
    returns: object,
    *,
    n_blocks: int = 8,
    max_combinations: int = DEFAULT_MAX_COMBINATIONS,
) -> PboResult:
    """Hitung Probability of Backtest Overfitting (PBO) lewat CSCV (Bailey dkk., 2017).

    Matriks `returns` berukuran T x N (baris = periode waktu, kolom = konfigurasi) dipotong ke
    T_used = (T // S) * S baris pertama lalu dibagi menjadi S blok berurutan yang sama panjang.
    Setiap subset beranggotakan S/2 blok dievaluasi satu kali dengan `stats.sharpe_ratio` dan
    dipakai ulang sebagai IS maupun OOS pasangannya (memanfaatkan simetri CSCV).

    Penanganan nilai seri (tie): bila lebih dari satu konfigurasi seri sebagai juara IS (dalam
    toleransi 1e-12), dipakai rata-rata peringkat OOS seluruh juara IS tersebut sehingga hasil
    tidak bergantung pada urutan kolom. Peringkat OOS memakai `scipy.stats.rankdata(..., method='average')`
    (1 = terburuk, N = terbaik). Bila semua konfigurasi identik, seluruh peringkat rata-rata tepat
    (N + 1) / 2 sehingga omega = 0,5, semua logit = 0,0, dan PBO = 1,0 (konservatif: tidak ada
    keunggulan OOS di atas median).

    Args:
        returns: matriks 2D float (T x N), satuan return per periode. Tanpa NaN/inf, N >= 2.
        n_blocks: jumlah blok waktu S; harus bilangan bulat genap >= 2 (bawaan 8 -> 70 kombinasi).
        max_combinations: batas maksimum C(S, S/2) untuk menjaga waktu jalan (bawaan 20.000).

    Returns:
        `PboResult` berisi PBO, array logit, jumlah kombinasi, dan kemiringan degradasi OOS vs IS.
    """
    arr = np.asarray(returns, dtype=float)
    if arr.ndim != 2:
        raise ValueError(f"returns harus matriks 2 dimensi (T x N), bukan {arr.ndim} dimensi.")
    if not np.all(np.isfinite(arr)):
        raise ValueError("returns berisi NaN atau inf. Bersihkan data dulu.")

    t_rows, n_configs = int(arr.shape[0]), int(arr.shape[1])
    if n_configs < 2:
        raise ValueError(f"Jumlah konfigurasi (kolom) minimal 2, bukan {n_configs}.")

    s_blocks = _validate_int(n_blocks, "n_blocks", minimum=2)
    if s_blocks % 2 != 0:
        raise ValueError(f"n_blocks (S) harus bilangan genap, bukan {s_blocks}.")

    max_comb = _validate_int(max_combinations, "max_combinations", minimum=1)
    half = s_blocks // 2
    n_comb = math.comb(s_blocks, half)
    if n_comb > max_comb:
        raise ValueError(
            f"Jumlah kombinasi C({s_blocks}, {half}) = {n_comb} melebihi batas max_combinations={max_comb}. "
            "Kurangi n_blocks atau naikkan max_combinations secara eksplisit."
        )

    block_len = t_rows // s_blocks
    if block_len < 1 or block_len * half < 2:
        raise ValueError(
            f"Jumlah baris T={t_rows} tidak cukup untuk S={s_blocks} blok "
            "(butuh minimal 1 baris per blok dan minimal 2 baris di tiap separuh sampel untuk Sharpe)."
        )

    n_obs_used = block_len * s_blocks
    blocks = arr[:n_obs_used].reshape(s_blocks, block_len, n_configs)

    all_blocks = set(range(s_blocks))
    subsets = list(itertools.combinations(range(s_blocks), half))
    # Hitung Sharpe sekali per subset; tiap subset menjadi IS sekali dan OOS bagi komplemennya.
    sharpe_cache: dict[tuple[int, ...], np.ndarray] = {sub: _subset_sharpes(blocks, sub) for sub in subsets}

    logits = np.empty(n_comb, dtype=float)
    is_best_sharpes = np.empty(n_comb, dtype=float)
    oos_selected_sharpes = np.empty(n_comb, dtype=float)
    denom_rank = float(n_configs + 1)

    for idx, is_sub in enumerate(subsets):
        oos_sub = tuple(sorted(all_blocks.difference(is_sub)))
        is_sr = sharpe_cache[is_sub]
        oos_sr = sharpe_cache[oos_sub]

        # Bila lebih dari satu konfigurasi seri sebagai juara IS (toleransi 1e-12), pakai rata-rata
        # peringkat dan Sharpe OOS seluruh juara agar hasil tidak bergantung pada urutan kolom.
        max_is = float(np.max(is_sr))
        winners = np.flatnonzero(is_sr >= max_is - 1e-12)
        is_best_sharpes[idx] = float(np.mean(is_sr[winners]))
        oos_selected_sharpes[idx] = float(np.mean(oos_sr[winners]))

        # Peringkat OOS menaik: 1 = terburuk, N = terbaik.
        ranks = sps.rankdata(oos_sr, method="average")
        mean_rank = float(np.mean(ranks[winners]))
        omega = mean_rank / denom_rank
        logits[idx] = math.log(omega / (1.0 - omega))

    pbo_val = float(np.mean(logits <= 0.0))
    slope = _ols_slope(is_best_sharpes, oos_selected_sharpes)

    return PboResult(
        pbo=pbo_val,
        logits=logits,
        n_combinations=n_comb,
        n_blocks=s_blocks,
        n_configs=n_configs,
        n_obs_used=n_obs_used,
        degradation_slope=slope,
    )


GRID_PBO_BLOCKS = 8  # jumlah blok bawaan untuk PBO grid walk-forward (70 pembagian)
ONE_CONFIG = "grid hanya berisi satu kombinasi; PBO butuh minimal dua"
NO_ROWS = "tidak ada jendela uji yang dijalankan"


def grid_pbo(grid_returns: pd.DataFrame, *, n_blocks: int = GRID_PBO_BLOCKS) -> dict[str, Any]:
    """PBO dari matriks return grid walk-forward, dalam bentuk yang siap masuk catatan test tracker.

    `grid_returns` adalah keluaran `walk_forward(..., grid_returns=True)`: kolom `fold`, `time_ms`, lalu satu
    kolom return harian per kombinasi. Yang diukur: bila kombinasi terbaik dipilih di separuh blok waktu,
    seberapa sering ia jatuh ke separuh bawah di separuh blok lainnya.

    Keluaran selalu berisi kunci yang sama. `value` kosong (`None`) bila PBO tidak bisa dihitung, dengan
    sebabnya di `reason`: grid satu kombinasi, tidak ada baris, atau ada kombinasi yang tidak berdagang sama
    sekali di salah satu separuh sehingga Sharpe-nya tidak terdefinisi. Angka kosong bukan nol.
    """
    columns = [name for name in grid_returns.columns if name not in ("fold", "time_ms")]
    out: dict[str, Any] = {
        "value": None,
        "n_blocks": int(n_blocks),
        "n_configs": len(columns),
        "n_days": len(grid_returns),
        "n_days_used": 0,
        "n_splits": 0,
        "degradation_slope": None,
        "reason": "",
    }
    if len(columns) < 2:
        out["reason"] = ONE_CONFIG
        return out
    if grid_returns.empty:
        out["reason"] = NO_ROWS
        return out
    try:
        result = compute_pbo(grid_returns[columns].to_numpy(dtype=float), n_blocks=n_blocks)
    except ValueError as exc:
        out["reason"] = str(exc)
        return out
    slope = result.degradation_slope
    out.update(
        value=float(result.pbo),
        n_days_used=int(result.n_obs_used),
        n_splits=int(result.n_combinations),
        degradation_slope=float(slope) if math.isfinite(slope) else None,
    )
    return out
