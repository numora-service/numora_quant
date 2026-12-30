"""Uji label bersih, pelatihan maju, kontrol acak, dan kontrak strategi meta."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from sklearn.preprocessing import StandardScaler

from numora_quant._quant_core_calculation._2_strategy.methods.meta_model import (
    BREAKEVEN_DEFAULTS,
    META_DEFAULTS,
    _features,
    breakeven_probability,
    meta_filter,
    trade_labels,
)
from numora_quant._quant_core_calculation._2_strategy.strategies import empty_signals, get_strategy, validate_signals
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.lookahead import check_no_lookahead
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tests._helpers import (
    FLAT,
    HOUR,
    make_bars,
    make_signals,
    random_bars,
)


@pytest.mark.parametrize(
    "side, stop, second, exit_signal, fill, label",
    [
        (1, 98, (101, 102, 96, 98), True, 101, 1),
        (1, 98, (101, 102, 96, 98), False, 98, 0),
        (1, 98, (96, 97, 95, 96), False, 96, 0),
        (-1, 102, (99, 105, 98, 103), True, 99, 1),
        (-1, 102, (104, 105, 98, 103), False, 104, 0),
        (1, 98, (100.1, 101, 99, 100), True, 100.1, 0),
    ],
)
def test_hand_calculated_net(
    side: int, stop: float, second: tuple[float, float, float, float], exit_signal: bool, fill: float, label: int
) -> None:
    """Sinyal keluar mengalahkan stop intrabar. Kenaikan 0,1% belum menutup biaya pulang pergi."""
    bars = make_bars([(97, 97, 97, 97), FLAT, second])
    exit_column = "exit_long" if side == 1 else "exit_short"
    signals = make_signals(bars, {0: {"side": side, "stop": stop}, 1: {exit_column: exit_signal}})
    result = trade_labels(bars, signals, 5).iloc[0]
    entry = 100.02 if side == 1 else 99.98
    exit_price = fill * (0.9998 if side == 1 else 1.0002)
    assert result.net == pytest.approx(side * (exit_price - entry) - 0.0005 * (entry + exit_price))
    assert result.t1 == 2 and result.label == label
    # r = hasil bersih dibagi jarak harga buka masuk (100) ke stop (98 atau 102) = 2.
    assert result.r == pytest.approx(result.net / 2)


def test_timeout_entry_stop_and_unresolved() -> None:
    bars = make_bars([FLAT, FLAT, (101, 102, 99, 101), FLAT])
    signals = make_signals(bars, {i: {"side": 1, "stop": stop} for i, stop in enumerate([98, 100, 90, 85])})
    rows = trade_labels(bars, signals, 1)
    assert rows.t1.tolist() == [2, 2, -1, -1]
    assert rows.label.iloc[:2].tolist() == [1, 0]
    assert rows.iloc[2:][["net", "label"]].isna().all().all()
    signals.loc[0, "stop"] = 101
    assert trade_labels(bars, signals, 1).iloc[0].t1 == -1


@pytest.mark.parametrize("side", [1, -1])
def test_min_stop_fraction_at_entry_open(side: int) -> None:
    """Jarak 0,099% ditolak, tepat 0,1% diterima. Acuan harga buka 100, bukan tutup sinyal."""
    bars = make_bars([(102, 102, 102, 102), FLAT, FLAT, FLAT])
    signals = make_signals(
        bars, {0: {"side": side, "stop": 100 - side * 0.099}, 1: {"side": side, "stop": 100 - side * 0.1}}
    )
    labels = trade_labels(bars, signals, 1)
    assert labels.t1.tolist() == [-1, 3]
    assert labels.loc[0, ["net", "label"]].isna().all()
    assert labels.loc[1, "label"] == 0


def test_features_exact_prefix_at_signal() -> None:
    """Harga ekstrem setelah sinyal tidak boleh memengaruhi fitur, bahkan bila keputusan model sama."""
    bars = random_bars(80, seed=37)
    k = 63
    bars.loc[k, ["high", "close"]] = 1_000_000
    signals = make_signals(bars, {k - 1: {"side": 1, "stop": 20_000}})
    full = _features(bars, signals)
    prefix = _features(bars.iloc[:k], signals.iloc[:k])
    pd.testing.assert_frame_equal(full.iloc[:k], prefix, check_exact=True)


def test_scaler_fits_only_completed_labels(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tangkap matriks sebelum standardisasi. Baris t1 sama dengan awal blok belum boleh ikut."""
    bars = make_bars([FLAT, FLAT, (103, 103, 103, 103), FLAT, FLAT, FLAT, FLAT, FLAT, FLAT])
    signals = make_signals(bars, {i: {"side": 1, "stop": 90} for i in [0, 2, 4, 5, 6]})
    captured: list[np.ndarray] = []
    fit = StandardScaler.fit

    def capture(scaler: StandardScaler, x: np.ndarray, y: np.ndarray | None = None) -> StandardScaler:
        captured.append(x.copy())
        return fit(scaler, x, y)

    monkeypatch.setattr(StandardScaler, "fit", capture)
    meta_filter(bars, signals, {"min_labels": 2, "retrain_bars": 6, "max_label_bars": 1})
    assert len(captured) == 1
    # Pada t=6 hanya sinyal di 0 (t1=2) dan 2 (t1=4) yang selesai sebelum t.
    expected = _features(bars, signals).iloc[[0, 2]].to_numpy(dtype=float)
    np.testing.assert_array_equal(captured[0], expected)


