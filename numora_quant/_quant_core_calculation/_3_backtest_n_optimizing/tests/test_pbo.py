"""Tes untuk Probability of Backtest Overfitting (PBO) lewat CSCV (`pbo.py`)."""

from __future__ import annotations

import math
import time

import numpy as np
import pytest

from numora_quant._quant_core_calculation._3_backtest_n_optimizing.pbo import compute_pbo
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.stats import sharpe_ratio


def test_pbo_hand_calculated_s4_n2():
    # S=4 blok, 2 baris per blok (T=8), N=2 konfigurasi.
    # Kolom 0 bagus di blok 0 & 1, buruk di blok 2 & 3.
    # Kolom 1 buruk di blok 0 & 1, bagus di blok 2 & 3.
    # Jadi kapan pun blok IS didominasi {0,1} -> col 0 menang IS, kalah OOS (rank=1, omega=1/3, logit=-ln(2)).
    # Kapan pun blok IS didominasi {2,3} -> col 1 menang IS, kalah OOS (rank=1, omega=1/3, logit=-ln(2)).
    # Untuk 4 split campuran ({0,2}, {0,3}, {1,2}, {1,3}), kita buat kolom 0 sedikit unggul di blok 0 dan 2
    # sehingga 4 split campuran memberi hasil yang bisa diverifikasi persis lewat stats.sharpe_ratio.
    blocks = np.array(
        [
            # Blok 0: col 0 kuat (+0.05, +0.07), col 1 lemah (-0.02, -0.04)
            [0.05, -0.02],
            [0.07, -0.04],
            # Blok 1: col 0 kuat (+0.04, +0.06), col 1 lemah (-0.03, -0.01)
            [0.04, -0.03],
            [0.06, -0.01],
            # Blok 2: col 0 lemah (-0.02, -0.04), col 1 kuat (+0.05, +0.07)
            [-0.02, 0.05],
            [-0.04, 0.07],
            # Blok 3: col 0 lemah (-0.03, -0.01), col 1 kuat (+0.04, +0.06)
            [-0.03, 0.04],
            [-0.01, 0.06],
        ]
    )
    # Cek hitungan tangan tiap split C(4, 2) = 6:
    # 1. IS=(0,1), OOS=(2,3): IS col0 > col1; OOS col0 < col1 -> rank OOS col0 = 1 -> omega = 1/3 -> logit = -ln(2)
    # 2. IS=(2,3), OOS=(0,1): IS col1 > col0; OOS col1 < col0 -> rank OOS col1 = 1 -> omega = 1/3 -> logit = -ln(2)
    # 3. IS=(0,2), OOS=(1,3): IS col0 & col1 punya nilai sama (0.05,0.07,-0.02,-0.04) -> Sharpe sama persis!
    #    Semua split campuran (0,2), (0,3), (1,2), (1,3) punya Sharpe col0 == col1? Cek:
    #    (0,3): col0=[0.05,0.07,-0.03,-0.01] mean=+0.02; col1=[-0.02,-0.04,0.04,0.06] mean=+0.01 -> col0 > col1!
    #    OOS=(1,2): col0=[0.04,0.06,-0.02,-0.04] mean=+0.01; col1=[-0.03,-0.01,0.05,0.07] mean=+0.02 -> col0 < col1!
    #    Jadi pada (0,3) dan (1,2), pemenang IS kalah di OOS (rank=1, logit=-ln(2)).
    #    Pada (0,2) dan (1,3), kedua kolom identik secara multiset di IS & OOS -> rank=1.5 -> omega=0.5 -> logit=0.
    res = compute_pbo(blocks, n_blocks=4)
    assert res.n_combinations == 6
    assert res.n_blocks == 4
    assert res.n_configs == 2
    assert res.n_obs_used == 8

    expected_logits = np.array(
        [
            -math.log(2.0),  # IS=(0,1)
            0.0,  # IS=(0,2): OOS=(1,3) seri -> rank 1,5 -> omega 0,5 -> logit 0
            -math.log(2.0),  # IS=(0,3): col0 menang IS, kalah di OOS=(1,2)
            -math.log(2.0),  # IS=(1,2): col1 menang IS, kalah di OOS=(0,3)
            0.0,  # IS=(1,3): OOS=(0,2) seri -> logit 0
            -math.log(2.0),  # IS=(2,3)
        ]
    )
    np.testing.assert_allclose(res.logits, expected_logits, atol=1e-12)
    # Semua 6 kombinasi punya logit <= 0 -> PBO = 1,0.
    assert res.pbo == pytest.approx(1.0, abs=1e-12)
    # Saat Sharpe IS terbaik tinggi (split (0,1) dan (2,3)), Sharpe OOS-nya negatif besar -> slope < 0.
    assert res.degradation_slope < 0.0


