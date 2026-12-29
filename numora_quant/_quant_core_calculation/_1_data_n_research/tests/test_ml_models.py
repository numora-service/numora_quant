"""Tes M5: pembanding, uji beda model, conformal, HMM, tabel session, penilaian, dan perintahnya."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sps

from numora_quant._quant_core_calculation._1_data_n_research.analytics import volatility as vol
from numora_quant._quant_core_calculation._1_data_n_research.analytics.ml import (
    GaussianHMM,
    conformal_upper,
    coverage,
    daily_sessions,
    diebold_mariano,
    ewma_forecast,
    har_forecast,
    mean_abs_miss_pp,
    naive_forecast,
    pinball_loss,
    r2_score,
    regime_walk_forward,
    walk_forward_ols,
    weekday_mean_forecast,
)
from numora_quant._quant_core_calculation._1_data_n_research.analytics.ml import cli as ml_cli
from numora_quant._quant_core_calculation._1_data_n_research.analytics.ml import evaluate as ev
from numora_quant._quant_core_calculation._1_data_n_research.analytics.ml.baselines import (
    harx_columns,
    next_log_range,
)
from numora_quant._quant_core_calculation._1_data_n_research.analytics.ml.hmm import weekday_normalized
from numora_quant._quant_core_calculation._1_data_n_research.analytics.ml.report import format_eval_report
from numora_quant._quant_core_calculation._1_data_n_research.analytics.ml.sessions import DAY_MS
from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import rows_to_frame, write_klines
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import HoldoutError
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tests._helpers import (
    MINUTE,
    random_bars,
    raw_klines,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tracker import (
    KIND_HOLDOUT_OPEN,
    KIND_MODEL_EVAL,
    TestTracker,
)

from .test_volatility import make_days

NOW = datetime(2026, 12, 29, 10, 0, tzinfo=UTC)
SETTINGS = ev.EvalSettings(eval_from="2024-03-01", calib_year_from=2023, train_days=400, weeks=26)
CUT_DATE = "2024-03-15"


@pytest.fixture(scope="module")
def days():
    """1.100 session buatan, 1 Jan 2022 sampai 4 Jan 2025 (di luar holdout)."""
    return make_days(1100, seed=1)


def shaken(days: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Salinan `days` yang semua session SETELAH titik potong diubah. Mengembalikan juga nomor baris potong."""
    cut = int(np.flatnonzero(days["date"] == CUT_DATE)[0])
    other = days.copy()
    for column in ("lr", "le", "lrv", "ret", "rv", "bv", "rv_down", "volume", "up", "down", "high", "low"):
        other.loc[cut + 1 :, column] = other.loc[cut + 1 :, column] * 1.7
    return other, cut


def same(a, b) -> bool:
    return bool(np.allclose(np.asarray(a, dtype=float), np.asarray(b, dtype=float), equal_nan=True, rtol=0, atol=1e-12))


# ----------------------------------------------------------------------------- pembanding
def test_naive_is_todays_range_and_ewma_matches_hand_calculation():
    frame = pd.DataFrame({"lr": [1.0, 2.0, np.nan, 4.0]})
    assert same(naive_forecast(frame), [1.0, 2.0, np.nan, 4.0])
    # 0,8*1 + 0,2*2 = 1,2; tanggal bolong membawa nilai terakhir; lalu 0,8*1,2 + 0,2*4 = 1,76
    assert same(ewma_forecast(frame, lam=0.8), [1.0, 1.2, 1.2, 1.76])
    assert same(ewma_forecast(pd.DataFrame({"lr": [np.nan, 3.0]})), [np.nan, 3.0])
    with pytest.raises(ValueError):
        ewma_forecast(frame, lam=1.0)


def test_weekday_mean_is_the_apps_no_ml_forecast(days):
    assert same(weekday_mean_forecast(days, 26), vol.usual_range(days, 26))


def test_walk_forward_ols_reproduces_the_apps_harx(days):
    """Loop latih ulang bulanan harus sama persis dengan HAR-X yang dipakai tab Machine Learning."""
    features = vol.features(days)
    mine = walk_forward_ols(
        days, features[harx_columns(features)], next_log_range(days), year_from=2023, train_days=400
    )
    app = vol.predict(days, 2023, 0.5, 0.9, 400, 26, vol.quantile_engine())[vol.HARX]
    assert mine.notna().sum() > 700
    assert same(mine, app)


def test_walk_forward_ols_skips_months_without_enough_history(days):
    out = har_forecast(days, year_from=2022, train_days=400)
    first = int(np.flatnonzero(out.notna())[0])
    # 30 hari pertama belum punya r30 yang cukup, lalu butuh 300 baris yang hasilnya sudah diketahui
    assert first >= vol.MIN_TRAIN + 20
    assert out.iloc[first:].notna().all()


@pytest.mark.parametrize(
    "forecast",
    [
        naive_forecast,
        lambda d: weekday_mean_forecast(d, 26),
        ewma_forecast,
        lambda d: har_forecast(d, year_from=2023, train_days=400),
    ],
    ids=["naif", "nama hari", "ewma", "har"],
)
def test_benchmarks_do_not_use_the_future(days, forecast):
    other, cut = shaken(days)
    before, after = forecast(days), forecast(other)
    assert same(before.iloc[: cut + 1], after.iloc[: cut + 1])
    assert not same(before.iloc[cut + 1 :], after.iloc[cut + 1 :])  # tes ini memang bisa gagal


def test_walk_forward_ols_does_not_train_on_the_row_before_month_start():
    """Baris terakhir sebelum awal bulan: hasilnya belum diketahui saat awal bulan, jadi tidak boleh dilatih."""
    n = 400
    frame = pd.DataFrame({"date": pd.date_range("2023-01-01", periods=n)})
    x = pd.DataFrame({"x": np.linspace(0.0, 1.0, n)})
    target = 2.0 * x["x"].to_numpy() + 1.0
    first = int(np.flatnonzero(frame["date"] == "2024-01-01")[0])
    clean = walk_forward_ols(frame, x, target, year_from=2024, train_days=10_000, min_train=50)
    poisoned = target.copy()
    poisoned[first - 1] = 1e6  # hasil session 1 Jan, baru diketahui saat 1 Jan tutup
    again = walk_forward_ols(frame, x, poisoned, year_from=2024, train_days=10_000, min_train=50)
    january = slice(first, first + 31)
    assert same(clean.iloc[january], target[january])
    assert same(again.iloc[january], clean.iloc[january])
    assert not same(again.iloc[first + 31 :], clean.iloc[first + 31 :])  # Februari sudah boleh memakainya