def test_features_use_previous_same_weekday() -> None:
    bars = make_bars([FLAT] * 15, step=24 * HOUR)
    bars["volume"] = 1000.0
    bars.loc[[0, 7, 14], "volume"] = [2, 4, 12]
    bars.loc[[0, 7, 14], "high"] = [101, 103, 106]
    features = _features(bars, empty_signals(bars.index))
    assert features.volume_relative.iloc[[0, 7, 14]].tolist() == [1, 2, 4]
    assert features.range_relative.iloc[14] == pytest.approx(3)


def test_strict_purge_at_retraining_boundary() -> None:
    """Saat t=6 hanya label t1=2 dan 4 boleh dipakai. Hasil di 6 dan sesudahnya masih terlarang."""
    bars = make_bars([FLAT, FLAT, (103, 103, 103, 103), FLAT, FLAT, FLAT, FLAT, FLAT, FLAT])
    signals = make_signals(bars, {i: {"side": 1, "stop": 90} for i in [0, 2, 4, 5, 6]})
    params = {"min_labels": 2, "retrain_bars": 6, "max_label_bars": 1}
    assert trade_labels(bars, signals, 1).t1.tolist() == [2, 4, 6, 7, 8]
    _, before = meta_filter(bars, signals, params)
    assert before.retrains == 1 and before.last_train_size == 2 and before.passthrough == 4
    changed = bars.copy()
    changed.loc[6:, ["open", "high", "low", "close"]] = np.array([110, 120, 130])[:, None] * np.ones(4)
    assert trade_labels(changed, signals, 1).label.iloc[2:].eq(1).all()
    _, after = meta_filter(changed, signals, params)
    assert after.last_train_size == 2 and after.coefficients == before.coefficients


@pytest.mark.parametrize("learnable", [True, False])
def test_model_rejects_bad_signals_only_with_information(learnable: bool) -> None:
    """Arah acak memberi tahu hasil di percobaan pertama saja. Uji hanya sesudah pemanasan."""
    rng = np.random.default_rng(20)
    n = 1800
    sides = rng.choice([-1, 1], size=n)
    wins = sides == 1 if learnable else rng.random(n) < 0.5
    bars = make_bars([FLAT] * (3 * n))
    positions = np.arange(0, len(bars), 3)
    prices = 100 + sides * np.where(wins, 1, -1)
    bars.loc[positions + 2, ["open", "high", "low", "close"]] = np.repeat(prices[:, None], 4, axis=1)
    signals = empty_signals(bars.index)
    signals.loc[positions, "side"] = sides.astype("int8")
    signals.loc[positions, "stop"] = 100 - sides * 10
    params = {"max_label_bars": 1, "min_labels": 100, "retrain_bars": 300}
    result, diag = meta_filter(bars, signals, params)
    assert diag.primary == n == diag.passthrough + diag.accepted + diag.rejected
    assert diag.passthrough == 100 and diag.retrains == 17 and len(diag.coefficients) == 10
    reject = result.side.iloc[positions[100:]].to_numpy() == 0
    difference = reject[~wins[100:]].mean() - reject[wins[100:]].mean()
    if learnable:
        assert difference > 0.9
    else:
        assert abs(difference) < 0.08


