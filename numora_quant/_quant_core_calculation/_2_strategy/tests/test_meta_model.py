"""Uji label bersih, pelatihan maju, kontrol acak, dan kontrak strategi meta."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from sklearn.preprocessing import StandardScaler

from numora_quant._quant_core_calculation._2_strategy.methods.meta_model import (
    META_DEFAULTS,
    _features,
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


@pytest.mark.parametrize("name,base", [("meta_tsmom", "tsmom"), ("meta_donchian", "donchian_breakout")])
def test_registered_strategy_no_lookahead(name: str, base: str) -> None:
    bars = random_bars(1500, seed=23)
    bars.index = pd.Index(np.arange(len(bars)) * 3 + 5)
    spec, primary = get_strategy(name), get_strategy(base)
    assert spec.defaults == {**primary.defaults, **META_DEFAULTS}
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