def test_walk_forward_ols_limits_training_to_train_days():
    n = 800
    frame = pd.DataFrame({"date": pd.date_range("2022-01-01", periods=n)})
    x = pd.DataFrame({"x": np.linspace(0.0, 1.0, n)})
    target = np.where(np.arange(n) < 300, 50.0, 2.0 * x["x"].to_numpy())  # 300 baris tertua menyesatkan
    short = walk_forward_ols(frame, x, target, year_from=2024, train_days=350, min_train=100)
    long = walk_forward_ols(frame, x, target, year_from=2024, train_days=10_000, min_train=100)
    rows = short.notna().to_numpy()
    assert same(short[rows], target[rows])
    assert np.abs(long[rows] - target[rows]).max() > 1.0


# ----------------------------------------------------------------------------- ukuran ketepatan
def test_accuracy_measures_on_known_cases():
    actual = np.array([1.0, 2.0, 3.0, 4.0])
    assert r2_score(actual, actual) == pytest.approx(1.0)
    assert r2_score(actual, np.full(4, actual.mean())) == pytest.approx(0.0)
    assert r2_score(actual, actual[::-1]) < 0
    assert math.isnan(r2_score(actual[:2], actual[:2]))
    assert r2_score(np.r_[actual, np.nan], np.r_[actual, 9.0]) == pytest.approx(1.0)  # pasangan kosong dibuang
    # range 2% ditebak 3%: meleset 1 poin persen
    assert mean_abs_miss_pp(np.log([0.02]), np.log([0.03])) == pytest.approx(1.0)
    assert coverage(np.array([1.0, 2.0, 3.0, 4.0]), np.array([2.0, 2.0, 2.0, 2.0])) == pytest.approx(0.5)
    # kuantil 0,9: tebakan terlalu rendah dihukum 0,9 per satuan, terlalu tinggi 0,1 per satuan
    assert pinball_loss(np.array([2.0]), np.array([1.0]), 0.9) == pytest.approx(0.9)
    assert pinball_loss(np.array([1.0]), np.array([2.0]), 0.9) == pytest.approx(0.1)
    with pytest.raises(ValueError):
        pinball_loss(actual, actual, 1.0)
    with pytest.raises(ValueError):
        r2_score(actual, actual[:3])


def test_diebold_mariano_without_lag_equals_paired_t_test():
    rng = np.random.default_rng(3)
    loss_a, loss_b = rng.gamma(2.0, 1.0, 200), rng.gamma(2.0, 1.15, 200)
    mine = diebold_mariano(loss_a, loss_b, lag=0)
    reference = sps.ttest_1samp(loss_b - loss_a, 0.0, alternative="greater")
    assert mine.statistic == pytest.approx(reference.statistic)
    assert mine.p_value == pytest.approx(reference.pvalue)
    assert mine.n == 200 and mine.lag == 0
    assert mine.mean_diff == pytest.approx(float((loss_b - loss_a).mean()))


def test_diebold_mariano_direction_and_edge_cases():
    rng = np.random.default_rng(4)
    base = rng.gamma(2.0, 1.0, 400)
    better = diebold_mariano(base, base + 0.3 + rng.normal(0, 0.2, 400))
    assert better.statistic > 0 and better.p_value < 1e-6 and better.lag == 7  # 400^(1/3) = 7,37
    worse = diebold_mariano(base + 0.3 + rng.normal(0, 0.2, 400), base)
    assert worse.statistic < 0 and worse.p_value > 0.999
    other = rng.gamma(2.0, 1.0, 400)
    forward, backward = diebold_mariano(base, other), diebold_mariano(other, base)
    assert forward.p_value + backward.p_value == pytest.approx(1.0)
    assert math.isnan(diebold_mariano(base, base).p_value)  # selisih selalu nol: tidak bisa diuji
    assert math.isnan(diebold_mariano(base[:9], other[:9]).p_value)  # terlalu sedikit
    with pytest.raises(ValueError):
        diebold_mariano(base, other, lag=400)


def test_diebold_mariano_is_more_careful_when_errors_are_autocorrelated():
    """Selisih yang berurutan saling terkait: tanpa koreksi lag, uji terlalu yakin."""
    rng = np.random.default_rng(5)
    diff = np.zeros(500)
    for i in range(1, 500):
        diff[i] = 0.9 * diff[i - 1] + rng.normal(0, 1.0)
    diff += 0.6
    naive, corrected = diebold_mariano(np.zeros(500), diff, lag=0), diebold_mariano(np.zeros(500), diff)
    assert abs(corrected.statistic) < abs(naive.statistic) / 2


# ----------------------------------------------------------------------------- conformal
def test_conformal_repairs_a_bound_that_is_too_low():
    rng = np.random.default_rng(6)
    actual = rng.normal(0.0, 1.0, 3000)
    bound = np.full(3000, 0.5)  # hanya memuat sekitar 69%, padahal janjinya 90%
    fixed = conformal_upper(bound, actual, level=0.9, window=250, min_scores=100)
    ready = fixed["calibrated"].to_numpy()
    assert coverage(actual[ready], bound[ready]) < 0.72
    assert abs(coverage(actual[ready], fixed["bound"].to_numpy()[ready]) - 0.9) < 0.02
    assert not ready[:100].any() and ready[100:].all()
    assert (fixed["correction"].to_numpy()[:100] == 0).all()
    assert fixed["n_scores"].iloc[100] == 100 and fixed["n_scores"].iloc[-1] == 250


def test_conformal_lowers_a_bound_that_is_too_high():
    rng = np.random.default_rng(7)
    actual = rng.normal(0.0, 1.0, 3000)
    fixed = conformal_upper(np.full(3000, 3.0), actual, level=0.5, window=500, min_scores=100)
    ready = fixed["calibrated"].to_numpy()
    assert (fixed["correction"].to_numpy()[ready] < 0).all()
    assert abs(coverage(actual[ready], fixed["bound"].to_numpy()[ready]) - 0.5) < 0.03


