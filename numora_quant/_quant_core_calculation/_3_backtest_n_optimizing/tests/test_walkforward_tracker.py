"""Walk-forward, uji look-ahead, test tracker, checklist, dan runner."""

from __future__ import annotations

import dataclasses
import json
import math
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._2_strategy.strategies import STRATEGY_REGISTRY, get_strategy
from numora_quant._quant_core_calculation._2_strategy.strategies.base import StrategySpec, empty_signals
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.checklist import (
    FAIL,
    MANUAL,
    PASS,
    VERDICT_NO,
    VERDICT_OK,
    WARN,
    ChecklistRules,
    evaluate_checklist,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.engine import BacktestConfig
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import PROJECT_HOLDOUT, HoldoutError
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.lookahead import check_no_lookahead
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.report import format_report
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.runner import (
    LookaheadError,
    run_strategy,
    run_walk_forward,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tracker import (
    KIND_BACKTEST,
    KIND_HOLDOUT_OPEN,
    KIND_LEGACY,
    KIND_WALK_FORWARD,
    TestTracker,
    TrackerError,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.walkforward import (
    Fold,
    expand_grid,
    make_folds,
    walk_forward,
)

from ._helpers import DAY, FILTERS, HOUR, T0, random_bars

CONFIG = BacktestConfig(filters=FILTERS)
NOW = datetime(2026, 12, 29, 9, 0, tzinfo=UTC)
GRID = {"entry_period": [10, 20, 40], "atr_mult": [1.5, 3.0]}


def cheating_strategy(bars: pd.DataFrame, params: Mapping[str, Any]) -> pd.DataFrame:
    """Curang: masuk LONG bila candle BERIKUTNYA naik. Di backtest yang benar strategi ini harus ditolak."""
    out = empty_signals(bars.index)
    next_close = bars["close"].shift(-1)
    go = (next_close > bars["close"] * 1.002).to_numpy()
    out["side"] = go.astype("int8")
    out["stop"] = np.where(go, bars["close"] * 0.99, np.nan)
    return out


CHEAT = StrategySpec("cheat_next_close", cheating_strategy, {}, "Mengintip candle berikutnya (untuk tes).")


# ---------------------------------------------------------------- lipatan


def test_folds_do_not_overlap_and_train_precedes_test():
    folds = make_folds(T0, T0 + 100 * DAY, train_days=30, test_days=10)
    assert len(folds) == 7  # uji: hari 30-40, 40-50, ..., 90-100
    for fold in folds:
        assert fold.train_start_ms < fold.train_end_ms <= fold.test_start_ms < fold.test_end_ms
        assert fold.train_end_ms - fold.train_start_ms == 30 * DAY
    for a, b in zip(folds, folds[1:], strict=False):
        assert a.test_end_ms == b.test_start_ms  # jendela uji bersambung, tidak tumpang tindih
    assert folds[0].test_start_ms == T0 + 30 * DAY
    assert folds[-1].test_end_ms == T0 + 100 * DAY


def test_incomplete_last_test_window_is_dropped():
    folds = make_folds(T0, T0 + 99 * DAY, train_days=30, test_days=10)
    assert len(folds) == 6
    assert folds[-1].test_end_ms == T0 + 90 * DAY
    assert make_folds(T0, T0 + 39 * DAY, train_days=30, test_days=10) == []


def test_anchored_embargo_and_step():
    anchored = make_folds(T0, T0 + 60 * DAY, train_days=30, test_days=10, anchored=True)
    assert all(f.train_start_ms == T0 for f in anchored)
    assert [f.train_end_ms for f in anchored] == [T0 + d * DAY for d in (30, 40, 50)]
    gap = make_folds(T0, T0 + 60 * DAY, train_days=30, test_days=10, embargo_days=2)
    assert all(f.test_start_ms - f.train_end_ms == 2 * DAY for f in gap)
    sparse = make_folds(T0, T0 + 100 * DAY, train_days=30, test_days=10, step_days=20)
    assert [f.test_start_ms for f in sparse] == [T0 + d * DAY for d in (30, 50, 70, 90)]
    for bad in ({"train_days": 0, "test_days": 5}, {"train_days": 5, "test_days": 0}):
        with pytest.raises(ValueError):
            make_folds(T0, T0 + 50 * DAY, **bad)
    with pytest.raises(ValueError, match="tumpang tindih"):
        make_folds(T0, T0 + 50 * DAY, train_days=10, test_days=10, step_days=5)
    with pytest.raises(ValueError):
        make_folds(T0, T0 + 50 * DAY, train_days=10, test_days=10, embargo_days=-1)


def test_expand_grid():
    assert expand_grid({}) == [{}]
    combos = expand_grid({"a": [1, 2], "b": ["x", "y", "z"]})
    assert len(combos) == 6
    assert combos[0] == {"a": 1, "b": "x"} and combos[-1] == {"a": 2, "b": "z"}
    with pytest.raises(ValueError):
        expand_grid({"a": []})


# ---------------------------------------------------------------- walk-forward


@pytest.fixture(scope="module")
def wf_setup():
    bars = random_bars(24 * 120, seed=11)  # 120 hari candle 1 jam
    folds = make_folds(T0, T0 + 120 * DAY, train_days=40, test_days=20)
    spec = get_strategy("donchian_breakout")
    result = walk_forward(bars, spec, GRID, CONFIG, folds, min_train_trades=5)
    return bars, folds, spec, result


def test_walk_forward_reports_only_test_windows(wf_setup):
    bars, folds, spec, result = wf_setup
    assert len(folds) == 4
    assert result.n_configs == 6
    assert result.n_train_runs == 6 * 4
    trades = result.combined.trades
    assert len(trades) > 10
    for fold in folds:
        inside = trades[trades["fold"] == fold.index]
        assert (inside["entry_time"] >= fold.test_start_ms).all()
        assert (inside["exit_time"] < fold.test_end_ms).all()
    assert result.combined.start_ms == folds[0].test_start_ms
    assert result.combined.end_ms == folds[-1].test_end_ms
    assert result.combined.equity["time_ms"].min() >= folds[0].test_start_ms
    assert result.combined.equity["time_ms"].is_monotonic_increasing
    assert result.folds["test_trades"].sum() == len(trades)


def test_walk_forward_chains_equity_across_folds(wf_setup):
    _, _, _, result = wf_setup
    growth = float(np.prod(1 + result.folds["test_net_return_pct"] / 100.0))
    assert result.combined.final_equity == pytest.approx(10_000 * growth)
    assert result.combined.final_equity == pytest.approx(10_000 + result.combined.trades["net_pnl"].sum())
    assert result.combined.equity["equity"].iloc[-1] == pytest.approx(result.combined.final_equity)


def test_parameters_are_chosen_from_training_data_only(wf_setup):
    """Mengganti data SESUDAH jendela latih lipatan pertama tidak boleh mengubah pilihan lipatan itu."""
    bars, folds, spec, result = wf_setup
    other = random_bars(len(bars), seed=99)
    cut = int(np.searchsorted(bars["open_time"].to_numpy(), folds[0].train_end_ms))
    scale = bars["close"].iloc[cut - 1] / other["close"].iloc[cut - 1]
    changed = bars.copy()
    for column in ("open", "high", "low", "close"):
        changed.loc[cut:, column] = other.loc[cut:, column] * scale
    again = walk_forward(changed, spec, GRID, CONFIG, folds, min_train_trades=5)
    assert again.folds["params"].iloc[0] == result.folds["params"].iloc[0]
    assert again.folds["train_score"].iloc[0] == pytest.approx(result.folds["train_score"].iloc[0])
    # Data uji memang berubah, jadi hasil ujinya berbeda.
    assert again.folds["test_net_return_pct"].iloc[0] != result.folds["test_net_return_pct"].iloc[0]


def test_chosen_parameters_are_the_best_on_training_window(wf_setup):
    from numora_quant._quant_core_calculation._3_backtest_n_optimizing.engine import run_backtest
    from numora_quant._quant_core_calculation._3_backtest_n_optimizing.metrics import summarize

    bars, folds, spec, result = wf_setup
    fold = folds[1]
    times = bars["open_time"].to_numpy()
    a, b = np.searchsorted(times, [fold.train_start_ms, fold.train_end_ms])
    scores = {}
    for combo in expand_grid(GRID):
        signals = spec.signals(bars, combo).iloc[a:b].reset_index(drop=True)
        summary = summarize(run_backtest(bars.iloc[a:b].reset_index(drop=True), signals, CONFIG))
        if summary["n_trades"] >= 5:
            scores[tuple(combo.items())] = summary["net_return_pct"]
    best = max(scores, key=scores.get)
    chosen = result.folds["params"].iloc[1]
    assert {k: chosen[k] for k, _ in best} == dict(best)
    assert result.folds["train_score"].iloc[1] == pytest.approx(scores[best])


def test_fold_without_enough_training_trades_does_not_trade(wf_setup):
    bars, folds, spec, _ = wf_setup
    result = walk_forward(bars, spec, GRID, CONFIG, folds, min_train_trades=10_000)
    assert result.combined.n_trades == 0
    assert result.combined.final_equity == 10_000.0
    assert result.folds["params"].isna().all()
    assert "fold" in result.combined.trades.columns
    assert result.n_train_runs == 24


def test_walk_forward_rejects_bad_input_and_holdout(wf_setup):
    bars, folds, spec, _ = wf_setup
    with pytest.raises(ValueError, match="objective"):
        walk_forward(bars, spec, GRID, CONFIG, folds, objective="untung_besar")
    with pytest.raises(ValueError, match="lipatan"):
        walk_forward(bars, spec, GRID, CONFIG, [])
    with pytest.raises(KeyError):
        walk_forward(bars, spec, {"tidak_ada": [1]}, CONFIG, folds)
    # Lipatannya di luar holdout, tetapi candle yang dipakai menghitung sinyal menyentuh holdout: tetap ditolak.
    late = random_bars(24 * 30, start=PROJECT_HOLDOUT.start_ms - 20 * DAY)
    early_folds = [Fold(0, late["open_time"].iloc[0], late["open_time"].iloc[0] + 10 * DAY, 0, 0)]
    with pytest.raises(HoldoutError):
        walk_forward(late, spec, GRID, CONFIG, early_folds)


# ---------------------------------------------------------------- uji look-ahead


def test_lookahead_check_catches_a_cheating_strategy():
    bars = random_bars(400, seed=2)
    report = check_no_lookahead(cheating_strategy, bars, {})
    assert report.ok is False
    assert "berubah saat data dipotong" in report.first_mismatch


@pytest.mark.parametrize("name", sorted(STRATEGY_REGISTRY))
def test_registered_strategies_do_not_look_ahead(name):
    bars = random_bars(600, seed=6)
    spec = get_strategy(name)
    report = check_no_lookahead(spec.function, bars, spec.params(), n_cuts=12)
    assert report.ok, report.first_mismatch
    assert len(report.cuts) >= 2


def test_lookahead_check_on_tiny_data_is_a_no_op():
    assert check_no_lookahead(cheating_strategy, random_bars(3), {}).ok is True


# ---------------------------------------------------------------- test tracker


def test_tracker_is_append_only_and_counts_tests(tmp_path):
    tracker = TestTracker(tmp_path / "sub" / "tracker.jsonl")
    assert tracker.records() == [] and tracker.total_tests() == 0
    first = tracker.append(kind=KIND_LEGACY, family="arah harian", n_tests=289, note="lama", now=NOW)
    before = tracker.path.read_bytes()
    second = tracker.append(kind=KIND_BACKTEST, family="breakout", n_tests=1, strategy="x", hypothesis="h", now=NOW)
    tracker.append(kind=KIND_WALK_FORWARD, family="breakout", n_tests=1, now=NOW, metrics={"sharpe": float("nan")})
    assert tracker.path.read_bytes().startswith(before)  # baris lama tidak disentuh
    assert [first["id"], second["id"]] == ["T000001", "T000002"]
    assert first["recorded_at"] == "2026-12-29T09:00:00+00:00"
    assert tracker.total_tests() == 291
    assert tracker.total_tests("breakout") == 2
    assert tracker.families() == {"arah harian": 289, "breakout": 2}
    lines = tracker.path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3
    assert json.loads(lines[2])["metrics"] == {"sharpe": None}  # NaN disimpan sebagai null, JSON tetap sah


def test_tracker_refuses_bad_records_and_broken_files(tmp_path):
    tracker = TestTracker(tmp_path / "tracker.jsonl")
    for bad in (
        {"kind": "coba-coba", "family": "x", "n_tests": 1},
        {"kind": KIND_BACKTEST, "family": "  ", "n_tests": 1},
        {"kind": KIND_BACKTEST, "family": "x", "n_tests": -1},
        {"kind": KIND_BACKTEST, "family": "x", "n_tests": 1.5},
        {"kind": KIND_BACKTEST, "family": "x", "n_tests": True},
    ):
        with pytest.raises(TrackerError):
            tracker.append(**bad)
    assert not tracker.path.exists()
    tracker.append(kind=KIND_BACKTEST, family="x", n_tests=1)
    with tracker.path.open("a", encoding="utf-8") as handle:
        handle.write("{rusak\n")
    # Baris rusak tidak boleh dilewati diam-diam: jumlah pengujian akan terhitung kurang.
    with pytest.raises(TrackerError, match="baris 2"):
        tracker.total_tests()
    with pytest.raises(TrackerError):
        tracker.append(kind=KIND_BACKTEST, family="x", n_tests=1)
    other = TestTracker(tmp_path / "lain.jsonl")
    other.path.write_text('{"bukan": "catatan"}\n', encoding="utf-8")
    with pytest.raises(TrackerError, match="bukan catatan"):
        other.records()


def test_opening_holdout_is_recorded_before_permit_is_given(tmp_path):
    tracker = TestTracker(tmp_path / "tracker.jsonl")
    with pytest.raises(TrackerError, match="alasan"):
        tracker.open_holdout("  ", "strategi x", family="x")
    with pytest.raises(TrackerError):
        tracker.open_holdout("evaluasi final", "", family="x")
    assert tracker.holdout_openings() == []
    permit = tracker.open_holdout("evaluasi final setelah lolos validasi", "strategi x 60m", family="x", now=NOW)
    records = tracker.records()
    assert permit.record_id == records[0]["id"]
    assert records[0]["kind"] == KIND_HOLDOUT_OPEN
    assert records[0]["n_tests"] == 0
    assert "PEMBUKAAN HOLDOUT" in records[0]["note"] and "evaluasi final" in records[0]["note"]
    assert len(tracker.holdout_openings()) == 1


# ---------------------------------------------------------------- checklist

GOOD = {
    "lookahead_ok": True,
    "fee_rate": 0.0005,
    "slippage_rate": 0.0002,
    "n_trades": 400,
    "mean_trade_return_pct": 0.05,
    "p_value": 0.001,
    "n_tests": 10,
    "n_periods": 5,
    "positive_share": 0.8,
    "top_share": 0.3,
    "has_tests": True,
    "has_docs": True,
}


def status_of(checklist, name: str) -> str:
    return next(item.status for item in checklist.items if item.name == name)


def test_checklist_passes_only_when_every_item_passes():
    checklist = evaluate_checklist(**GOOD)
    assert checklist.verdict == VERDICT_OK
    assert [item.status for item in checklist.items] == [PASS] * 7
    assert checklist.to_dict()["verdict"] == VERDICT_OK
    # Tes dan dokumentasi yang belum dikonfirmasi manusia menahan kesimpulan.
    unconfirmed = evaluate_checklist(**{**GOOD, "has_tests": None, "has_docs": None})
    assert status_of(unconfirmed, "Ada tes") == MANUAL
    assert unconfirmed.verdict == VERDICT_NO


@pytest.mark.parametrize(
    ("change", "item", "status", "verdict"),
    [
        ({"lookahead_ok": False}, "Tanpa look-ahead", FAIL, VERDICT_NO),
        ({"lookahead_ok": None}, "Tanpa look-ahead", MANUAL, VERDICT_NO),
        ({"fee_rate": 0.0001}, "Biaya realistis", FAIL, VERDICT_NO),
        ({"slippage_rate": 0.0}, "Biaya realistis", FAIL, VERDICT_NO),
        ({"n_trades": 29}, "Trade cukup", FAIL, VERDICT_NO),
        ({"n_trades": 30}, "Trade cukup", WARN, VERDICT_OK),
        ({"n_trades": 99}, "Trade cukup", WARN, VERDICT_OK),
        ({"n_trades": 100}, "Trade cukup", PASS, VERDICT_OK),
        ({"mean_trade_return_pct": -0.01}, "Signifikan setelah koreksi", FAIL, VERDICT_NO),
        ({"mean_trade_return_pct": float("nan")}, "Signifikan setelah koreksi", FAIL, VERDICT_NO),
        ({"n_tests": 49}, "Signifikan setelah koreksi", PASS, VERDICT_OK),
        ({"n_tests": 51}, "Signifikan setelah koreksi", FAIL, VERDICT_NO),  # 0,001 x 51 = 0,051, di atas batas
        ({"n_periods": 2}, "Stabil lintas periode", FAIL, VERDICT_NO),
        ({"positive_share": 0.6}, "Stabil lintas periode", FAIL, VERDICT_NO),
        ({"top_share": 0.7}, "Stabil lintas periode", WARN, VERDICT_OK),
        ({"has_tests": False}, "Ada tes", FAIL, VERDICT_NO),
        ({"has_docs": False}, "Ada dokumentasi", FAIL, VERDICT_NO),
    ],
)
def test_checklist_items(change, item, status, verdict):
    checklist = evaluate_checklist(**{**GOOD, **change})
    assert status_of(checklist, item) == status
    assert checklist.verdict == verdict


def test_checklist_thresholds_can_be_changed():
    strict = ChecklistRules(min_trades=500, alpha=0.005)
    checklist = evaluate_checklist(**GOOD, rules=strict)
    assert status_of(checklist, "Trade cukup") == FAIL
    assert status_of(checklist, "Signifikan setelah koreksi") == FAIL  # 0,001 x 10 = 0,01, di atas 0,005
    relaxed = ChecklistRules(min_trades=10, comfortable_trades=15, min_periods=2)
    loose = evaluate_checklist(**{**GOOD, "n_trades": 20, "n_periods": 2}, rules=relaxed)
    assert loose.verdict == VERDICT_OK


# ---------------------------------------------------------------- runner: setiap pengujian tercatat


@pytest.fixture()
def tracker(tmp_path):
    return TestTracker(tmp_path / "tracker.jsonl")


def test_run_strategy_records_one_test_with_trades_costs_and_count(tracker):
    bars = random_bars(3000, seed=4)
    spec = get_strategy("donchian_breakout")
    report = run_strategy(
        bars,
        spec,
        {"entry_period": 30},
        CONFIG,
        tracker,
        family="breakout",
        hypothesis="menutup biaya",
        minutes=60,
        now=NOW,
    )
    records = tracker.records()
    assert len(records) == 1
    record = records[0]
    assert record == report.record
    assert record["kind"] == KIND_BACKTEST and record["n_tests"] == 1
    assert record["strategy"] == "donchian_breakout" and record["hypothesis"] == "menutup biaya"
    assert record["params"]["entry_period"] == 30 and record["params"]["exit_period"] == 10
    assert record["n_trades"] == report.result.n_trades > 20
    assert record["total_cost"] == pytest.approx(report.summary["total_cost"]) and record["total_cost"] > 0
    assert record["fee_rate"] == 0.0005 and record["slippage_rate"] == 0.0002
    assert record["timeframe_minutes"] == 60
    assert record["data_start"].startswith("2024-01-01")
    assert record["touches_holdout"] is False and record["holdout_permit"] is None
    assert record["verdict"] == report.checklist.verdict == VERDICT_NO  # jalan acak: tidak boleh lolos
    assert report.summary["family_tests"] == 1 and report.summary["all_tests"] == 1
    assert report.lookahead.ok


def test_each_run_raises_the_test_count_and_the_correction(tracker):
    bars = random_bars(1500, seed=4)
    spec = get_strategy("donchian_breakout")
    tracker.append(kind=KIND_LEGACY, family="lain", n_tests=100, now=NOW)
    reports = [
        run_strategy(bars, spec, {"entry_period": n}, CONFIG, tracker, family="breakout", hypothesis="h", now=NOW)
        for n in (10, 20, 30)
    ]
    assert [r.summary["family_tests"] for r in reports] == [1, 2, 3]
    assert [r.summary["all_tests"] for r in reports] == [101, 102, 103]
    assert tracker.total_tests("breakout") == 3
    last = reports[-1].summary
    assert last["p_adjusted"] == pytest.approx(min(1.0, last["p_value"] * 3))
    assert last["p_adjusted_all"] == pytest.approx(min(1.0, last["p_value"] * 103))


def always_long(bars: pd.DataFrame, params: Mapping[str, Any]) -> pd.DataFrame:
    """Selalu LONG dengan stop 10% di bawah harga tutup. Tidak mengintip; untung hanya bila harga memang naik."""
    out = empty_signals(bars.index)
    out["side"] = np.int8(1)
    out["stop"] = bars["close"] * 0.9
    return out


def test_checklist_significance_uses_all_tests_of_the_family(tmp_path):
    """Hasil yang signifikan bila diuji sekali harus gagal bila keluarganya sudah diuji sangat banyak kali."""
    rng = np.random.default_rng(11)
    close = 30_000.0 * np.exp(np.cumsum(rng.normal(0.0003, 0.004, 2500)))  # harga sengaja dibuat cenderung naik
    open_ = np.r_[close[0], close[:-1]]
    bars = pd.DataFrame(
        {
            "open_time": T0 + np.arange(close.size, dtype="int64") * HOUR,
            "open": open_,
            "high": np.maximum(open_, close) * 1.0005,
            "low": np.minimum(open_, close) * 0.9995,
            "close": close,
            "volume": 1.0,
        }
    )
    spec = StrategySpec("always_long", always_long, {}, "Selalu LONG (untuk tes).")
    config = dataclasses.replace(CONFIG, max_hold_bars=12)
    item = "Signifikan setelah koreksi"

    fresh = TestTracker(tmp_path / "baru.jsonl")
    first = run_strategy(bars, spec, None, config, fresh, family="tren", hypothesis="h", now=NOW)
    p_value = first.summary["p_value"]
    assert 0.0 < p_value < 0.05 and first.summary["n_trades"] >= 100
    assert status_of(first.checklist, item) == PASS

    crowded = TestTracker(tmp_path / "ramai.jsonl")
    crowded.append(kind=KIND_LEGACY, family="tren", n_tests=99, now=NOW)  # p sekitar 0,0015 x 100 = 0,15
    second = run_strategy(bars, spec, None, config, crowded, family="tren", hypothesis="h", now=NOW)
    assert second.summary["p_value"] == pytest.approx(p_value)
    assert second.summary["family_tests"] == 100
    assert second.summary["p_adjusted"] == pytest.approx(p_value * 100) and second.summary["p_adjusted"] > 0.05
    assert status_of(second.checklist, item) == FAIL
    assert second.checklist.verdict == VERDICT_NO


def test_run_without_hypothesis_or_with_cheating_strategy_is_refused_and_not_recorded(tracker):
    bars = random_bars(600, seed=4)
    spec = get_strategy("donchian_breakout")
    with pytest.raises(ValueError, match="hypothesis"):
        run_strategy(bars, spec, None, CONFIG, tracker, family="x", hypothesis="   ")
    with pytest.raises(LookaheadError, match="masa depan"):
        run_strategy(bars, CHEAT, None, CONFIG, tracker, family="x", hypothesis="curang")
    with pytest.raises(KeyError):
        run_strategy(bars, spec, {"salah_ketik": 1}, CONFIG, tracker, family="x", hypothesis="h")
    assert tracker.records() == []


def test_cheating_strategy_would_look_profitable_if_not_caught():
    """Alasan penjaganya ada: tanpa uji potong data, strategi curang tampak sangat bagus di backtest."""
    from numora_quant._quant_core_calculation._3_backtest_n_optimizing.engine import run_backtest
    from numora_quant._quant_core_calculation._3_backtest_n_optimizing.metrics import summarize

    bars = random_bars(3000, seed=4)
    cheat = summarize(run_backtest(bars, CHEAT.signals(bars), dataclasses.replace(CONFIG, max_hold_bars=1)))
    assert cheat["n_trades"] > 100
    # Eksekusi di open t+1 saja tidak cukup: sinyal yang mengintip close t+1 tetap menang jauh di atas kebetulan.
    assert cheat["win_rate_pct"] > 70


def test_holdout_run_needs_permit_and_is_marked_in_tracker(tracker):
    bars = random_bars(600, seed=4, start=PROJECT_HOLDOUT.start_ms)
    spec = get_strategy("donchian_breakout")
    with pytest.raises(HoldoutError):
        run_strategy(bars, spec, None, CONFIG, tracker, family="x", hypothesis="h")
    assert tracker.records() == []
    permit = tracker.open_holdout("evaluasi final", "donchian 60m", family="x", now=NOW)
    config = dataclasses.replace(CONFIG, permit=permit)
    report = run_strategy(bars, spec, None, config, tracker, family="x", hypothesis="h", now=NOW)
    assert report.record["touches_holdout"] is True
    assert report.record["holdout_permit"] == permit.record_id
    assert [r["kind"] for r in tracker.holdout_openings()] == [KIND_HOLDOUT_OPEN, KIND_BACKTEST]
    assert "HOLDOUT" in format_report(report)


def test_run_walk_forward_records_one_test_and_the_search_size(tracker):
    bars = random_bars(24 * 120, seed=11)
    folds = make_folds(T0, T0 + 120 * DAY, train_days=40, test_days=20)
    spec = get_strategy("donchian_breakout")
    report = run_walk_forward(
        bars,
        spec,
        GRID,
        CONFIG,
        folds,
        tracker,
        family="breakout",
        hypothesis="h",
        min_train_trades=5,
        minutes=60,
        now=NOW,
    )
    record = tracker.records()[0]
    assert record["kind"] == KIND_WALK_FORWARD
    assert record["n_tests"] == 1
    assert record["n_configs"] == 6 and record["n_train_runs"] == 24 and record["n_folds"] == 4
    assert record["params"] == {"entry_period": [10, 20, 40], "atr_mult": [1.5, 3.0]}
    assert len(record["folds"]) == 4 and "params" in record["folds"][0]
    assert record["data_start"].startswith("2024-02-10")  # awal jendela uji pertama, bukan awal data latih
    assert record["n_trades"] == report.result.n_trades
    assert report.walk_forward is not None
    text = format_report(report, title="judul")
    for needle in ("Jumlah trade", "Biaya total", "Jumlah pengujian", "Walk-forward", "Per lipatan", "Kesimpulan"):
        assert needle in text
    json.dumps(record)  # catatan harus bisa disimpan sebagai JSON


def test_report_always_states_trades_costs_and_test_count(tracker):
    bars = random_bars(3000, seed=4)
    report = run_strategy(
        bars, get_strategy("donchian_breakout"), None, CONFIG, tracker, family="breakout", hypothesis="h", now=NOW
    )
    text = format_report(report)
    assert f"Jumlah trade            : {report.result.n_trades:,}" in text
    assert "Biaya total" in text and "fee" in text and "slippage" in text and "funding" in text
    assert "Jumlah pengujian        : 1 di keluarga ini, 1 di seluruh tracker" in text
    assert "Per tahun" in text and "Checklist kelayakan" in text
    assert "BELUM LAYAK" in text
    assert "bukan janji" in text
    assert not math.isnan(report.summary["p_adjusted"])
