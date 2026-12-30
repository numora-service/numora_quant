"""Live engine: harus menghasilkan trade yang sama persis dengan mesin backtest, candle demi candle."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.features.incremental.bar import Bar
from numora_quant._quant_core_calculation._2_strategy.risk import RiskConfig
from numora_quant._quant_core_calculation._2_strategy.strategies import get_strategy
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.engine import BacktestConfig, run_backtest
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tests._helpers import FILTERS, random_bars
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.engine import (
    EVENT_BAR,
    EVENT_ENTRY,
    EVENT_EXIT,
    EVENT_KILL,
    EVENT_REJECTED,
    EVENT_SIGNAL,
    EngineConfig,
    EngineGapError,
    EngineStateError,
    LiveEngine,
)
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.replay import replay_bars

from ._helpers import HOUR, MINUTE, T0, flat_bar, gappy_bars, random_signal_table, scripted_spec, to_bars


def _config(**overrides):
    values = {"filters": FILTERS, "timeframe_minutes": 60, "base_minutes": 60, "max_history": None}
    values.update(overrides)
    return EngineConfig(**values)


def _assert_same(live, backtest):
    pd.testing.assert_frame_equal(live.trades, backtest.trades, check_exact=True)
    pd.testing.assert_frame_equal(live.equity, backtest.equity, check_exact=True)
    for name in (
        "rejections",
        "entry_signals",
        "ignored_in_position",
        "kill_switch_ms",
        "initial_equity",
        "final_equity",
        "start_ms",
        "end_ms",
        "bar_ms",
        "n_bars",
        "fee_rate",
        "slippage_rate",
    ):
        assert getattr(live, name) == getattr(backtest, name), name


def _table(entries, bars):
    """Tabel sinyal berskenario: `entries[i]` mengisi baris candle strategi ke-i."""
    table = pd.DataFrame(
        {"side": 0, "stop": np.nan, "take_profit": np.nan, "exit_long": False, "exit_short": False},
        index=pd.Index([b.open_time for b in bars], name="open_time"),
    )
    for index, values in entries.items():
        for column, value in values.items():
            table.loc[bars[index].open_time, column] = value
    return table


# ---------------------------------------------------------------------- paritas dengan backtest
PARITY_CASES = [
    (seed, max_hold, risk)
    for seed in range(5)
    for max_hold, risk in (
        (None, RiskConfig()),
        (3, RiskConfig(max_drawdown=0.012, risk_per_trade=0.01, max_consecutive_losses=50, daily_loss_limit=0.012)),
    )
]


@pytest.fixture(scope="module")
def parity_runs():
    runs = []
    for seed, max_hold, risk in PARITY_CASES:
        bars = gappy_bars(140, seed=seed)
        spec = scripted_spec(random_signal_table(bars, seed=seed))
        backtest = run_backtest(
            bars, spec.signals(bars), BacktestConfig(filters=FILTERS, risk=risk, bar_ms=HOUR, max_hold_bars=max_hold)
        )
        live = replay_bars(LiveEngine(spec, {}, _config(risk=risk, max_hold_bars=max_hold)), bars)
        runs.append((live, backtest))
    return runs


def test_parity_with_backtest_on_random_scenarios(parity_runs):
    for live, backtest in parity_runs:
        _assert_same(live, backtest)


def test_parity_scenarios_cover_every_exit_path(parity_runs):
    """Paritas di atas hanya berarti bila semua jalur benar-benar terjadi di datanya."""
    reasons, rejections, kills, trades = set(), set(), 0, 0
    for _, backtest in parity_runs:
        reasons |= set(backtest.trades["exit_reason"])
        rejections |= set(backtest.rejections)
        kills += backtest.kill_switch_ms is not None
        trades += backtest.n_trades
    assert reasons == {"STOP", "STOP_GAP", "TAKE_PROFIT", "SIGNAL", "TIME", "END"}
    assert {"KILL_SWITCH", "MAX_CONSECUTIVE_LOSSES"} <= rejections
    assert kills >= 1 and trades > 60
    assert sum(b.ignored_in_position for _, b in parity_runs) > 0


@pytest.mark.parametrize(
    ("name", "params"),
    [("donchian_breakout", {"entry_period": 8, "exit_period": 4}), ("random_entry", {"probability": 0.15})],
)
def test_parity_with_registered_strategies(name, params):
    spec = get_strategy(name)
    bars = random_bars(110, seed=4, vol=0.01)
    backtest = run_backtest(
        bars, spec.signals(bars, params), BacktestConfig(filters=FILTERS, bar_ms=HOUR, max_hold_bars=6)
    )
    live = replay_bars(LiveEngine(spec, params, _config(max_hold_bars=6)), bars)
    assert backtest.n_trades >= 5
    _assert_same(live, backtest)


def test_bounded_history_gives_same_result_when_strategy_needs_no_lookback():
    bars = gappy_bars(140, seed=1)
    spec = scripted_spec(random_signal_table(bars, seed=1))
    full = LiveEngine(spec, {}, _config())
    short = LiveEngine(spec, {}, _config(max_history=7))
    _assert_same(replay_bars(short, bars), replay_bars(full, bars))
    assert full.history_length == 140 and short.history_length == 7
    assert short.history()["open_time"].tolist() == bars["open_time"].tolist()[-7:]
    assert short.history()["close"].tolist() == bars["close"].tolist()[-7:]
    assert list(full.history().columns) == ["open_time", "open", "high", "low", "close", "volume", "taker_buy_base"]
    assert full.history()["open_time"].dtype == "int64"


def test_history_grows_past_initial_capacity():
    bars = to_bars(gappy_bars(1030, seed=2, step=MINUTE))
    engine = LiveEngine(scripted_spec(_table({}, bars[:1])), {}, _config(timeframe_minutes=1, base_minutes=1))
    assert engine.warmup(bars) == 1030
    assert engine.history()["open_time"].tolist() == [b.open_time for b in bars]
    assert engine.history()["high"].tolist() == [b.high for b in bars]


# ---------------------------------------------------------------------- urutan kejadian di satu candle
def _flat(n, step=HOUR, price=100.0):
    return [flat_bar(T0 + i * step, price) for i in range(n)]


def test_signal_executes_at_next_open_not_at_signal_close():
    bars = _flat(4)
    bars[1] = Bar(T0 + HOUR, 100.0, 103.0, 100.0, 103.0, 1.0)  # sinyal muncul di tutup candle ini (103)
    bars[2] = Bar(T0 + 2 * HOUR, 101.0, 101.0, 101.0, 101.0, 1.0)  # harus terisi di harga buka ini (101)
    engine = LiveEngine(scripted_spec(_table({1: {"side": 1, "stop": 90.0}}, bars)), {}, _config())
    assert [e["type"] for e in engine.on_bar(bars[0])] == [EVENT_BAR]
    assert engine.on_bar(bars[0]) == []  # candle ganda diabaikan
    events = engine.on_bar(bars[1])
    assert [e["type"] for e in events] == [EVENT_BAR, EVENT_SIGNAL]
    assert events[1]["side"] == 1 and events[1]["signal_time"] == T0 + 2 * HOUR and events[1]["take_profit"] is None
    assert engine.broker.position is None and engine.status()["pending_signal"] is True
    events = engine.on_bar(bars[2])
    assert [e["type"] for e in events] == [EVENT_ENTRY, EVENT_BAR]
    entry = events[0]
    assert entry["time_ms"] == T0 + 2 * HOUR and entry["ref_price"] == 101.0
    assert entry["fill_price"] == pytest.approx(101.0 * 1.0002) and entry["side"] == "LONG"
    assert entry["signal_time"] == T0 + 2 * HOUR and entry["take_profit"] is None
    assert engine.status()["pending_signal"] is False
    json.dumps(events, allow_nan=False)


def test_events_are_json_safe_and_exit_event_is_the_trade_row():
    bars = _flat(4)
    bars[2] = flat_bar(T0 + 2 * HOUR, 100.0, low=94.0)
    engine = LiveEngine(scripted_spec(_table({0: {"side": 1, "stop": 95.0}}, bars)), {}, _config())
    events = [e for bar in bars for e in engine.on_bar(bar)]
    json.dumps(events, allow_nan=False)
    exits = [e for e in events if e["type"] == EVENT_EXIT]
    assert len(exits) == 1
    assert exits[0]["exit_reason"] == "STOP" and exits[0]["time_ms"] == exits[0]["exit_time"] == T0 + 3 * HOUR - 1
    assert exits[0]["take_profit"] is None and exits[0]["net_pnl"] == engine.trades[0]["net_pnl"]
    bar_events = [e for e in events if e["type"] == EVENT_BAR]
    assert [e["open_time"] for e in bar_events] == [b.open_time for b in bars]
    assert bar_events[2]["equity"] == engine.equity_curve[2][1] and bar_events[2]["low"] == 94.0
    assert bar_events[0]["taker_buy_base"] is None


def test_rejected_entry_is_reported_and_counted():
    bars = _flat(3)
    engine = LiveEngine(scripted_spec(_table({0: {"side": -1, "stop": 100.0000001}}, bars)), {}, _config())
    events = [e for bar in bars for e in engine.on_bar(bar)]
    rejected = [e for e in events if e["type"] == EVENT_REJECTED]
    assert len(rejected) == 1 and rejected[0]["side"] == "SHORT" and rejected[0]["time_ms"] == T0 + HOUR
    assert rejected[0]["reasons"] == list(engine.rejections) and sum(engine.rejections.values()) == 1
    assert engine.entry_signals == 1 and engine.broker.position is None and not engine.trades


def test_every_order_goes_through_the_risk_engine(monkeypatch):
    bars = gappy_bars(60, seed=3)
    engine = LiveEngine(scripted_spec(random_signal_table(bars, seed=3)), {}, _config())
    calls = []
    original = engine.risk.evaluate

    def spy(intent, account):
        calls.append(intent)
        return original(intent, account)

    monkeypatch.setattr(engine.risk, "evaluate", spy)
    result = replay_bars(engine, bars)
    opens = [c for c in calls if not c.reduce_only]
    closes = [c for c in calls if c.reduce_only]
    assert len(closes) == result.n_trades >= 3
    assert len(opens) == result.entry_signals
    assert all(c.stop_price is not None and c.stop_price > 0 for c in opens)
    assert all(c.symbol == "BTCUSDT" for c in calls)


def test_close_refused_by_risk_engine_is_a_hard_error(monkeypatch):
    bars = _flat(3)
    engine = LiveEngine(
        scripted_spec(_table({0: {"side": 1, "stop": 90.0}, 1: {"exit_long": True}}, bars)), {}, _config()
    )
    engine.on_bar(bars[0])
    engine.on_bar(bars[1])
    original = engine.risk.evaluate
    monkeypatch.setattr(
        engine.risk, "evaluate", lambda i, a: original(i, a).__class__(**{**original(i, a).__dict__, "approved": False})
    )
    with pytest.raises(RuntimeError, match="ditolak"):
        engine.on_bar(bars[2])


# ---------------------------------------------------------------------- timeframe strategi di atas candle dasar
def test_one_minute_base_checks_stop_inside_the_strategy_candle():
    bars = _flat(60, step=MINUTE)
    bars[22] = flat_bar(T0 + 22 * MINUTE, 100.0, low=94.0)  # stop tersentuh di menit ke-22
    table = _table({0: {"side": 1, "stop": 95.0}}, [flat_bar(T0), flat_bar(T0 + 15 * MINUTE)])
    engine = LiveEngine(scripted_spec(table), {}, _config(timeframe_minutes=15, base_minutes=1))
    events = [e for bar in bars for e in engine.on_bar(bar)]
    trade = engine.trades[0]
    assert trade["signal_time"] == trade["entry_time"] == T0 + 15 * MINUTE  # buka menit pertama candle berikutnya
    assert trade["exit_time"] == T0 + 23 * MINUTE - 1 and trade["exit_reason"] == "STOP" and trade["exit_ref"] == 95.0
    assert trade["bars_held"] == 0  # keluar di candle strategi yang sama dengan saat masuk
    assert [e["time_ms"] for e in events if e["type"] == EVENT_BAR] == [T0 + k * 15 * MINUTE - 1 for k in (1, 2, 3, 4)]
    result = engine.result()
    assert result.n_bars == 4 and result.bar_ms == 15 * MINUTE
    assert result.start_ms == T0 and result.end_ms == T0 + 60 * MINUTE
    assert result.equity["time_ms"].tolist() == [T0 + k * 15 * MINUTE - 1 for k in (1, 2, 3, 4)]


def test_a_decision_is_executed_once_not_on_every_base_candle():
    """Sinyal candle strategi dieksekusi di SATU candle dasar berikutnya. Setelah kena stop di menit ke-16,
    engine tidak boleh masuk lagi di menit ke-17 memakai sinyal yang sama."""
    bars = _flat(30, step=MINUTE)
    bars[16] = flat_bar(T0 + 16 * MINUTE, 100.0, low=94.0)
    table = _table({0: {"side": 1, "stop": 95.0}}, [flat_bar(T0)])
    engine = LiveEngine(scripted_spec(table), {}, _config(timeframe_minutes=15, base_minutes=1))
    events = [e for bar in bars for e in engine.on_bar(bar)]
    assert [e["time_ms"] for e in events if e["type"] == EVENT_ENTRY] == [T0 + 15 * MINUTE]
    assert len(engine.trades) == 1 and engine.trades[0]["exit_time"] == T0 + 17 * MINUTE - 1
    assert engine.broker.position is None and engine.ignored_in_position == 0 and engine.entry_signals == 1


def test_gap_rule_uses_the_base_candle_after_entry():
    bars = _flat(30, step=MINUTE)
    bars[16] = Bar(T0 + 16 * MINUTE, 94.0, 94.0, 93.0, 93.5, 1.0)  # menit kedua setelah masuk: buka di bawah stop
    table = _table({0: {"side": 1, "stop": 95.0}}, [flat_bar(T0)])
    engine = LiveEngine(scripted_spec(table), {}, _config(timeframe_minutes=15, base_minutes=1))
    for bar in bars:
        engine.on_bar(bar)
    assert engine.trades[0]["exit_reason"] == "STOP_GAP" and engine.trades[0]["exit_ref"] == 94.0


def test_time_exit_counts_strategy_candles_and_fires_at_a_strategy_open():
    bars = _flat(75, step=MINUTE)
    table = _table({0: {"side": 1, "stop": 50.0}}, [flat_bar(T0)])
    engine = LiveEngine(scripted_spec(table), {}, _config(timeframe_minutes=15, base_minutes=1, max_hold_bars=2))
    for bar in bars:
        engine.on_bar(bar)
    trade = engine.trades[0]
    assert trade["exit_reason"] == "TIME" and trade["bars_held"] == 2
    assert trade["entry_time"] == T0 + 15 * MINUTE and trade["exit_time"] == T0 + 45 * MINUTE


def test_signal_exit_and_reentry_at_the_same_open():
    bars = _flat(5)
    table = _table({0: {"side": 1, "stop": 90.0}, 1: {"side": -1, "stop": 110.0, "exit_long": True}}, bars)
    engine = LiveEngine(scripted_spec(table), {}, _config())
    events = [e for bar in bars[:3] for e in engine.on_bar(bar)]
    kinds = [e["type"] for e in events if e["type"] in (EVENT_ENTRY, EVENT_EXIT)]
    assert kinds == [EVENT_ENTRY, EVENT_EXIT, EVENT_ENTRY]
    assert engine.trades[0]["exit_reason"] == "SIGNAL" and engine.broker.position.side == -1
    assert engine.ignored_in_position == 0


def test_entry_signal_while_in_position_is_ignored():
    bars = _flat(4)
    table = _table({0: {"side": 1, "stop": 90.0}, 1: {"side": 1, "stop": 90.0}}, bars)
    engine = LiveEngine(scripted_spec(table), {}, _config())
    for bar in bars:
        engine.on_bar(bar)
    assert engine.ignored_in_position == 1 and engine.entry_signals == 1 and engine.broker.position is not None


def test_incomplete_first_strategy_candle_is_not_traded():
    bars = _flat(40, step=MINUTE)[5:]  # mulai di menit ke-5: candle 15 menit pertama tidak lengkap
    table = _table(
        {0: {"side": 1, "stop": 90.0}, 1: {"side": 1, "stop": 90.0}}, [flat_bar(T0), flat_bar(T0 + 15 * MINUTE)]
    )
    engine = LiveEngine(scripted_spec(table), {}, _config(timeframe_minutes=15, base_minutes=1))
    for bar in bars:
        engine.on_bar(bar)
    assert engine.aggregator.dropped == 1 and engine.live_bars == 1
    assert engine.broker.position.entry_time == T0 + 30 * MINUTE  # hanya sinyal candle lengkap kedua yang dipakai


# ---------------------------------------------------------------------- urutan dan mutu candle masuk
def test_duplicate_and_old_candles_are_ignored():
    bars = _flat(4)
    engine = LiveEngine(scripted_spec(_table({}, bars)), {}, _config())
    for bar in (bars[0], bars[1], bars[1], bars[0], bars[2]):
        engine.on_bar(bar)
    assert engine.duplicates == 2 and engine.live_bars == 3 and engine.last_base_time == T0 + 2 * HOUR
    assert engine.status()["duplicates"] == 2


def test_missing_candle_stops_the_engine_without_changing_state():
    bars = _flat(5)
    engine = LiveEngine(scripted_spec(_table({}, bars)), {}, _config())
    engine.on_bar(bars[0])
    before = engine.state_dict()
    with pytest.raises(EngineGapError, match="2 candle hilang"):
        engine.on_bar(bars[3])
    assert engine.state_dict() == before
    engine.on_bar(bars[1])  # candle yang benar masih diterima


@pytest.mark.parametrize(
    "bad",
    [
        Bar(T0, math.nan, 1.0, 1.0, 1.0, 1.0),
        Bar(T0, 1.0, 1.0, 0.0, 1.0, 1.0),
        Bar(T0, 1.0, math.inf, 1.0, 1.0, 1.0),
        Bar(T0, 2.0, 1.5, 1.0, 1.0, 1.0),
        Bar(T0, 2.0, 3.0, 2.5, 2.0, 1.0),
        Bar(T0, 2.0, 3.0, 2.5, 3.0, 1.0),
        Bar(T0, 1.0, 1.0, 1.0, -1.0, 1.0),
    ],
)
def test_bad_prices_rejected(bad):
    engine = LiveEngine(scripted_spec(_table({}, [bad])), {}, _config())
    with pytest.raises(ValueError, match="Candle"):
        engine.on_bar(bad)
    with pytest.raises(ValueError, match="Candle"):
        engine.warmup([bad])
    assert engine.last_base_time is None


# ---------------------------------------------------------------------- pemanasan
def test_warmup_equals_backtest_with_early_signals_removed():
    bars = gappy_bars(120, seed=6)
    table = random_signal_table(bars, seed=6)
    k = 40
    muted = table.copy()
    muted.iloc[:k] = [0, np.nan, np.nan, False, False]
    muted["side"] = muted["side"].astype("int8")
    backtest = run_backtest(
        bars, scripted_spec(muted).signals(bars), BacktestConfig(filters=FILTERS, bar_ms=HOUR, max_hold_bars=4)
    )
    engine = LiveEngine(scripted_spec(table), {}, _config(max_hold_bars=4))
    rows = to_bars(bars)
    assert engine.warmup(rows[:k]) == k
    assert engine.broker.position is None and engine.status()["pending_signal"] is False
    assert not engine.equity_curve and engine.live_bars == 0 and engine.warmup_bars == k
    for i, bar in enumerate(rows[k:]):
        engine.on_bar(bar, final=i == len(rows) - k - 1)
    live = engine.result()
    assert live.n_trades > 5
    pd.testing.assert_frame_equal(live.trades, backtest.trades, check_exact=True)
    assert live.equity["equity"].tolist() == backtest.equity["equity"].tolist()[k:]
    assert live.n_bars == 120 - k and live.start_ms == rows[k].open_time and live.final_equity == backtest.final_equity
    assert engine.history_length == 120


def test_warmup_rules():
    bars = _flat(6)
    engine = LiveEngine(scripted_spec(_table({}, bars)), {}, _config())
    assert engine.warmup([bars[0], bars[0], bars[1]]) == 2 and engine.duplicates == 1
    with pytest.raises(EngineGapError):
        engine.warmup([bars[3]])
    engine.on_bar(bars[2])
    with pytest.raises(RuntimeError, match="warmup"):
        engine.warmup([bars[3]])


def test_warmup_fills_partial_strategy_candle_that_live_candles_complete():
    bars = _flat(30, step=MINUTE)
    table = _table(
        {0: {"side": 1, "stop": 90.0}, 1: {"side": 1, "stop": 90.0}}, [flat_bar(T0), flat_bar(T0 + 15 * MINUTE)]
    )
    engine = LiveEngine(scripted_spec(table), {}, _config(timeframe_minutes=15, base_minutes=1))
    assert engine.warmup(bars[:20]) == 1  # candle pertama lengkap, candle kedua baru 5 menit
    for bar in bars[20:]:
        engine.on_bar(bar)
    assert engine.live_bars == 1 and engine.history_length == 2 and engine.aggregator.dropped == 0
    assert engine.broker.position is None and engine.status()["pending_signal"] is True  # sinyal candle kedua


# ---------------------------------------------------------------------- penutup
def test_final_closes_position_and_locks_the_engine():
    bars = _flat(4)
    engine = LiveEngine(
        scripted_spec(_table({0: {"side": 1, "stop": 90.0}, 3: {"side": 1, "stop": 90.0}}, bars)), {}, _config()
    )
    for bar in bars[:3]:
        engine.on_bar(bar)
    events = engine.on_bar(bars[3], final=True)
    assert [e["type"] for e in events][0] == EVENT_EXIT and engine.trades[0]["exit_reason"] == "END"
    assert engine.trades[0]["exit_time"] == T0 + 4 * HOUR - 1
    assert engine.status()["pending_signal"] is False and engine.state_dict()["finished"] is True
    assert engine.result().final_equity == engine.broker.cash
    with pytest.raises(RuntimeError, match="final"):
        engine.on_bar(flat_bar(T0 + 4 * HOUR))


def test_final_in_the_middle_of_a_strategy_candle_still_reports_final_equity():
    bars = _flat(20, step=MINUTE)
    table = _table({0: {"side": 1, "stop": 90.0}}, [flat_bar(T0)])
    engine = LiveEngine(scripted_spec(table), {}, _config(timeframe_minutes=15, base_minutes=1))
    for i, bar in enumerate(bars):
        engine.on_bar(bar, final=i == 19)
    result = engine.result()
    assert result.equity["time_ms"].tolist() == [T0 + 15 * MINUTE - 1, T0 + 20 * MINUTE - 1]
    assert result.final_equity == result.equity["equity"].iloc[-1] == engine.broker.cash < 10_000.0
    assert result.n_bars == 1 and result.n_trades == 1


def test_result_before_any_candle_is_empty():
    engine = LiveEngine(scripted_spec(_table({}, [flat_bar(T0)])), {}, _config(initial_equity=2_500.0))
    result = engine.result()
    assert result.n_trades == 0 and result.n_bars == 0 and len(result.equity) == 0
    assert result.final_equity == result.initial_equity == 2_500.0 and result.start_ms == result.end_ms == 0
    assert result.kill_switch_ms is None and result.touches_holdout is False
    engine.warmup(_flat(3))
    assert engine.result().end_ms == 0  # pemanasan bukan candle live


# ---------------------------------------------------------------------- kill switch
def test_kill_file_blocks_entries_and_is_reported_once(tmp_path):
    bars = _flat(8)
    kill = tmp_path / "KILL"
    table = _table({i: {"side": 1, "stop": 90.0} for i in (1, 3, 5)}, bars)
    table.loc[bars[4].open_time, "exit_long"] = True
    engine = LiveEngine(scripted_spec(table), {}, _config(), kill_file=kill)
    events = [e for bar in bars[:2] for e in engine.on_bar(bar)]
    kill.write_text("")
    events += [e for bar in bars[2:5] for e in engine.on_bar(bar)]
    kills = [e for e in events if e["type"] == EVENT_KILL]
    assert len(kills) == 1 and kills[0]["time_ms"] == T0 + 3 * HOUR - 1 and kills[0]["reason"] == "KILL_FILE"
    assert [e["reasons"] for e in events if e["type"] == EVENT_REJECTED] == [["KILL_SWITCH"], ["KILL_SWITCH"]]
    assert engine.result().kill_switch_ms == T0 + 3 * HOUR - 1 and not engine.trades
    assert engine.status()["risk"]["kill_active"] is True
    kill.unlink()
    events = [e for bar in bars[5:] for e in engine.on_bar(bar)]
    assert [e["type"] for e in events if e["type"] in (EVENT_ENTRY, EVENT_KILL)] == [EVENT_ENTRY]
    assert engine.result().kill_switch_ms is None
    kill.write_text("")
    assert [e["type"] for e in engine.on_bar(flat_bar(T0 + 8 * HOUR)) if e["type"] == EVENT_KILL] == [EVENT_KILL]


def test_kill_file_does_not_block_closing_a_position(tmp_path):
    bars = _flat(4)
    kill = tmp_path / "KILL"
    table = _table({0: {"side": 1, "stop": 90.0}, 2: {"exit_long": True}}, bars)
    engine = LiveEngine(scripted_spec(table), {}, _config(), kill_file=kill)
    engine.on_bar(bars[0])
    engine.on_bar(bars[1])
    kill.write_text("")
    engine.on_bar(bars[2])
    assert engine.broker.position is not None  # kill switch tidak menutup posisi dengan sendirinya
    engine.on_bar(bars[3])
    assert engine.trades[0]["exit_reason"] == "SIGNAL"


def test_drawdown_kill_switch_event_carries_reason_and_time():
    bars = _flat(6)
    bars[2] = Bar(T0 + 2 * HOUR, 30.0, 100.0, 30.0, 50.0, 1.0)  # dibuka di bawah stop: rugi lebih dari 1%
    table = _table({0: {"side": 1, "stop": 40.0}}, bars)
    risk = RiskConfig(max_drawdown=0.01, risk_per_trade=0.01, daily_loss_limit=0.01)
    engine = LiveEngine(scripted_spec(table), {}, _config(risk=risk))
    events = [e for bar in bars for e in engine.on_bar(bar)]
    kills = [e for e in events if e["type"] == EVENT_KILL]
    assert len(kills) == 1 and kills[0]["reason"] == "MAX_DRAWDOWN" and kills[0]["time_ms"] == T0 + 3 * HOUR - 1
    assert "puncak" in kills[0]["detail"]
    assert engine.result().kill_switch_ms == T0 + 3 * HOUR - 1


# ---------------------------------------------------------------------- simpan dan lanjut
def _resume_at(spec, config, rows, cut, kill_file=None):
    """Jalankan sampai `cut`, simpan lewat JSON, lanjutkan di engine baru. Mengembalikan engine kedua."""
    first = LiveEngine(spec, {}, config, kill_file=kill_file)
    for bar in rows[:cut]:
        first.on_bar(bar)
    state = json.loads(json.dumps(first.state_dict(), allow_nan=False))
    trades = json.loads(
        json.dumps(
            [{k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in t.items()} for t in first.trades]
        )
    )
    second = LiveEngine(spec, {}, config, kill_file=kill_file)
    second.load_state_dict(state, history=to_bars(first.history()), trades=trades, equity=list(first.equity_curve))
    for i, bar in enumerate(rows[cut:]):
        second.on_bar(bar, final=cut + i == len(rows) - 1)
    return second


@pytest.mark.parametrize("cut", [1, 17, 33, 58, 59, 60, 61, 95, 119])
def test_save_and_resume_equals_uninterrupted_run(cut):
    bars = gappy_bars(120, seed=8)
    spec = scripted_spec(random_signal_table(bars, seed=8, entry_prob=0.3))
    risk = RiskConfig(max_consecutive_losses=2)
    config = _config(max_hold_bars=3, risk=risk)
    whole = replay_bars(LiveEngine(spec, {}, config), bars)
    resumed = _resume_at(spec, config, to_bars(bars), cut)
    assert whole.n_trades > 10
    _assert_same(resumed.result(), whole)


@pytest.mark.parametrize("cut", [7, 15, 16, 44, 45, 46, 100])
def test_save_and_resume_with_one_minute_base(cut):
    bars = gappy_bars(240, seed=10, step=MINUTE, vol=0.004)
    strategy_times = [T0 + k * 15 * MINUTE for k in range(16)]
    frame = pd.DataFrame({"open_time": strategy_times, "close": 30_000.0})
    spec = scripted_spec(random_signal_table(frame, seed=10, entry_prob=0.7))
    config = _config(timeframe_minutes=15, base_minutes=1, max_hold_bars=2, max_history=5)
    whole = replay_bars(LiveEngine(spec, {}, config), bars)
    resumed = _resume_at(spec, config, to_bars(bars), cut)
    assert whole.n_trades >= 3
    _assert_same(resumed.result(), whole)
    assert resumed.history_length == 5


def test_state_dict_is_small_and_complete():
    bars = gappy_bars(60, seed=8)
    engine = LiveEngine(scripted_spec(random_signal_table(bars, seed=8)), {}, _config())
    for bar in to_bars(bars)[:40]:
        engine.on_bar(bar)
    state = engine.state_dict()
    text = json.dumps(state, allow_nan=False)
    assert len(text) < 4_000  # riwayat candle, trade, dan kurva ekuitas tidak ikut
    assert state["counters"]["n_trades"] == len(engine.trades) > 0
    assert state["counters"]["live_bars"] == 40 and state["bar_index"] == 40
    assert state["identity"]["strategy"] == "scripted" and state["identity"]["timeframe_minutes"] == 60
    assert state["last_base_time"] == T0 + 39 * HOUR and state["start_ms"] == T0


@pytest.mark.parametrize(
    "change",
    [
        {"timeframe_minutes": 120},
        {"symbol": "ETHUSDT"},
        {"max_hold_bars": 9},
        {"initial_equity": 5_000.0},
        {"risk": RiskConfig(fee_rate=0.0004)},
        {"risk": RiskConfig(slippage_rate=0.0001)},
    ],
)
def test_state_from_a_different_setup_is_rejected(change):
    bars = _flat(3)
    spec = scripted_spec(_table({}, bars))
    engine = LiveEngine(spec, {}, _config())
    engine.on_bar(bars[0])
    other = LiveEngine(spec, {}, _config(**change), kill_file=None)
    other.risk.filters[other.config.symbol] = FILTERS
    with pytest.raises(EngineStateError, match="berbeda"):
        other.load_state_dict(engine.state_dict())


def test_state_from_other_strategy_params_version_or_trade_count_rejected():
    bars = _flat(3)
    spec = get_strategy("random_entry")
    engine = LiveEngine(spec, {"probability": 0.5}, _config())
    engine.on_bar(bars[0])
    state = engine.state_dict()
    with pytest.raises(EngineStateError, match="berbeda"):
        LiveEngine(spec, {"probability": 0.4}, _config()).load_state_dict(state)
    with pytest.raises(EngineStateError, match="berbeda"):
        LiveEngine(get_strategy("donchian_breakout"), {}, _config()).load_state_dict(state)
    with pytest.raises(EngineStateError, match="Versi"):
        LiveEngine(spec, {"probability": 0.5}, _config()).load_state_dict({**state, "version": 0})
    with pytest.raises(EngineStateError, match="Jumlah trade"):
        LiveEngine(spec, {"probability": 0.5}, _config()).load_state_dict(state, trades=[{"x": 1}])
    LiveEngine(spec, {"probability": 0.5}, _config()).load_state_dict(state)


def test_resume_keeps_kill_switch_and_pending_signal(tmp_path):
    bars = _flat(6)
    bars[2] = Bar(T0 + 2 * HOUR, 30.0, 100.0, 30.0, 50.0, 1.0)  # dibuka di bawah stop: rugi lebih dari 1%
    table = _table({0: {"side": 1, "stop": 40.0}, 3: {"side": 1, "stop": 40.0, "take_profit": 400.0}}, bars)
    risk = RiskConfig(max_drawdown=0.01, risk_per_trade=0.01, daily_loss_limit=0.01)
    config = _config(risk=risk)
    resumed = _resume_at(scripted_spec(table), config, bars, 4)
    assert resumed.result().kill_switch_ms == T0 + 3 * HOUR - 1
    assert resumed.rejections["KILL_SWITCH"] == 1  # sinyal tertunda dari candle ke-3 ikut tersimpan lalu ditolak
    assert resumed.entry_signals == 2 and len(resumed.trades) == 1


def test_kill_switch_is_not_announced_again_after_resume():
    bars = _flat(8)
    bars[2] = Bar(T0 + 2 * HOUR, 30.0, 100.0, 30.0, 50.0, 1.0)  # dibuka di bawah stop: rugi lebih dari 1%
    table = _table({0: {"side": 1, "stop": 40.0}}, bars)
    config = _config(risk=RiskConfig(max_drawdown=0.01, risk_per_trade=0.01, daily_loss_limit=0.01))
    first = LiveEngine(scripted_spec(table), {}, config)
    before = [e for bar in bars[:4] for e in first.on_bar(bar)]
    assert [e["type"] for e in before].count(EVENT_KILL) == 1
    state = json.loads(json.dumps(first.state_dict(), allow_nan=False))
    assert state["kill_seen"] is True
    trades = [{k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in t.items()} for t in first.trades]
    second = LiveEngine(scripted_spec(table), {}, config)
    second.load_state_dict(state, history=to_bars(first.history()), trades=trades, equity=list(first.equity_curve))
    after = [e for bar in bars[4:] for e in second.on_bar(bar)]
    assert EVENT_KILL not in [e["type"] for e in after]  # sudah diumumkan sebelum program dimatikan
    assert second.result().kill_switch_ms == T0 + 3 * HOUR - 1


# ---------------------------------------------------------------------- pengaturan dan status
@pytest.mark.parametrize(
    "bad",
    [
        {"initial_equity": 0.0},
        {"initial_equity": math.nan},
        {"max_hold_bars": 0},
        {"max_history": 1},
        {"timeframe_minutes": 50, "base_minutes": 15},
        {"timeframe_minutes": 0},
    ],
)
def test_invalid_config_rejected(bad):
    with pytest.raises(ValueError):
        _config(**bad)


def test_config_lengths_and_unknown_param():
    config = _config(timeframe_minutes=45, base_minutes=5)
    assert config.bar_ms == 45 * MINUTE and config.base_ms == 5 * MINUTE
    with pytest.raises(KeyError, match="tidak dikenal"):
        LiveEngine(get_strategy("random_entry"), {"salah": 1}, _config())


def test_status_reports_position_and_counts():
    bars = _flat(3)
    table = _table({0: {"side": -1, "stop": 110.0, "take_profit": 80.0}}, bars)
    engine = LiveEngine(scripted_spec(table), {}, _config(strategy_id="uji"))
    assert engine.status()["position"] is None and engine.status()["last_base_time"] is None
    for bar in bars:
        engine.on_bar(bar)
    status = engine.status()
    json.dumps(status, allow_nan=False)
    assert status["position"]["side"] == "SHORT" and status["position"]["stop"] == 110.0
    assert status["position"]["take_profit"] == 80.0 and status["position"]["entry_time"] == T0 + HOUR
    assert status["position"]["entry_price"] == pytest.approx(100.0 * (1 - 0.0002))
    assert status["equity"] == engine.broker.equity(100.0) and status["cash"] == engine.broker.cash
    assert status["n_trades"] == 0 and status["live_bars"] == 3 and status["history_bars"] == 3
    assert status["entry_signals"] == 1 and status["strategy"] == "scripted" and status["timeframe_minutes"] == 60
    assert status["risk"]["trades_in_session"] == 1


# ---------------------------------------------------------------- riwayat minimal strategi (tinjauan M9)
TSMOM_PARAMS = {"lookback": 2, "atr_period": 2, "atr_mult": 2.0, "allow_short": True}


def _rising_bars(n: int = 12) -> pd.DataFrame:
    """Harga naik terus (momentum selalu positif); candle 3 turun sebentar sampai mengenai stop."""
    close = 100.0 + np.arange(n, dtype=float)
    low = close - 1.0
    low[3] = 97.0
    return pd.DataFrame(
        {
            "open_time": T0 + np.arange(n, dtype="int64") * HOUR,
            "open": close,
            "high": close + 1.0,
            "low": low,
            "close": close,
            "volume": 1.0,
        }
    )


def test_riwayat_terlalu_pendek_untuk_strategi_ditolak_saat_engine_dibuat():
    """Dulu `max_history=3` dengan lookback 2 membuat TSMOM masuk lagi sesudah stop padahal tanda tidak berubah."""
    spec = get_strategy("tsmom")
    with pytest.raises(ValueError, match="butuh paling sedikit 4 candle riwayat"):
        LiveEngine(spec, TSMOM_PARAMS, _config(max_history=3))
    with pytest.raises(ValueError, match="butuh paling sedikit 86 candle riwayat"):
        LiveEngine(spec, {}, _config(max_history=85))
    LiveEngine(spec, {}, _config(max_history=86))
    LiveEngine(spec, {"lookback": 6000}, _config(max_history=None))  # semua riwayat: selalu boleh


@pytest.mark.parametrize("max_history", [4, 5, 50])
def test_tsmom_dengan_riwayat_cukup_tidak_masuk_ulang_sesudah_stop(max_history):
    bars = _rising_bars()
    spec = get_strategy("tsmom")
    whole = replay_bars(LiveEngine(spec, TSMOM_PARAMS, _config(max_history=None)), bars)
    limited = replay_bars(LiveEngine(spec, TSMOM_PARAMS, _config(max_history=max_history)), bars)
    assert whole.n_trades == 1 and whole.trades["exit_reason"].iloc[0] == "STOP"
    _assert_same(limited, whole)


def test_strategi_tanpa_syarat_riwayat_tidak_terpengaruh_penjaga():
    bars = gappy_bars(40, seed=3)
    spec = scripted_spec(random_signal_table(bars, seed=3))
    assert spec.history_needed() == 0
    LiveEngine(spec, {}, _config(max_history=2))