def test_conformal_row_uses_only_earlier_outcomes():
    rng = np.random.default_rng(8)
    actual, bound = rng.normal(0.0, 1.0, 600), np.zeros(600)
    base = conformal_upper(bound, actual, level=0.9, window=None, min_scores=50)
    changed = actual.copy()
    changed[300:] += 100.0  # hasil baris 300 baru diketahui setelah batas baris 300 dibuat
    again = conformal_upper(bound, changed, level=0.9, window=None, min_scores=50)
    assert same(base["bound"].iloc[:301], again["bound"].iloc[:301])
    assert again["bound"].iloc[301] > base["bound"].iloc[301] or again["bound"].iloc[310] > base["bound"].iloc[310]
    assert not same(base["bound"].iloc[301:], again["bound"].iloc[301:])


def test_conformal_quantile_rank_window_and_gaps():
    actual = np.r_[np.arange(1.0, 11.0), 0.0]  # selisih 1..10, lalu satu baris yang dikoreksi
    fixed = conformal_upper(np.zeros(11), actual, level=0.8, window=None, min_scores=10)
    assert fixed["correction"].iloc[10] == 9.0  # ceil(11 * 0,8) = 9, nilai terkecil ke-9
    assert conformal_upper(np.zeros(11), actual, level=0.95, window=None, min_scores=10)["correction"].iloc[10] == 10.0
    short = conformal_upper(np.zeros(11), actual, level=0.8, window=5, min_scores=5)
    assert short["correction"].iloc[10] == 10.0  # hanya 6..10; ceil(6 * 0,8) = 5
    holes = conformal_upper(np.zeros(4), np.array([1.0, np.nan, 2.0, 0.0]), level=0.5, window=None, min_scores=2)
    assert list(holes["n_scores"]) == [0, 1, 1, 2] and holes["correction"].iloc[3] == 2.0
    series = pd.Series(np.zeros(3), index=[7, 8, 9])
    assert list(conformal_upper(series, np.zeros(3), level=0.5).index) == [7, 8, 9]
    for bad in ({"level": 1.0}, {"level": 0.5, "window": 0}, {"level": 0.5, "min_scores": 0}):
        with pytest.raises(ValueError):
            conformal_upper(np.zeros(3), np.zeros(3), **bad)
    with pytest.raises(ValueError):
        conformal_upper(np.zeros(3), np.zeros(4), level=0.5)


# ----------------------------------------------------------------------------- HMM
def regime_series(n: int = 3000, seed: int = 9) -> tuple[np.ndarray, np.ndarray]:
    """Deret buatan dua keadaan: tenang (rata-rata -0,5) dan ramai (+0,8), masing-masing cenderung bertahan."""
    rng = np.random.default_rng(seed)
    stay = (0.95, 0.90)
    state = np.zeros(n, dtype=int)
    for i in range(1, n):
        state[i] = state[i - 1] if rng.random() < stay[state[i - 1]] else 1 - state[i - 1]
    x = np.where(state == 0, rng.normal(-0.5, 0.3, n), rng.normal(0.8, 0.5, n))
    return x, state


def test_hmm_recovers_known_parameters_and_states():
    x, state = regime_series()
    model = GaussianHMM(2).fit(x)
    assert model.means == pytest.approx([-0.5, 0.8], abs=0.06)
    assert np.sqrt(model.variances) == pytest.approx([0.3, 0.5], abs=0.05)
    assert np.diag(model.transition) == pytest.approx([0.95, 0.90], abs=0.03)
    assert model.transition.sum(axis=1) == pytest.approx([1.0, 1.0])
    assert (model.filter(x).argmax(axis=1) == state).mean() > 0.93
    assert model.expected_duration() == pytest.approx(1.0 / (1.0 - np.diag(model.transition)))
    assert model.expected_duration()[0] > model.expected_duration()[1]  # tenang bertahan lebih lama
    assert model.iterations < 100 and math.isfinite(model.log_likelihood)


def test_hmm_states_are_ordered_calm_first_whatever_the_input_order():
    x, _ = regime_series()
    for series in (x, -x, x[::-1]):
        model = GaussianHMM(2).fit(series)
        assert model.means[0] < model.means[1]
    three = GaussianHMM(3).fit(x)
    assert list(three.means) == sorted(three.means)
    # mulai dari parameter yang sengaja terbalik (ramai dulu): hasilnya tetap tenang dulu, peluang ikut pindah
    swapped = GaussianHMM(2)
    swapped.means, swapped.variances = np.array([0.8, -0.5]), np.array([0.25, 0.09])
    swapped.transition, swapped.fitted = np.array([[0.90, 0.10], [0.05, 0.95]]), True
    swapped.fit(x, warm_start=True)
    assert swapped.means == pytest.approx([-0.5, 0.8], abs=0.06)
    assert np.diag(swapped.transition) == pytest.approx([0.95, 0.90], abs=0.03)


def test_hmm_filter_uses_only_the_past_and_predict_next_is_one_step_ahead():
    x, _ = regime_series(1500)
    model = GaussianHMM(2).fit(x)
    changed = x.copy()
    changed[800:] = 5.0
    assert same(model.filter(x)[:800], model.filter(changed)[:800])
    assert not same(model.filter(x)[800:], model.filter(changed)[800:])
    assert same(model.predict_next(x), model.filter(x) @ model.transition)
    assert same(model.filter(x).sum(axis=1), np.ones(1500))
    assert model.filter(np.array([])).shape == (0, 2)


def test_hmm_treats_missing_days_as_no_observation():
    x, _ = regime_series(1500)
    model = GaussianHMM(2).fit(x)
    holed = x.copy()
    holed[700] = np.nan
    probabilities = model.filter(holed)
    # hari tanpa pengamatan: peluangnya sama dengan tebakan satu langkah dari hari sebelumnya
    assert same(probabilities[700], probabilities[699] @ model.transition)
    with_holes = x.copy()
    with_holes[::17] = np.nan
    refit = GaussianHMM(2).fit(with_holes)
    assert refit.means == pytest.approx(model.means, abs=0.05)
    assert np.isfinite(refit.filter(with_holes)).all()


