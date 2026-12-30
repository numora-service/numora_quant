"""Tes untuk jarak Wasserstein-1 pada Volume Profile sesi (`wasserstein_profile.py`)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from scipy.stats import wasserstein_distance

from numora_quant._quant_core_calculation._2_strategy.methods.wasserstein_profile import (
    SessionProfile,
    distance_matrix,
    nearest_sessions,
    normalize_profile,
    novelty,
    profile_distance,
    session_profiles_from_candles,
)


def _point_mass(bins: int, idx: int) -> np.ndarray:
    p = np.zeros(bins, dtype=float)
    p[idx] = 1.0
    return p


def test_normalize_profile_hand_calculated():
    # Range [100, 200] dibagi 4 bin: [100,125), [125,150), [150,175), [175,200].
    # Volume per harga: 110->10, 120->30 (bin 0: 40); 140->20 (bin 1: 20);
    # 160->0 (bin 2: 0); 200->40 (bin 3: 40). Total = 100.
    prices = [110.0, 120.0, 140.0, 160.0, 200.0]
    volumes = [10.0, 30.0, 20.0, 0.0, 40.0]
    prof = normalize_profile(prices, volumes, low=100.0, high=200.0, bins=4)
    np.testing.assert_allclose(prof, [0.4, 0.2, 0.0, 0.4], atol=1e-12)
    assert math.isclose(float(prof.sum()), 1.0, abs_tol=1e-12)


def test_normalize_profile_invariant_to_level_range_and_volume():
    # Simulasi perbedaan tingkat harga, lebar range, dan besar volume (mis. hari kerja vs akhir pekan).
    base_prices = np.array([100.0, 115.0, 145.0, 170.0, 195.0, 200.0])
    base_vols = np.array([5.0, 25.0, 40.0, 15.0, 10.0, 5.0])
    p1 = normalize_profile(base_prices, base_vols, low=100.0, high=200.0, bins=10)

    # Geser harga +50.000, lebarkan range 3,5x, kalikan volume 12x.
    shifted_prices = 50_000.0 + (base_prices - 100.0) * 3.5
    scaled_vols = base_vols * 12.0
    p2 = normalize_profile(shifted_prices, scaled_vols, low=50_000.0, high=50_350.0, bins=10)

    np.testing.assert_allclose(p1, p2, atol=1e-12)
    assert profile_distance(p1, p2) == pytest.approx(0.0, abs=1e-12)


def test_normalize_profile_rejects_invalid_inputs():
    with pytest.raises(ValueError):
        normalize_profile([], [], low=0.0, high=1.0, bins=4)
    with pytest.raises(ValueError):
        normalize_profile([1.0, 2.0], [1.0], low=1.0, high=2.0, bins=4)
    with pytest.raises(ValueError):
        normalize_profile([1.0, 2.0], [1.0, -0.5], low=1.0, high=2.0, bins=4)
    with pytest.raises(ValueError):
        normalize_profile([1.0, 2.0], [0.0, 0.0], low=1.0, high=2.0, bins=4)
    with pytest.raises(ValueError):
        normalize_profile([1.0, 1.0], [1.0, 1.0], low=1.0, high=1.0, bins=4)
    with pytest.raises(ValueError):
        normalize_profile([1.0, 2.0], [1.0, 1.0], low=1.0, high=2.0, bins=1)
    with pytest.raises(ValueError):
        normalize_profile([1.0, 2.5], [1.0, 1.0], low=1.0, high=2.0, bins=4)
    with pytest.raises(ValueError):
        normalize_profile([1.0, math.nan], [1.0, 1.0], low=1.0, high=2.0, bins=4)


def test_profile_distance_hand_calculated_point_masses_and_shift():
    # Dua massa titik pada grid 10 bin: bin 1 (pusat 0,15) dan bin 4 (pusat 0,45) -> jarak = 3/10 = 0,3.
    p = _point_mass(10, 1)
    q = _point_mass(10, 4)
    assert profile_distance(p, q) == pytest.approx(0.3, abs=1e-12)

    # Geser seragam 2 bin ke kanan pada grid 10 bin -> jarak persis 2/10 = 0,2.
    a = np.array([0.2, 0.5, 0.3, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    b = np.array([0.0, 0.0, 0.2, 0.5, 0.3, 0.0, 0.0, 0.0, 0.0, 0.0])
    assert profile_distance(a, b) == pytest.approx(0.2, abs=1e-12)

    # Identik = 0.
    assert profile_distance(a, a) == pytest.approx(0.0, abs=1e-15)


def test_profile_distance_matches_scipy_and_metric_axioms():
    rng = np.random.default_rng(123)
    n_bins = 25
    centers = (np.arange(n_bins) + 0.5) / n_bins
    profiles = rng.dirichlet(np.ones(n_bins), size=12)

    for i in range(len(profiles)):
        assert profile_distance(profiles[i], profiles[i]) == pytest.approx(0.0, abs=1e-15)
        for j in range(len(profiles)):
            d_ij = profile_distance(profiles[i], profiles[j])
            d_ji = profile_distance(profiles[j], profiles[i])
            ref = float(wasserstein_distance(centers, centers, profiles[i], profiles[j]))
            assert d_ij == pytest.approx(ref, abs=1e-12)
            assert d_ij == pytest.approx(d_ji, abs=1e-15)

    # Ketaksamaan segitiga pada 30 tripel acak.
    for _ in range(30):
        i, j, k = rng.choice(len(profiles), size=3, replace=False)
        d_ik = profile_distance(profiles[i], profiles[k])
        d_ij = profile_distance(profiles[i], profiles[j])
        d_jk = profile_distance(profiles[j], profiles[k])
        assert d_ik <= d_ij + d_jk + 1e-12


def test_distance_matrix_matches_pairwise():
    profiles = np.array(
        [
            _point_mass(5, 0),
            _point_mass(5, 2),
            _point_mass(5, 4),
        ]
    )
    mat = distance_matrix(profiles)
    expected = np.array(
        [
            [0.0, 0.4, 0.8],
            [0.4, 0.0, 0.4],
            [0.8, 0.4, 0.0],
        ]
    )
    np.testing.assert_allclose(mat, expected, atol=1e-12)
    np.testing.assert_array_equal(np.diag(mat), np.zeros(3))


def test_nearest_sessions_ranking_and_causality():
    # Grid 10 bin. Target di bin 5.
    target = SessionProfile("2024-01-10", _point_mass(10, 5), 100.0, 200.0, 1000.0)
    past = [
        SessionProfile("2024-01-01", _point_mass(10, 0), 100.0, 200.0, 1000.0),  # jarak 0,5
        SessionProfile("2024-01-02", _point_mass(10, 4), 100.0, 200.0, 1000.0),  # jarak 0,1
        SessionProfile("2024-01-03", _point_mass(10, 7), 100.0, 200.0, 1000.0),  # jarak 0,2
    ]
    res_past_only = nearest_sessions(past, target, k=2)
    assert [m.date for m in res_past_only] == ["2024-01-02", "2024-01-03"]
    assert res_past_only[0].distance == pytest.approx(0.1, abs=1e-12)
    assert res_past_only[1].distance == pytest.approx(0.2, abs=1e-12)

    # Tambahkan sesi tepat di tanggal target dan masa depan dengan bentuk IDENTIK (jarak 0).
    # Kausalitas wajib membuang keduanya sehingga hasil sama persis.
    with_future = [
        *past,
        SessionProfile("2024-01-10", _point_mass(10, 5), 100.0, 200.0, 1000.0),
        SessionProfile("2024-01-11", _point_mass(10, 5), 100.0, 200.0, 1000.0),
    ]
    res_with_future = nearest_sessions(with_future, target, k=2)
    assert [m.date for m in res_with_future] == [m.date for m in res_past_only]
    assert [m.distance for m in res_with_future] == pytest.approx([m.distance for m in res_past_only], abs=1e-15)


def test_novelty_hand_calculated_and_causal():
    # Grid 4 bin, window = 2.
    # past[0] (hari 1): [1, 0, 0, 0]
    # past[1] (hari 2): [1, 0, 0, 0]
    # past[2] (hari 3): [0, 1, 0, 0] -> ref = [1, 0, 0, 0] -> dist = 1/4 = 0,25
    # past[3] (hari 4): [0, 0, 1, 0] -> ref = [0.5, 0.5, 0, 0], CDF_ref=[0.5, 1, 1, 1],
    #                                   CDF_3=[0, 0, 1, 1] -> |diff|=[0.5, 1, 0, 0] -> dist = 1.5/4 = 0,375
    # target  (hari 5): [0, 0, 0, 1] -> ref = mean(past[2], past[3]) = [0, 0.5, 0.5, 0],
    #                                   CDF_ref=[0, 0.5, 1, 1], CDF_t=[0, 0, 0, 1]
    #                                   -> |diff|=[0, 0.5, 1, 0] -> dist = 1.5/4 = 0,375
    # Riwayat novelty = [0.25, 0.375]. Keduanya <= 0.375 -> percentile = 2/2 = 1,0.
    past = [
        SessionProfile("2024-02-01", _point_mass(4, 0), 100.0, 200.0, 100.0),
        SessionProfile("2024-02-02", _point_mass(4, 0), 100.0, 200.0, 100.0),
        SessionProfile("2024-02-03", _point_mass(4, 1), 100.0, 200.0, 100.0),
        SessionProfile("2024-02-04", _point_mass(4, 2), 100.0, 200.0, 100.0),
    ]
    target = SessionProfile("2024-02-05", _point_mass(4, 3), 100.0, 200.0, 100.0)

    res = novelty(past, target, window=2)
    np.testing.assert_allclose(res.reference_profile, [0.0, 0.5, 0.5, 0.0], atol=1e-12)
    assert res.distance == pytest.approx(0.375, abs=1e-12)
    assert res.n_history == 2
    assert res.percentile == pytest.approx(1.0, abs=1e-12)

    # Uji target dengan jarak lebih kecil dari 0,375 tetapi > 0,25 -> percentile = 0,5.
    target_mid = SessionProfile("2024-02-05", np.array([0.0, 0.0, 0.2, 0.8]), 100.0, 200.0, 100.0)
    # CDF_ref=[0, 0.5, 1, 1], CDF_mid=[0, 0, 0.2, 1] -> |diff|=[0, 0.5, 0.8, 0] -> dist = 1.3/4 = 0,325.
    res_mid = novelty(past, target_mid, window=2)
    assert res_mid.distance == pytest.approx(0.325, abs=1e-12)
    assert res_mid.percentile == pytest.approx(0.5, abs=1e-12)

    # Uji kausalitas: tambah sesi pada tanggal target dan masa depan tidak mengubah hasil sedikit pun.
    with_future = [
        *past,
        SessionProfile("2024-02-05", _point_mass(4, 0), 100.0, 200.0, 100.0),
        SessionProfile("2024-02-06", _point_mass(4, 3), 100.0, 200.0, 100.0),
    ]
    res_future = novelty(with_future, target_mid, window=2)
    assert res_future.distance == pytest.approx(res_mid.distance, abs=1e-15)
    assert res_future.percentile == pytest.approx(res_mid.percentile, abs=1e-15)
    assert res_future.n_history == res_mid.n_history
    np.testing.assert_allclose(res_future.reference_profile, res_mid.reference_profile, atol=1e-15)

    # Saat jumlah sesi lampau tepat sama dengan window, belum ada riwayat novelty -> percentile = nan.
    res_min = novelty(past[:2], SessionProfile("2024-02-03", _point_mass(4, 1), 100.0, 200.0, 100.0), window=2)
    assert res_min.n_history == 0
    assert math.isnan(res_min.percentile)


def test_session_profiles_from_candles_hand_calculated_and_utc_boundary():
    # Satu sesi UTC (2024-03-01):
    # Candle 1: [100, 150], vol=50 -> bin [100,125] dapat 25, bin [125,150] dapat 25.
    # Candle 2: [150, 200], vol=150 -> bin [150,175] dapat 75, bin [175,200] dapat 75.
    # Candle 3 (datar): [100, 100], vol=0 -> tidak menambah apa-apa.
    # Total = 200 -> [0.125, 0.125, 0.375, 0.375].
    t0 = int(pd.Timestamp("2024-03-01T00:00:00Z").value // 10**6)
    df = pd.DataFrame(
        {
            "open_time": [t0, t0 + 60_000, t0 + 120_000],
            "low": [100.0, 150.0, 100.0],
            "high": [150.0, 200.0, 100.0],
            "volume": [50.0, 150.0, 0.0],
        }
    )
    sessions = session_profiles_from_candles(df, bins=4)
    assert len(sessions) == 1
    assert sessions[0].date == "2024-03-01"
    assert sessions[0].low == 100.0
    assert sessions[0].high == 200.0
    assert sessions[0].total_volume == 200.0
    np.testing.assert_allclose(sessions[0].profile, [0.125, 0.125, 0.375, 0.375], atol=1e-12)

    # Uji batas sesi 08.00 WITA = 00.00 UTC memakai kolom datetime sadar zona Asia/Makassar.
    df_wita = pd.DataFrame(
        {
            "datetime": pd.to_datetime(
                [
                    "2024-03-02 07:58:00+08:00",  # 2024-03-01 23:58 UTC -> sesi 2024-03-01
                    "2024-03-02 07:59:00+08:00",  # 2024-03-01 23:59 UTC -> sesi 2024-03-01
                    "2024-03-02 08:00:00+08:00",  # 2024-03-02 00:00 UTC -> sesi 2024-03-02
                    "2024-03-02 08:01:00+08:00",  # 2024-03-02 00:01 UTC -> sesi 2024-03-02
                ]
            ),
            "low": [100.0, 150.0, 200.0, 250.0],
            "high": [150.0, 200.0, 250.0, 300.0],
            "volume": [10.0, 10.0, 30.0, 10.0],
        }
    )
    sessions_wita = session_profiles_from_candles(df_wita, bins=2)
    assert [s.date for s in sessions_wita] == ["2024-03-01", "2024-03-02"]
    np.testing.assert_allclose(sessions_wita[0].profile, [0.5, 0.5], atol=1e-12)
    np.testing.assert_allclose(sessions_wita[1].profile, [0.75, 0.25], atol=1e-12)


def test_novelty_alternating_equal_distances_percentile_is_one():
    # Regresi: 24 sesi bergantian pA/pB dengan window=2 menghasilkan 22 jarak riwayat yang secara
    # matematis sama persis dengan target_dist. Persentil wajib 1,0 (bukan turun karena galat ±1e-16).
    p_a = np.array([0.3, 0.7, 0.0, 0.0, 0.0])
    p_b = np.array([0.0, 0.0, 0.1, 0.6, 0.3])
    start = pd.Timestamp("2024-01-01", tz="UTC")
    history = [
        SessionProfile(
            (start + pd.Timedelta(days=i)).strftime("%Y-%m-%d"),
            p_a if i % 2 == 0 else p_b,
            100.0,
            200.0,
            1000.0,
        )
        for i in range(24)
    ]
    target = SessionProfile("2024-01-25", p_a, 100.0, 200.0, 1000.0)

    res = novelty(history, target, window=2)
    assert res.n_history == 22
    assert res.percentile == pytest.approx(1.0, abs=1e-12)


def test_session_profiles_from_candles_rejects_nan_nat_timestamps():
    t0 = int(pd.Timestamp("2024-03-01T00:00:00Z").value // 10**6)
    df_nan_ot = pd.DataFrame(
        {
            "open_time": [float(t0), math.nan],
            "low": [100.0, 150.0],
            "high": [150.0, 200.0],
            "volume": [10.0, 10.0],
        }
    )
    with pytest.raises(ValueError, match="open_time"):
        session_profiles_from_candles(df_nan_ot, bins=4)

    df_inf_ot = pd.DataFrame(
        {
            "open_time": [float(t0), math.inf],
            "low": [100.0, 150.0],
            "high": [150.0, 200.0],
            "volume": [10.0, 10.0],
        }
    )
    with pytest.raises(ValueError, match="open_time"):
        session_profiles_from_candles(df_inf_ot, bins=4)

    df_nat_dt = pd.DataFrame(
        {
            "datetime": [pd.Timestamp("2024-03-01T00:00:00Z"), pd.NaT],
            "low": [100.0, 150.0],
            "high": [150.0, 200.0],
            "volume": [10.0, 10.0],
        }
    )
    with pytest.raises(ValueError, match="datetime"):
        session_profiles_from_candles(df_nat_dt, bins=4)