@pytest.mark.parametrize(
    "name,base,extra",
    [
        ("meta_tsmom", "tsmom", META_DEFAULTS),
        ("meta_donchian", "donchian_breakout", META_DEFAULTS),
        ("meta_impas_tsmom", "tsmom", BREAKEVEN_DEFAULTS),
        ("meta_impas_donchian", "donchian_breakout", BREAKEVEN_DEFAULTS),
    ],
)
def test_registered_strategy_no_lookahead(name: str, base: str, extra: dict[str, float]) -> None:
    bars = random_bars(1500, seed=23)
    bars.index = pd.Index(np.arange(len(bars)) * 3 + 5)
    spec, primary = get_strategy(name), get_strategy(base)
    assert spec.defaults == {**primary.defaults, **extra}
    assert spec.history_needed() > 10**9
    params = spec.params({"min_labels": 10, "retrain_bars": 200, "max_label_bars": 20})
    report = check_no_lookahead(spec.function, bars, params, rtol=0)
    assert report.ok, report.first_mismatch
    original = primary.signals(bars)
    result = spec.signals(bars, params)
    assert ((result.side == original.side) | (result.side == 0)).all()
    assert (result.side != original.side).any()
    pd.testing.assert_frame_equal(result.drop(columns="side"), original.drop(columns="side"), check_exact=True)
    pd.testing.assert_frame_equal(result, validate_signals(result, bars), check_exact=True)
    pd.testing.assert_frame_equal(result, spec.signals(bars, params), check_exact=True)
    pd.testing.assert_frame_equal(result.iloc[:901], spec.signals(bars.iloc[:901], params), check_exact=True)


def test_one_class_passes_through() -> None:
    bars = make_bars([FLAT] * 50)
    signals = make_signals(bars, {i: {"side": 1, "stop": 95} for i in range(50)})
    result, diag = meta_filter(bars, signals, {"min_labels": 5, "retrain_bars": 10, "max_label_bars": 2})
    assert diag.passthrough == 50 and diag.retrains == 0
    pd.testing.assert_frame_equal(result, signals)


@pytest.mark.parametrize(
    "key,value", [("threshold", 1.1), ("min_labels", 0), ("max_label_bars", -1), ("retrain_bars", 1.2)]
)
def test_invalid_params(key: str, value: float) -> None:
    bars = make_bars([FLAT] * 2)
    with pytest.raises(ValueError, match=key):
        meta_filter(bars, empty_signals(bars.index), {key: value})


@pytest.mark.parametrize(
    "values, expected",
    [
        ([3.0, 3.0, -1.0, -1.0], 0.25),  # menang 3 R, kalah 1 R: impas di 25% menang
        ([1.0, -1.0], 0.5),
        ([2.0, -1.0, -3.0], 0.5),  # untung rata 2, rugi rata 2
        ([1.0, 0.0, -2.0], 0.5),  # hasil nol dihitung rugi: rugi rata 1
        ([np.nan, 3.0, -1.0, np.inf], 0.25),  # hasil belum selesai diabaikan
        ([-1.0, -2.0], 1.0),  # tidak pernah untung: tolak semua
        ([1.0, 2.0], 0.0),  # tidak pernah rugi: terima semua
        ([1.0, 0.0], 0.0),  # rugi rata-rata nol
        ([], 1.0),
    ],
)
def test_breakeven_probability_by_hand(values: list[float], expected: float) -> None:
    assert breakeven_probability(np.array(values)) == pytest.approx(expected)