def test_hmm_rejects_bad_input_and_warm_start_continues():
    with pytest.raises(ValueError):
        GaussianHMM(1)
    with pytest.raises(ValueError):
        GaussianHMM(2, n_iter=0)
    with pytest.raises(ValueError):
        GaussianHMM(2).fit(np.r_[np.arange(15.0), np.full(100, np.nan)])
    with pytest.raises(RuntimeError):
        GaussianHMM(2).filter(np.zeros(5))
    x, _ = regime_series(1500)
    cold = GaussianHMM(2).fit(x)
    warm = GaussianHMM(2).fit(x[:1400])
    first_pass = warm.iterations
    warm.fit(x, warm_start=True)
    assert warm.iterations < first_pass  # melanjutkan dari parameter lama, bukan mulai dari nol
    assert warm.means == pytest.approx(cold.means, abs=0.01)
    assert GaussianHMM(2, min_var=0.5).fit(x).variances.min() >= 0.5


def test_weekday_normalization_removes_the_weekend_effect(days):
    """Aturan pemilik: tanpa normalisasi nama hari, model hanya memisahkan akhir pekan dari hari kerja."""
    weekend = (days["wd"] >= 5).to_numpy()
    raw, z = days["lr"].to_numpy(dtype=float), weekday_normalized(days, 26).to_numpy(dtype=float)
    ok = np.isfinite(z)
    assert raw[weekend].mean() - raw[~weekend].mean() < -0.4  # data buatan: akhir pekan jauh lebih sepi
    assert abs(z[ok & weekend].mean() - z[ok & ~weekend].mean()) < 0.05
    regime = regime_walk_forward(days, year_from=2023, weeks=26)
    busy = (regime["p_high"] >= 0.5).to_numpy()
    seen = regime["p_high"].notna().to_numpy()
    share_weekend, share_weekday = busy[seen & weekend].mean(), busy[seen & ~weekend].mean()
    assert abs(share_weekend - share_weekday) < 0.15


def test_regime_walk_forward_columns_and_no_future(days):
    regime = regime_walk_forward(days, year_from=2023, weeks=26)
    assert list(regime.columns) == ["z", "p_high", "p_high_next", "state", "stay_high"]
    assert regime.loc[days["date"] < "2023-01-01", "p_high"].isna().all()
    done = regime.dropna()
    assert len(done) > 600
    assert done["p_high"].between(0, 1).all() and done["p_high_next"].between(0, 1).all()
    assert set(done["state"].unique()) <= {0.0, 1.0}
    assert ((done["p_high"] >= 0.5) == (done["state"] == 1.0)).all()
    # tebakan untuk besok selalu lebih ragu dari keyakinan hari ini, karena keadaan bisa berganti
    assert (done["p_high_next"] - 0.5).abs().max() < (done["p_high"] - 0.5).abs().max() - 0.005
    month = done[(days.loc[done.index, "date"] >= "2024-05-01") & (days.loc[done.index, "date"] < "2024-06-01")]
    slope, intercept = np.polyfit(month["p_high"], month["p_high_next"], 1)
    assert same(month["p_high_next"], slope * month["p_high"] + intercept) and 0 < slope < 1
    assert slope + intercept == pytest.approx(month["stay_high"].iloc[0])  # p = 1 berarti peluang ramai bertahan
    # range besok memang lebih besar saat model menebak ramai (data buatan punya volatilitas yang bertahan)
    z_next = regime["z"].shift(-1)
    assert z_next[regime["p_high_next"] >= 0.5].mean() > z_next[regime["p_high_next"] < 0.5].mean() + 0.2
    other, cut = shaken(days)
    again = regime_walk_forward(other, year_from=2023, weeks=26)
    columns = ["p_high", "p_high_next", "state", "stay_high"]
    assert same(regime[columns].iloc[: cut + 1], again[columns].iloc[: cut + 1])
    assert not same(regime[columns].iloc[cut + 1 :], again[columns].iloc[cut + 1 :])


def test_regime_walk_forward_without_enough_history_is_empty(days):
    short = days.iloc[:200].reset_index(drop=True)
    assert regime_walk_forward(short, year_from=2022, weeks=26)["p_high"].isna().all()
    blank = short.assign(lr=np.nan)
    assert regime_walk_forward(blank, year_from=2022)["p_high"].isna().all()


# ----------------------------------------------------------------------------- tabel session
def minute_bars(n_days: int, seed: int = 11) -> pd.DataFrame:
    return random_bars(n_days * 1440, seed=seed, step=MINUTE, vol=0.0006).assign(
        volume=lambda f: 1.0 + np.arange(len(f)) % 7
    )


def test_daily_sessions_matches_the_apps_session_summary():
    bars = minute_bars(5)
    out = daily_sessions(bars)
    assert list(out["date"].dt.strftime("%Y-%m-%d")) == [f"2024-01-0{k}" for k in range(1, 6)]
    third = bars.iloc[2 * 1440 : 3 * 1440]
    expected = vol.session_row(third)
    for key, value in expected.items():
        assert out[key].iloc[2] == pytest.approx(value)
    assert out["lr"].iloc[2] == pytest.approx(
        math.log((third["high"].max() - third["low"].min()) / third["open"].iloc[0])
    )
    assert out["wd"].iloc[0] == 0  # 1 Jan 2024 hari Senin
    shuffled = pd.concat([bars, bars.iloc[:50]]).sample(frac=1.0, random_state=1)
    assert same(daily_sessions(shuffled)["rv"], out["rv"])  # urutan dan baris ganda tidak berpengaruh


def test_daily_sessions_drops_incomplete_days_and_keeps_the_calendar():
    bars = minute_bars(5)
    day = bars["open_time"] // DAY_MS - bars["open_time"].iloc[0] // DAY_MS
    holed = bars[(day != 1) & ~((day == 3) & (bars.index % 1440 >= 1000))]  # hari ke-2 hilang, hari ke-4 terpotong
    out = daily_sessions(holed)
    assert len(out) == 5  # tanggal bolong tetap ada supaya "besok" selalu tepat 1 hari
    assert list(out["lr"].notna()) == [True, False, True, False, True]
    assert daily_sessions(holed, min_bars=1000)["lr"].notna().tolist() == [True, False, True, True, True]
    with pytest.raises(ValueError, match="Tidak ada session"):
        daily_sessions(bars.iloc[:500])
    with pytest.raises(ValueError, match="Kolom"):
        daily_sessions(bars.drop(columns="volume"))
    with pytest.raises(ValueError, match="Tidak ada candle"):
        daily_sessions(bars.iloc[:0])