def test_pbo_hand_calculated_s4_n3():
    # S=4 blok, 2 baris per blok (T=8), N=3 konfigurasi.
    # Col 2 unggul konsisten di semua blok; col 1 menengah; col 0 terburuk.
    # Maka di SEMUA 6 split: col 2 menang IS dan mendapat rank OOS = 3.
    # omega = 3 / (3 + 1) = 0,75 -> logit = ln(0,75 / 0,25) = ln(3) > 0 -> PBO = 0,0.
    returns = np.array(
        [
            [-0.05, 0.00, 0.05],
            [-0.03, 0.01, 0.07],
            [-0.04, 0.01, 0.06],
            [-0.06, 0.00, 0.04],
            [-0.05, 0.01, 0.05],
            [-0.02, 0.00, 0.08],
            [-0.04, 0.00, 0.06],
            [-0.06, 0.01, 0.05],
        ]
    )
    # Pastikan tiap blok punya Sharpe col 2 > col 1 > col 0 menurut stats.sharpe_ratio.
    assert sharpe_ratio(returns[:4, 2]) > sharpe_ratio(returns[:4, 1]) > sharpe_ratio(returns[:4, 0])

    res = compute_pbo(returns, n_blocks=4)
    assert res.n_combinations == 6
    np.testing.assert_allclose(res.logits, np.full(6, math.log(3.0)), atol=1e-12)
    assert res.pbo == pytest.approx(0.0, abs=1e-12)


def test_pbo_pure_random_noise_near_half():
    # Kolom acak murni tanpa keunggulan -> rata-rata PBO sekitar 0,5.
    rng = np.random.default_rng(2026)
    pbos = []
    for _ in range(15):
        mat = rng.normal(0.0, 0.01, size=(240, 10))
        pbos.append(compute_pbo(mat, n_blocks=8).pbo)
    mean_pbo = float(np.mean(pbos))
    # Toleransi jujur di sekitar 0,5 untuk 15 matriks acak independen.
    assert 0.35 <= mean_pbo <= 0.65


def test_pbo_one_superior_column_gives_low_pbo():
    rng = np.random.default_rng(7)
    mat = rng.normal(0.0, 0.01, size=(320, 8))
    # Kolom 3 punya keunggulan nyata dan stabil sepanjang waktu.
    mat[:, 3] = rng.normal(0.015, 0.01, size=320)

    res = compute_pbo(mat, n_blocks=8)
    assert res.n_combinations == 70
    assert res.pbo < 0.05
    assert float(np.mean(res.logits)) > 0.0


def test_pbo_identical_columns():
    rng = np.random.default_rng(99)
    col = rng.normal(0.001, 0.01, size=80)
    mat = np.column_stack([col, col, col, col])

    res = compute_pbo(mat, n_blocks=4)
    assert res.n_combinations == 6
    # Peringkat rata-rata = (4 + 1) / 2 = 2,5 -> omega = 0,5 -> semua logit = 0,0 -> PBO = 1,0.
    np.testing.assert_allclose(res.logits, np.zeros(6), atol=1e-15)
    assert res.pbo == pytest.approx(1.0, abs=1e-12)


def test_pbo_truncates_remainder_rows():
    rng = np.random.default_rng(11)
    mat = rng.normal(0.0, 0.01, size=(43, 4))
    res_full = compute_pbo(mat, n_blocks=4)
    res_trim = compute_pbo(mat[:40], n_blocks=4)
    assert res_full.n_obs_used == 40
    assert res_full.pbo == pytest.approx(res_trim.pbo, abs=1e-15)
    np.testing.assert_allclose(res_full.logits, res_trim.logits, atol=1e-15)