def _payoff_case(win_rate: float, seed: int = 11) -> tuple[pd.DataFrame, pd.DataFrame, np.ndarray, np.ndarray]:
    """Menang +3 atau kalah -1 dari harga 100 dengan stop sejauh 2; hasil tidak bisa ditebak dari fitur."""
    rng = np.random.default_rng(seed)
    n = 1500
    sides = rng.choice([-1, 1], size=n)
    wins = rng.random(n) < win_rate
    bars = make_bars([FLAT] * (3 * n))
    positions = np.arange(0, len(bars), 3)
    prices = 100 + sides * np.where(wins, 3.0, -1.0)
    bars.loc[positions + 2, ["open", "high", "low", "close"]] = np.repeat(prices[:, None], 4, axis=1)
    signals = empty_signals(bars.index)
    signals.loc[positions, "side"] = sides.astype("int8")
    signals.loc[positions, "stop"] = 100 - sides * 2
    return bars, signals, positions, wins


def test_breakeven_keeps_rare_big_winners_that_fixed_threshold_drops() -> None:
    """Menang 40% tetapi 3 banding 1: ambang 0,5 membuang hampir semua, ambang titik impas menerimanya."""
    bars, signals, positions, _ = _payoff_case(0.4)
    params = {"max_label_bars": 1, "min_labels": 100, "retrain_bars": 300}
    fixed, fixed_diag = meta_filter(bars, signals, params)
    even, even_diag = meta_filter(bars, signals, params, rule="breakeven")
    assert fixed_diag.passthrough == even_diag.passthrough == 100
    assert fixed_diag.retrains == even_diag.retrains == len(even_diag.thresholds)
    assert set(fixed_diag.thresholds) == {0.5}
    # Menang bersih (3 - biaya) / 2 R, kalah bersih (1 + biaya) / 2 R, biaya kira-kira 0,14: impas dekat 0,285.
    assert all(0.26 < value < 0.31 for value in even_diag.thresholds)
    assert fixed_diag.rejected > 0.9 * (fixed_diag.accepted + fixed_diag.rejected)
    assert even_diag.accepted > 0.9 * (even_diag.accepted + even_diag.rejected)
    assert (even.side.iloc[positions] != 0).sum() == even_diag.passthrough + even_diag.accepted
    pd.testing.assert_frame_equal(fixed.drop(columns="side"), even.drop(columns="side"), check_exact=True)


def test_breakeven_rejects_when_base_strategy_loses() -> None:
    """Menang 15% dengan 3 banding 1 rugi rata-rata: peluang di bawah titik impas, hampir semua ditolak."""
    bars, signals, _, _ = _payoff_case(0.15)
    _, diag = meta_filter(
        bars, signals, {"max_label_bars": 1, "min_labels": 100, "retrain_bars": 300}, rule="breakeven"
    )
    assert diag.rejected > 0.9 * (diag.accepted + diag.rejected)


def test_breakeven_threshold_uses_only_completed_labels() -> None:
    """Ambang di t=6 hanya dari hasil yang selesai sebelum 6; harga sesudahnya tidak boleh mengubahnya."""
    bars = make_bars([FLAT, FLAT, (103, 103, 103, 103), FLAT, FLAT, FLAT, FLAT, FLAT, FLAT])
    signals = make_signals(bars, {i: {"side": 1, "stop": 90} for i in [0, 2, 4, 5, 6]})
    params = {"min_labels": 2, "retrain_bars": 6, "max_label_bars": 1}
    labels = trade_labels(bars, signals, 1)
    _, before = meta_filter(bars, signals, params, rule="breakeven")
    assert before.thresholds == [pytest.approx(breakeven_probability(labels.r.to_numpy()[:2]))]
    changed = bars.copy()
    changed.loc[6:, ["open", "high", "low", "close"]] = np.array([110, 120, 130])[:, None] * np.ones(4)
    _, after = meta_filter(changed, signals, params, rule="breakeven")
    assert after.thresholds == before.thresholds


def test_breakeven_rule_arguments() -> None:
    bars = make_bars([FLAT] * 2)
    with pytest.raises(ValueError, match="threshold"):
        meta_filter(bars, empty_signals(bars.index), {"threshold": 0.4}, rule="breakeven")
    with pytest.raises(ValueError, match="rule"):
        meta_filter(bars, empty_signals(bars.index), {}, rule="lain")
    assert "threshold" not in get_strategy("meta_impas_tsmom").defaults