def test_daily_sessions_equals_the_apps_cache_on_real_data_when_present():
    """Paritas dengan tab Machine Learning pada data asli. Dilewati bila store tidak ada (mis. di CI)."""
    from numora_quant._quant_core_calculation._3_backtest_n_optimizing.bars import DEFAULT_DATA_DIR, load_bars

    cache = DEFAULT_DATA_DIR / "BTCUSDT" / "analysis" / "vol" / "days_v2.parquet"
    if not cache.exists() or not (DEFAULT_DATA_DIR / "BTCUSDT" / "futures" / "1m").exists():
        pytest.skip("store data asli tidak ada")
    app = pd.read_parquet(cache)
    app = app[app["ok"].astype(bool) & (app["date"] >= "2023-01-01") & (app["date"] <= "2023-03-31")]
    bars, _ = load_bars("BTCUSDT", 1, "2023-01-01", "2023-03-31")
    mine = daily_sessions(bars)
    assert len(mine) == 90 == len(app)
    for column in ("open", "high", "low", "close", "volume", "rv", "rv_down", "bv"):
        assert np.allclose(mine[column].to_numpy(), app.sort_values("date")[column].to_numpy(), rtol=1e-12)


# ----------------------------------------------------------------------------- penilaian
@pytest.fixture(scope="module")
def report(days):
    return ev.evaluate_volatility(days, SETTINGS, family_tests_before=15, holdout=None)


def test_report_lists_benchmarks_and_five_candidates(report):
    names = [p.name for p in report.points]
    assert names == [*ev.BENCHMARKS, *ev.POINT_CANDIDATES]
    assert [p.role for p in report.points] == ["pembanding"] * 4 + ["kandidat"] * 4
    assert list(report.candidates()) == [ev.HARX, ev.LGBM, ev.BLEND, ev.HARX_HMM, ev.CONFORMAL]
    assert ev.N_NEW_TESTS == 5 and report.family_tests == 20
    assert set(ev.HYPOTHESES) == set(report.candidates())
    assert report.eval_start == "2024-03-01" and report.eval_end == "2025-01-04"
    assert report.n_sessions == 310 and all(p.n == 310 for p in report.points)
    assert report.data_start == "2022-01-01" and report.data_end == "2025-01-04"
    assert report.touches_holdout is False


def test_report_numbers_match_a_direct_recalculation(days, report):
    table = report.table
    sample = table[(table["target_date"] >= "2024-03-01") & table["actual"].notna()]
    assert len(sample) == report.n_sessions
    by_name = {p.name: p for p in report.points}
    for name in (ev.NAIVE, ev.HAR, ev.HARX, ev.HARX_HMM):
        error = (sample["actual"] - sample[name]) ** 2
        assert by_name[name].mse == pytest.approx(float(error.mean()))
        assert by_name[name].r2 == pytest.approx(r2_score(sample["actual"].to_numpy(), sample[name].to_numpy()))
    harx = by_name[ev.HARX]
    dm = diebold_mariano((sample["actual"] - sample[ev.HARX]) ** 2, (sample["actual"] - sample[ev.HAR]) ** 2)
    assert harx.versus == ev.HAR and by_name[ev.HARX_HMM].versus == ev.HARX
    assert harx.p_value == pytest.approx(dm.p_value)
    assert harx.p_adjusted == pytest.approx(min(1.0, dm.p_value * 20))
    assert [y["year"] for y in harx.years] == [2024, 2025]
    assert sum(y["n"] for y in harx.years) == report.n_sessions
    # target baris i adalah log range session i+1, dan tanggalnya tanggal session i+1
    assert same(table["actual"].iloc[:-1], days["lr"].iloc[1:])
    assert (table["target_date"].iloc[:-1].to_numpy() == days["date"].iloc[1:].to_numpy()).all()
    inner = report.areas[0]
    assert inner.name == "Area dalam" and inner.target == 0.5 and report.areas[1].target == 0.9
    assert inner.raw == pytest.approx(float((sample["reach"] <= sample["inner"]).mean()))
    assert inner.calibrated == pytest.approx(float((sample["reach"] <= sample["inner_conformal"]).mean()))


def test_report_verdicts_follow_the_pre_registered_criteria(report):
    by_name = {p.name: p for p in report.points}
    for name in (ev.HARX, ev.LGBM, ev.BLEND):  # data buatan: nama hari sangat berpengaruh, jadi harus lulus
        point = by_name[name]
        assert point.verdict == ev.PASS and not point.reasons
        assert point.mse < by_name[ev.HAR].mse and point.p_adjusted < 0.05
        assert all(y["better"] for y in point.years if y["judged"])
    assert [(y["year"], y["n"], y["judged"]) for y in by_name[ev.HARX].years] == [(2024, 306, True), (2025, 4, False)]
    for point in by_name.values():
        if point.role != "kandidat":
            assert point.verdict == "" and math.isnan(point.p_value)
            continue
        expected_fail = (
            not point.mse < by_name[point.versus].mse
            or not point.p_adjusted < 0.05
            or not all(y["better"] for y in point.years if y["judged"])
        )
        assert (point.verdict == ev.FAIL) == expected_fail
        assert bool(point.reasons) == expected_fail
    expected_conformal_fail = any(
        abs(a.calibrated - a.target) > 0.03 + 1e-12 or a.calibrated_worst_year_gap > a.raw_worst_year_gap + 1e-12
        for a in report.areas
    )
    assert (report.conformal_verdict == ev.FAIL) == expected_conformal_fail
    assert bool(report.conformal_reasons) == expected_conformal_fail


def test_more_recorded_tests_make_the_correction_stricter(days, report, monkeypatch):
    monkeypatch.setattr(ev, "build_forecasts", lambda d, s: (report.table, report.engine, pd.DataFrame(
        {"p_high_next": 0.5, "z": 0.0, "stay_high": 0.9}, index=d.index)))  # fmt: skip
    strict = ev.evaluate_volatility(days, SETTINGS, family_tests_before=10**9, holdout=None)
    assert strict.family_tests == 10**9 + 5
    for before, after in zip(report.points, strict.points, strict=True):
        assert before.mse == after.mse
        if after.role == "kandidat":
            assert after.p_adjusted >= before.p_adjusted
    # p asli HAR + HMM vs HAR-X jauh dari nol, jadi dikali jumlah pengujian sebesar itu pasti mentok di 1
    hmm = {p.name: p for p in strict.points}[ev.HARX_HMM]
    assert hmm.p_adjusted == 1.0 and hmm.verdict == ev.FAIL
    assert any("p terkoreksi" in reason for reason in hmm.reasons)


