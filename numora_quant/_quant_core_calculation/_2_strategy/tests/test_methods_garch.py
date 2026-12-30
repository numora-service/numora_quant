"""GARCH(1,1) di Method Library: pemulihan parameter, kausalitas, forecast, filter, kendala, input buruk."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._2_strategy.methods.garch import (
    GarchFit,
    fit_garch,
    garch_filter,
    garch_forecast,
    walk_forward_garch,
)


def simulate_garch(n: int, omega: float, alpha: float, beta: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    z = rng.standard_normal(n)
    r = np.empty(n)
    h = omega / (1.0 - alpha - beta)
    for t in range(n):
        r[t] = math.sqrt(h) * z[t]
        h = omega + alpha * r[t] ** 2 + beta * h
    return r


# Skala mirip return harian kripto: omega 1e-5, volatilitas jangka panjang sekitar 2,2 persen.
TRUE = {"omega": 1e-5, "alpha": 0.08, "beta": 0.90}


@pytest.fixture(scope="module")
def sim_returns() -> np.ndarray:
    return simulate_garch(6000, TRUE["omega"], TRUE["alpha"], TRUE["beta"], seed=7)


@pytest.fixture(scope="module")
def sim_fit(sim_returns) -> GarchFit:
    return fit_garch(sim_returns)


# (a) parameter terpulihkan
def test_recovers_parameters(sim_fit):
    assert sim_fit.converged
    assert sim_fit.n == 6000
    assert abs(sim_fit.alpha - TRUE["alpha"]) < 0.025
    assert abs(sim_fit.beta - TRUE["beta"]) < 0.03
    true_lr = TRUE["omega"] / (1 - TRUE["alpha"] - TRUE["beta"])
    assert abs(sim_fit.long_run_variance / true_lr - 1.0) < 0.25
    assert math.isfinite(sim_fit.loglik)


def test_deterministic(sim_returns, sim_fit):
    again = fit_garch(sim_returns)
    assert again == sim_fit


# (b) kausalitas walk-forward
@pytest.fixture(scope="module")
def wf_setup():
    r = simulate_garch(700, 2e-5, 0.1, 0.85, seed=3)
    idx = pd.date_range("2024-01-01", periods=r.size, freq="D", tz="UTC")
    s = pd.Series(r, index=idx)
    full = walk_forward_garch(s, train=300, refit_every=25, min_obs=250)
    return s, full


def test_walk_forward_shape_and_nan(wf_setup):
    s, full = wf_setup
    assert full.index.equals(s.index)
    assert full.iloc[:299].isna().all()
    assert full.iloc[299:].notna().all()
    assert (full.iloc[299:] > 0).all()


@pytest.mark.parametrize("cut", [299, 300, 323, 324, 325, 326, 400, 548, 549, 550, 699])
def test_walk_forward_causal_truncate_and_alter(wf_setup, cut):
    s, full = wf_setup
    # Potong sesudah baris cut.
    trunc = walk_forward_garch(s.iloc[: cut + 1], train=300, refit_every=25, min_obs=250)
    np.testing.assert_array_equal(trunc.to_numpy(), full.iloc[: cut + 1].to_numpy())
    # Ubah data sesudah baris cut (gerak besar), hasil sampai baris cut tidak berubah.
    if cut + 1 < s.size:
        altered = s.copy()
        altered.iloc[cut + 1 :] = altered.iloc[cut + 1 :] * 5.0 + 0.01
        alt = walk_forward_garch(altered, train=300, refit_every=25, min_obs=250)
        np.testing.assert_array_equal(alt.iloc[: cut + 1].to_numpy(), full.iloc[: cut + 1].to_numpy())


def test_walk_forward_matches_manual_rows(wf_setup):
    s, full = wf_setup
    r = s.to_numpy()
    # Baris 299 = refit pertama; baris 310 masih memakai parameter yang sama.
    fit = fit_garch(r[0:300])
    for i in (299, 310):
        expected = garch_forecast(r[0 : i + 1], fit, 1)[0]
        assert full.iloc[i] == pytest.approx(expected, rel=1e-10)
    # Baris 324 = refit kedua pada jendela 25..324.
    fit2 = fit_garch(r[25:325])
    expected2 = garch_forecast(r[25:325], fit2, 1)[0]
    assert full.iloc[324] == pytest.approx(expected2, rel=1e-10)


def test_walk_forward_leading_nan_skipped(wf_setup):
    s, full = wf_setup
    padded = pd.concat([pd.Series([np.nan, np.nan], index=pd.RangeIndex(2)), pd.Series(s.to_numpy()[:400])])
    padded.index = pd.RangeIndex(padded.size)
    out = walk_forward_garch(padded, train=300, refit_every=25, min_obs=250)
    assert out.iloc[:301].isna().all()
    np.testing.assert_array_equal(out.iloc[2:].to_numpy(), full.iloc[:400].to_numpy())


def test_walk_forward_rejects_middle_nan(wf_setup):
    s, _ = wf_setup
    bad = s.copy()
    bad.iloc[350] = np.nan
    with pytest.raises(ValueError, match="tengah"):
        walk_forward_garch(bad, train=300, refit_every=25, min_obs=250)
    bad.iloc[350] = np.inf
    with pytest.raises(ValueError, match="tengah"):
        walk_forward_garch(bad, train=300, refit_every=25, min_obs=250)


def test_walk_forward_short_series_all_nan():
    s = pd.Series(simulate_garch(200, 2e-5, 0.1, 0.85, seed=1))
    out = walk_forward_garch(s, train=300, refit_every=25, min_obs=250)
    assert out.isna().all()


# (c) forecast
def test_forecast_formula_and_long_run():
    fit = GarchFit(omega=2e-5, alpha=0.1, beta=0.85, loglik=0.0, n=0, converged=True)
    r = np.array([0.01, -0.03, 0.02, 0.05])
    h = garch_filter(r, fit)
    h1_hand = 2e-5 + 0.1 * 0.05**2 + 0.85 * h[-1]
    fc = garch_forecast(r, fit, horizon=500)
    assert fc[0] == pytest.approx(h1_hand, rel=1e-12)
    lr = fit.long_run_variance
    assert fc[1] == pytest.approx(lr + 0.95 * (h1_hand - lr), rel=1e-12)
    assert fc[-1] == pytest.approx(lr, rel=1e-9)
    # Bergerak monoton menuju long-run variance.
    gaps = np.abs(fc - lr)
    assert np.all(np.diff(gaps) <= 0)
    assert garch_forecast(r, fit, 1).shape == (1,)


# (d) filter hitungan tangan
def test_filter_hand_computation():
    fit = GarchFit(omega=1e-5, alpha=0.1, beta=0.8, loglik=0.0, n=0, converged=True)
    r = np.array([0.02, -0.01, 0.03, 0.0])
    lr = 1e-5 / 0.1
    h0 = lr
    h1 = 1e-5 + 0.1 * 0.02**2 + 0.8 * h0
    h2 = 1e-5 + 0.1 * 0.01**2 + 0.8 * h1
    h3 = 1e-5 + 0.1 * 0.03**2 + 0.8 * h2
    np.testing.assert_allclose(garch_filter(r, fit), [h0, h1, h2, h3], rtol=1e-12)
    # initial_variance eksplisit.
    h = garch_filter(r, fit, initial_variance=4e-4)
    assert h[0] == 4e-4
    assert h[1] == pytest.approx(1e-5 + 0.1 * 0.02**2 + 0.8 * 4e-4, rel=1e-12)
    # h[t] tidak bergantung pada return ke-t atau sesudahnya.
    r2 = r.copy()
    r2[2:] = 9.0
    np.testing.assert_array_equal(garch_filter(r2, fit)[:3], garch_filter(r, fit)[:3])


# (e) kendala pada data acak
@pytest.mark.parametrize("seed", [0, 1, 2, 3, 4])
def test_constraints_random_data(seed):
    rng = np.random.default_rng(seed)
    # Campuran: normal biasa (tanpa efek GARCH) dan ekor tebal.
    r = 0.02 * rng.standard_normal(800) if seed % 2 == 0 else 0.03 * rng.standard_t(3, 800)
    fit = fit_garch(r)
    assert fit.omega > 0
    assert fit.alpha >= 0
    assert fit.beta >= 0
    assert fit.alpha + fit.beta < 1
    assert math.isfinite(fit.long_run_variance) and fit.long_run_variance > 0


# (f) input buruk
def test_bad_inputs_rejected():
    good = simulate_garch(300, 2e-5, 0.1, 0.85, seed=5)
    with pytest.raises(ValueError, match="terlalu sedikit"):
        fit_garch(good[:100])
    with_nan = good.copy()
    with_nan[10] = np.nan
    with pytest.raises(ValueError, match="NaN"):
        fit_garch(with_nan)
    with_inf = good.copy()
    with_inf[10] = np.inf
    with pytest.raises(ValueError, match="inf"):
        fit_garch(with_inf)
    with pytest.raises(ValueError, match="nol"):
        fit_garch(np.zeros(300))
    with pytest.raises(ValueError, match="1 dimensi"):
        fit_garch(good.reshape(-1, 3))
    fit = GarchFit(omega=1e-5, alpha=0.1, beta=0.8, loglik=0.0, n=0, converged=True)
    with pytest.raises(ValueError, match="horizon"):
        garch_forecast(good, fit, 0)
    with pytest.raises(ValueError, match="kosong"):
        garch_forecast(np.array([]), fit, 1)
    with pytest.raises(ValueError, match="initial_variance"):
        garch_filter(good, fit, initial_variance=0.0)
    with pytest.raises(ValueError, match="Series"):
        walk_forward_garch(good, train=300, min_obs=250)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="min_obs"):
        walk_forward_garch(pd.Series(good), train=100)
    with pytest.raises(ValueError, match="refit_every"):
        walk_forward_garch(pd.Series(good), train=300, refit_every=0)


# (g) skala
def test_scale_invariance(sim_returns, sim_fit):
    fit100 = fit_garch(sim_returns * 100.0)
    assert fit100.alpha == pytest.approx(sim_fit.alpha, abs=1e-6)
    assert fit100.beta == pytest.approx(sim_fit.beta, abs=1e-6)
    assert fit100.omega == pytest.approx(sim_fit.omega * 1e4, rel=1e-4)
    # loglik bergeser tepat -n*log(100) karena perubahan satuan.
    assert fit100.loglik == pytest.approx(sim_fit.loglik - sim_fit.n * math.log(100.0), rel=1e-6)
    tiny = fit_garch(sim_returns * 0.01)
    assert tiny.converged
    assert tiny.alpha == pytest.approx(sim_fit.alpha, abs=1e-6)
    assert tiny.omega == pytest.approx(sim_fit.omega * 1e-4, rel=1e-4)


def test_walk_forward_leading_inf_rejected_and_all_nan():
    s = pd.Series([np.inf, np.nan, 0.01, 0.02])
    with pytest.raises(ValueError, match="inf"):
        walk_forward_garch(s, train=300, min_obs=250)
    out = walk_forward_garch(pd.Series([np.nan] * 5), train=300, min_obs=250)
    assert out.isna().all() and out.size == 5