def test_pbo_rejects_invalid_inputs():
    rng = np.random.default_rng(5)
    good = rng.normal(0.0, 0.01, size=(40, 3))

    # N < 2
    with pytest.raises(ValueError, match="minimal 2"):
        compute_pbo(good[:, :1], n_blocks=4)
    # S ganjil
    with pytest.raises(ValueError, match="genap"):
        compute_pbo(good, n_blocks=5)
    # S < 2 atau bool
    with pytest.raises(ValueError):
        compute_pbo(good, n_blocks=1)
    with pytest.raises(ValueError):
        compute_pbo(good, n_blocks=True)
    # T tidak cukup
    with pytest.raises(ValueError, match="tidak cukup"):
        compute_pbo(good[:3], n_blocks=4)
    with pytest.raises(ValueError, match="tidak cukup"):
        compute_pbo(good[:2], n_blocks=2)
    # NaN / inf
    bad_nan = good.copy()
    bad_nan[5, 1] = math.nan
    with pytest.raises(ValueError, match="NaN"):
        compute_pbo(bad_nan, n_blocks=4)
    bad_inf = good.copy()
    bad_inf[2, 0] = math.inf
    with pytest.raises(ValueError, match="NaN"):
        compute_pbo(bad_inf, n_blocks=4)
    # Dimensi salah
    with pytest.raises(ValueError, match="2 dimensi"):
        compute_pbo(np.ones(20), n_blocks=4)
    # Kolom konstan (varians nol -> Sharpe nan)
    const = good.copy()
    const[:, 0] = 0.0
    with pytest.raises(ValueError, match="Sharpe"):
        compute_pbo(const, n_blocks=4)


def test_pbo_combination_limit_and_runtime():
    rng = np.random.default_rng(17)
    mat = rng.normal(0.0, 0.01, size=(120, 6))

    # S=18 -> C(18, 9) = 48.620 > batas bawaan 20.000 -> ditolak.
    with pytest.raises(ValueError, match="melebihi batas"):
        compute_pbo(mat, n_blocks=18)

    # Batas kustom 50 menolak S=8 (C(8, 4) = 70).
    with pytest.raises(ValueError, match="melebihi batas"):
        compute_pbo(mat, n_blocks=8, max_combinations=50)

    # S=12 -> C(12, 6) = 924 kombinasi harus selesai cepat (< 5 detik).
    t0 = time.perf_counter()
    res = compute_pbo(mat, n_blocks=12)
    elapsed = time.perf_counter() - t0
    assert res.n_combinations == 924
    assert elapsed < 5.0


def test_pbo_is_ties_invariant_to_column_permutation():
    # Regresi: matriks 8x3, S=4. Kolom 0 dan kolom 1 identik di blok 0 & 1 (seri sebagai juara IS
    # pada split IS=(0,1)), tetapi berbeda jauh di blok 2 & 3 (OOS=(2,3): col 1 menang, col 0 kalah).
    # Menukar urutan kolom tidak boleh mengubah PBO, logit, maupun degradation_slope.
    import itertools

    mat = np.array(
        [
            # Blok 0: col 0 == col 1 (kuat), col 2 lemah
            [0.05, 0.05, -0.02],
            [0.07, 0.07, -0.04],
            # Blok 1: col 0 == col 1 (kuat), col 2 lemah
            [0.04, 0.04, -0.03],
            [0.06, 0.06, -0.01],
            # Blok 2: col 0 jatuh, col 1 tetap kuat, col 2 menengah
            [-0.05, 0.06, 0.01],
            [-0.03, 0.08, 0.02],
            # Blok 3: col 0 jatuh, col 1 tetap kuat, col 2 menengah
            [-0.04, 0.05, 0.01],
            [-0.06, 0.07, 0.02],
        ]
    )
    base = compute_pbo(mat, n_blocks=4)
    # Pada split IS=(0,1), OOS=(2,3): col 0 & col 1 seri juara IS; OOS rank col 0 = 1, col 1 = 3
    # -> rata-rata rank = 2,0 -> omega = 2/4 = 0,5 -> logit = 0,0.
    assert base.logits[0] == pytest.approx(0.0, abs=1e-12)

    for perm in itertools.permutations([0, 1, 2]):
        res = compute_pbo(mat[:, list(perm)], n_blocks=4)
        assert res.pbo == pytest.approx(base.pbo, abs=1e-15)
        np.testing.assert_allclose(res.logits, base.logits, atol=1e-12)
        assert res.degradation_slope == pytest.approx(base.degradation_slope, abs=1e-12)