def test_a_p_value_just_above_the_line_fails_only_after_correction(days, report, monkeypatch):
    """Kandidat yang lolos bila diuji sendirian harus gagal bila kelompoknya sudah banyak diuji."""
    table = report.table.copy()
    noise = np.random.default_rng(12).normal(0.0, 1.0, len(table))
    regime = pd.DataFrame({"p_high_next": 0.5, "z": 0.0, "stay_high": 0.9}, index=days.index)
    monkeypatch.setattr(ev, "build_forecasts", lambda d, s: (table, report.engine, regime))

    def hmm_point(tests_before: int) -> ev.PointScore:
        result = ev.evaluate_volatility(days, SETTINGS, family_tests_before=tests_before, holdout=None)
        return {p.name: p for p in result.points}[ev.HARX_HMM]

    for shrink in np.linspace(0.999, 0.95, 50):  # cari perbaikan kecil yang p-nya tanggung
        table[ev.HARX_HMM] = table["actual"] + (table[ev.HARX] - table["actual"]) * (shrink + 0.05 * noise)
        one = hmm_point(-4)  # -4 + 5 = diuji sendirian
        if 0.001 < one.p_value < 0.04 and all(y["better"] for y in one.years if y["judged"]):
            break
    else:
        pytest.fail("tidak menemukan p-value tanggung")
    many = hmm_point(995)
    assert one.p_value == many.p_value
    assert one.p_adjusted == pytest.approx(one.p_value) and one.verdict == ev.PASS
    assert many.p_adjusted == pytest.approx(min(1.0, one.p_value * 1000)) and many.verdict == ev.FAIL
    assert many.reasons == (f"p terkoreksi {many.p_adjusted:.4f} tidak di bawah 0.05",)


def test_short_calendar_years_are_reported_but_do_not_decide(days, report, monkeypatch):
    regime = pd.DataFrame({"p_high_next": 0.5, "z": 0.0, "stay_high": 0.9}, index=days.index)
    monkeypatch.setattr(ev, "build_forecasts", lambda d, s: (report.table, report.engine, regime))
    every_year = ev.EvalSettings(
        eval_from="2024-03-01", calib_year_from=2023, train_days=400, weeks=26, min_year_sessions=1
    )
    strict = {p.name: p for p in ev.evaluate_volatility(days, every_year, holdout=None).points}
    lenient = {p.name: p for p in report.points}
    for name in ev.POINT_CANDIDATES:
        assert all(y["judged"] for y in strict[name].years)
        bad_short_year = [y["year"] for y in strict[name].years if not y["better"] and y["n"] < 60]
        if bad_short_year:  # 4 session di 2025 hanya menggagalkan bila tahun pendek ikut dinilai
            assert "2025" in [r for r in strict[name].reasons if r.startswith("tidak lebih tepat di tahun")][0]
            assert "2025" not in " ".join(lenient[name].reasons)
    assert any(not y["better"] for name in ev.POINT_CANDIDATES for y in strict[name].years if y["n"] < 60)
    none_long = ev.EvalSettings(
        eval_from="2024-03-01", calib_year_from=2023, train_days=400, weeks=26, min_year_sessions=10_000
    )
    nothing = ev.evaluate_volatility(days, none_long, holdout=None)
    assert all(p.verdict == ev.FAIL for p in nothing.points if p.role == "kandidat")
    assert "tidak ada tahun kalender berisi minimal 10000 session" in " ".join(nothing.points[4].reasons)
    for area in nothing.areas:  # tanpa tahun yang cukup panjang, penyimpangan memakai angka keseluruhan
        assert area.raw_worst_year_gap == pytest.approx(abs(area.raw - area.target))


def test_forecast_table_does_not_use_the_future(days, report):
    other, cut = shaken(days)
    again, _, _ = ev.build_forecasts(other, SETTINGS)
    columns = [*ev.BENCHMARKS, *ev.POINT_CANDIDATES, "inner", "outer", "inner_conformal", "outer_conformal"]
    assert same(report.table[columns].iloc[: cut + 1], again[columns].iloc[: cut + 1])
    for column in columns:
        assert not same(report.table[column].iloc[cut + 1 :], again[column].iloc[cut + 1 :]), column


def test_calibrated_bounds_in_the_table_are_the_conformal_result(report):
    table = report.table
    for name, level in (("inner", SETTINGS.inner), ("outer", SETTINGS.outer)):
        direct = conformal_upper(
            table[name], table["reach"], level=level, window=SETTINGS.conformal_window, min_scores=SETTINGS.min_scores
        )
        fixed = table[f"{name}_conformal"]
        ready = table[f"{name}_calibrated"].to_numpy(dtype=bool)
        assert ready.sum() > 300
        assert same(fixed[ready], direct["bound"][ready])
        # batas yang sudah dikalibrasi memang digeser, bukan salinan batas mentah
        assert not same(fixed[ready], table[name][ready])
        assert fixed[table[name].isna()].isna().all()


def test_only_sessions_where_every_model_has_a_forecast_are_scored(days):
    early = ev.EvalSettings(eval_from="2023-01-01", calib_year_from=2023, train_days=400, weeks=26)
    report = ev.evaluate_volatility(days, early, holdout=None)
    table = report.table
    needed = [*ev.BENCHMARKS, *ev.POINT_CANDIDATES, "inner_conformal", "outer_conformal", "actual"]
    ready = table[needed].notna().all(axis=1) & table["inner_calibrated"] & table["outer_calibrated"]
    assert report.eval_start == table.loc[ready, "target_date"].iloc[0].strftime("%Y-%m-%d")
    assert report.n_sessions == int(ready.sum())
    # HAR-X + HMM butuh 300 session peluang rezim lebih dulu, jadi mulai dinilai jauh setelah 1 Jan 2023
    assert report.eval_start > "2023-10-01"
    assert "tidak dinilai" in format_eval_report(report)
    calibrated_first = table.loc[table["inner_calibrated"], "target_date"].iloc[0]
    assert calibrated_first == pd.Timestamp("2023-04-12")  # 100 selisih pertama hanya bahan kalibrasi
    # bila kalibrasi butuh 450 selisih, session sebelum itu tidak dinilai walau semua model sudah punya tebakan
    slow = ev.EvalSettings(
        eval_from="2024-03-01", calib_year_from=2023, train_days=400, weeks=26, min_scores=450, conformal_window=500
    )
    slow_report = ev.evaluate_volatility(days, slow, holdout=None)
    slow_first = slow_report.table.loc[slow_report.table["inner_calibrated"], "target_date"].iloc[0]
    assert slow_first == pd.Timestamp("2024-03-27")
    assert slow_report.eval_start == "2024-03-27" and slow_report.n_sessions == 284
    too_late = ev.EvalSettings(eval_from="2024-12-01", calib_year_from=2023, train_days=400, weeks=26)
    with pytest.raises(ValueError, match="minimal 60"):
        ev.evaluate_volatility(days, too_late, holdout=None)


def area_sample(inside_raw: dict[int, float], inside_fixed: dict[int, float], n: int = 200) -> pd.DataFrame:
    """Sampel buatan: tiap tahun berisi `n` session dengan bagian tertentu yang jatuh di dalam batas."""
    parts = []
    for year, share in inside_raw.items():
        reach = np.arange(n, dtype=float)
        frame = pd.DataFrame({"target_date": pd.date_range(f"{year}-01-01", periods=n), "reach": reach})
        for name in ("inner", "outer"):
            frame[name] = share * n - 0.5  # tepat `share` bagian berada di bawah batas
            frame[f"{name}_conformal"] = inside_fixed[year] * n - 0.5
        parts.append(frame)
    return pd.concat(parts, ignore_index=True)


@pytest.mark.parametrize(
    ("raw", "fixed", "verdict", "reason"),
    [
        ({2024: 0.80, 2025: 0.80}, {2024: 0.89, 2025: 0.91}, ev.PASS, ""),
        ({2024: 0.80, 2025: 0.80}, {2024: 0.86, 2025: 0.86}, ev.FAIL, "berjarak lebih dari 3 poin persen"),
        ({2024: 0.80, 2025: 0.80}, {2024: 0.87, 2025: 0.87}, ev.PASS, ""),  # tepat 3 poin persen masih lulus
        ({2024: 0.88, 2025: 0.92}, {2024: 0.84, 2025: 0.96}, ev.FAIL, "penyimpangan tahunan terbesar naik"),
    ],
    ids=["membaik", "masih jauh", "tepat di batas", "tahunan memburuk"],
)
def test_conformal_verdict_follows_both_criteria(raw, fixed, verdict, reason):
    settings = ev.EvalSettings(inner=0.5, outer=0.9)
    areas, result, reasons = ev._area_scores(area_sample(raw, fixed), settings)
    outer = areas[1]
    assert outer.raw == pytest.approx(sum(raw.values()) / 2) and outer.calibrated == pytest.approx(
        sum(fixed.values()) / 2
    )
    assert outer.raw_worst_year_gap == pytest.approx(max(abs(v - 0.9) for v in raw.values()))
    assert outer.calibrated_worst_year_gap == pytest.approx(max(abs(v - 0.9) for v in fixed.values()))
    outer_reasons = [r for r in reasons if r.startswith("Area luar")]
    assert (ev.FAIL if outer_reasons else ev.PASS) == verdict
    assert result == ev.FAIL  # area dalam di sampel ini berisi 80-96%, jauh dari janji 50%
    if reason:
        assert len(outer_reasons) == 1 and reason in outer_reasons[0]


def test_evaluation_refuses_the_holdout_without_a_permit(days, tmp_path):
    shifted = days.assign(date=days["date"] + pd.Timedelta(days=600))  # berakhir Agustus 2026, di dalam holdout
    with pytest.raises(HoldoutError):
        ev.evaluate_volatility(shifted, SETTINGS)
    before_holdout = days.assign(date=days["date"] + pd.Timedelta(days=481))  # berakhir tepat 30 Apr 2026
    assert before_holdout["date"].iloc[-1] == pd.Timestamp("2026-04-30")
    ev.check_range(
        int(before_holdout["date"].iloc[0].value // 1_000_000),
        int(before_holdout["date"].iloc[-1].value // 1_000_000) + DAY_MS,
        ev.PROJECT_HOLDOUT,
        None,
    )
    one_more = days.assign(date=days["date"] + pd.Timedelta(days=482))  # berakhir 1 Mei 2026
    with pytest.raises(HoldoutError):
        ev.evaluate_volatility(one_more, SETTINGS)


def test_settings_reject_nonsense():
    for bad in (
        {"inner": 0.9, "outer": 0.5},
        {"inner": 0.0},
        {"outer": 1.0},
        {"train_days": 100},
        {"calib_year_from": 2025, "eval_from": "2024-01-01"},
    ):
        with pytest.raises(ValueError):
            ev.EvalSettings(**bad)


def test_record_evaluation_writes_one_record_per_candidate(report, tmp_path):
    tracker = TestTracker(tmp_path / "tracker.jsonl")
    tracker.append(kind="legacy", family=ev.FAMILY, n_tests=15, note="riset lama")
    records = ev.record_evaluation(report, tracker, note="uji", now=NOW)
    assert [r["strategy"] for r in records] == [ev.HARX, ev.LGBM, ev.BLEND, ev.HARX_HMM, ev.CONFORMAL]
    assert tracker.total_tests(ev.FAMILY) == 20 and tracker.total_tests() == 20
    stored = tracker.records()[1:]
    assert [r["id"] for r in stored] == ["T000002", "T000003", "T000004", "T000005", "T000006"]
    for record in stored:
        assert record["kind"] == KIND_MODEL_EVAL and record["family"] == ev.FAMILY and record["n_tests"] == 1
        assert record["n_trades"] == 0 and record["total_cost"] == 0.0
        assert record["family_tests_used"] == 20 and record["n_sessions"] == 310
        assert record["hypothesis"] == ev.HYPOTHESES[record["strategy"]]
        assert record["verdict"] in (ev.PASS, ev.FAIL)
        assert record["touches_holdout"] is False and record["holdout_permit"] is None
        assert record["params"]["train_days"] == 400 and record["params"]["engine"] == report.engine
        assert "tidak ada trade" in record["note"] and record["note"].endswith("uji")
        assert set(record["benchmarks"]) == set(ev.BENCHMARKS)
    assert stored[0]["metrics"]["versus"] == ev.HAR and stored[0]["p_value"] == pytest.approx(report.points[4].p_value)
    assert stored[4]["p_value"] is None and len(stored[4]["metrics"]["areas"]) == 2


def test_text_report_states_the_essentials(report):
    text = format_eval_report(report, ["T000002"])
    for needle in (
        "bukan arah",
        "310 session",
        "Jumlah pengujian: 20 di kelompok ini",
        "Catatan tracker : T000002",
        "Cara baca",
        "HAR-X vs HAR biasa per tahun: 2024 lebih tepat, 2025",
        "(hanya 4 session, tidak ikut menentukan)",
        "Area dalam",
        "Area luar",
        "Conformal area harga:",
        "Rezim HMM",
        "Tidak ada trade dan tidak ada biaya",
        "bukan janji untuk masa depan",
    ):
        assert needle in text, needle
    assert "PERHATIAN" not in text
    for name, verdict in report.candidates().items():
        assert name in text and verdict in text


# ----------------------------------------------------------------------------- perintah
def run_cli(tmp_path: Path, *argv: str) -> tuple[int, str, TestTracker]:
    lines: list[str] = []
    tracker_path = tmp_path / "tracker.jsonl"
    code = ml_cli.main(["--tracker", str(tracker_path), *argv], out=lines.append, now=NOW)
    return code, "\n".join(lines), TestTracker(tracker_path)


@pytest.fixture()
def fake_store(days, monkeypatch):
    """Ganti pembacaan store dengan session buatan, supaya perintah bisa diuji tanpa 1,6 juta candle."""
    calls: dict = {}

    def fake_load_bars(symbol, minutes, start, end, **kwargs):
        calls.update(symbol=symbol, minutes=minutes, start=start, end=end, **kwargs)
        return pd.DataFrame({"open_time": [0]}), {"source_rows": 1_584_000, "source_gaps": 3}

    monkeypatch.setattr(ml_cli, "load_bars", fake_load_bars)
    monkeypatch.setattr(ml_cli, "daily_sessions", lambda bars: days)
    return calls


SMALL = ["--start", "2022-01-01", "--end", "2025-01-04", "--calib-year-from", "2023"]
SMALL += ["--train-days", "400", "--weeks", "26"]


def test_cli_evaluates_records_and_saves(fake_store, tmp_path):
    seeded = TestTracker(tmp_path / "tracker.jsonl")
    seeded.append(kind="legacy", family=ev.FAMILY, n_tests=15)
    seeded.append(kind="legacy", family="keluarga lain", n_tests=99)
    out_dir = tmp_path / "hasil"
    code, text, tracker = run_cli(
        tmp_path, *SMALL, "--note", "catatan saya", "--out", str(out_dir), "--symbol", "ETHUSDT"
    )
    assert code == 0, text
    assert fake_store["symbol"] == "ETHUSDT" and fake_store["minutes"] == 1 and fake_store["permit"] is None
    assert (fake_store["start"], fake_store["end"]) == ("2022-01-01", "2025-01-04")
    assert "Jumlah pengujian: 20 di kelompok ini" in text  # 15 lama + 5 baru; keluarga lain tidak ikut
    assert "Catatan tracker : T000003, T000004, T000005, T000006, T000007" in text
    assert "1,584,000 candle 1m, 3 lubang, 1100 session lengkap dari 1100 tanggal" in text
    assert tracker.total_tests(ev.FAMILY) == 20
    last = tracker.records()[-1]
    assert last["symbol"] == "ETHUSDT" and last["note"].endswith("catatan saya | lubang data 1m: 3")
    assert last["params"]["inner"] == 0.5 and last["params"]["outer"] == 0.9 and last["params"]["weeks"] == 26
    saved = pd.read_parquet(out_dir / "forecasts.parquet")
    assert len(saved) == 1100 and {ev.HARX, ev.HARX_HMM, "outer_conformal"} <= set(saved.columns)


def test_cli_rejects_bad_input_without_recording(fake_store, tmp_path):
    for extra in (["--inner", "95"], ["--train-days", "50"], ["--eval-from", "2024-12-20"]):
        code, text, tracker = run_cli(tmp_path, *SMALL, *extra)
        assert code == 2 and text.startswith("Tidak bisa dijalankan"), text
        assert tracker.records() == []


def test_cli_refuses_the_holdout_and_records_an_explicit_opening(tmp_path, monkeypatch):
    args = ["--data-dir", str(tmp_path / "kosong"), "--start", "2024-01-01", "--end", "2026-05-01"]
    code, text, tracker = run_cli(tmp_path, *args)
    assert code == 2 and "holdout" in text.lower()
    assert tracker.records() == []  # ditolak sebelum satu file pun dibaca dan sebelum apa pun dicatat
    code, text, tracker = run_cli(tmp_path, *args, "--open-holdout")
    assert code == 2 and "alasan" in text.lower() and tracker.records() == []
    code, text, tracker = run_cli(tmp_path, *args, "--open-holdout", "--holdout-reason", "evaluasi final")
    assert code == 2 and "HOLDOUT DIBUKA dan dicatat sebagai T000001" in text  # store kosong: gagal sesudah dicatat
    opening = tracker.records()
    assert len(opening) == 1 and opening[0]["kind"] == KIND_HOLDOUT_OPEN and opening[0]["family"] == ev.FAMILY
    assert opening[0]["n_tests"] == 0 and "evaluasi final" in opening[0]["note"]


def test_cli_reads_a_real_store_end_to_end(tmp_path):
    """Jalur asli store -> candle 1 menit -> session. Tiga hari terlalu sedikit untuk dinilai, dan itu dilaporkan."""
    store = tmp_path / "store"
    write_klines(store, rows_to_frame(raw_klines(minute_bars(3))), "BTCUSDT", "1m")
    code, text, tracker = run_cli(tmp_path, "--data-dir", str(store), "--start", "2024-01-01", "--end", "2024-01-03")
    assert code == 2 and "session" in text and tracker.records() == []
    code, text, _ = run_cli(tmp_path, "--data-dir", str(store), "--start", "2023-01-01", "--end", "2023-01-03")
    assert code == 2 and "Tidak ada candle" in text


def test_cli_stops_on_a_broken_tracker(fake_store, tmp_path):
    (tmp_path / "tracker.jsonl").write_text("bukan json\n", encoding="utf-8")
    code, text, _ = run_cli(tmp_path, *SMALL)
    assert code == 2 and "bukan JSON" in text
