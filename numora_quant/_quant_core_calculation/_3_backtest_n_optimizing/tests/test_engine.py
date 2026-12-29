"""Mesin backtest: trade dihitung tangan, aturan waktu, biaya, dan integrasi risk engine."""

from __future__ import annotations

import dataclasses
from decimal import Decimal

import numpy as np
import pytest

from numora_quant._quant_core_calculation._2_strategy.risk import RiskConfig, SymbolFilters
from numora_quant._quant_core_calculation._2_strategy.strategies import get_strategy
from numora_quant._quant_core_calculation._2_strategy.strategies.base import SignalError
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.bars import BarError
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.engine import (
    EXIT_END,
    EXIT_SIGNAL,
    EXIT_STOP,
    EXIT_STOP_GAP,
    EXIT_TAKE_PROFIT,
    EXIT_TIME,
    BacktestConfig,
    run_backtest,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import (
    PROJECT_HOLDOUT,
    HoldoutError,
    HoldoutPermit,
)

from ._helpers import DAY, FILTERS, FLAT, HOUR, T0, make_bars, make_signals, random_bars

CONFIG = BacktestConfig(filters=FILTERS)


def one_trade(result):
    assert result.n_trades == 1
    return result.trades.iloc[0]


# ---------------------------------------------------------------- trade dihitung tangan


def test_stopped_long_matches_hand_calculation():
    """Ekuitas 10.000, risiko 0,5% = 50. Masuk 100, stop 99, fee 0,05% dan slippage 0,02% per sisi.

    Harga isi masuk 100,02; harga isi stop 99 x 0,9998 = 98,9802. Rugi per unit = 1,0398 + 0,0005 x 199,0002
    = 1,1393001. Qty = 50 / 1,1393001 = 43,8866 dibulatkan turun ke step 0,001 = 43,886.
    """
    bars = make_bars([FLAT, (100.0, 100.5, 98.5, 99.5), (99.5, 99.5, 99.5, 99.5)])
    result = run_backtest(bars, make_signals(bars, {0: {"side": 1, "stop": 99.0}}), CONFIG)
    trade = one_trade(result)
    assert trade["side"] == "LONG"
    assert trade["exit_reason"] == EXIT_STOP
    assert trade["qty"] == pytest.approx(43.886)
    assert trade["entry_ref"] == 100.0
    assert trade["entry_price"] == pytest.approx(100.02)
    assert trade["exit_ref"] == 99.0
    assert trade["exit_price"] == pytest.approx(98.9802)
    assert trade["gross_pnl"] == pytest.approx(-43.886)
    assert trade["slippage_cost"] == pytest.approx(1.7466628)
    assert trade["fees"] == pytest.approx(4.3666613886)
    assert trade["net_pnl"] == pytest.approx(-49.9993241886)
    assert trade["r_multiple"] == pytest.approx(-1.0)
    assert trade["return_pct"] == pytest.approx(-0.499993241886)
    assert trade["bound_by"] == "RISK"
    assert result.final_equity == pytest.approx(10_000 - 49.9993241886)
    # Waktu: sinyal di tutup candle 0, masuk di buka candle 1, stop tercatat di akhir candle 1.
    assert trade["signal_time"] == T0 + HOUR
    assert trade["entry_time"] == T0 + HOUR
    assert trade["exit_time"] == T0 + 2 * HOUR - 1
    assert trade["bars_held"] == 0


def test_stopped_short_mirrors_long():
    bars = make_bars([FLAT, (100.0, 101.5, 99.5, 100.5), FLAT])
    trade = one_trade(run_backtest(bars, make_signals(bars, {0: {"side": -1, "stop": 101.0}}), CONFIG))
    assert trade["side"] == "SHORT"
    assert trade["entry_price"] == pytest.approx(99.98)
    assert trade["exit_price"] == pytest.approx(101.0 * 1.0002)
    assert trade["net_pnl"] < 0
    assert trade["r_multiple"] == pytest.approx(-1.0)
    # Rugi tidak melebihi jatah 0,5% (qty dibulatkan turun, jadi sedikit di bawahnya).
    assert -50.0 <= trade["net_pnl"] < -49.9


def test_flat_trade_loses_exactly_the_costs():
    """Harga tidak bergerak: hasil kotor nol, hasil bersih = minus (fee + slippage)."""
    bars = make_bars([FLAT] * 5)
    signals = make_signals(bars, {0: {"side": 1, "stop": 90.0}, 2: {"exit_long": True}})
    result = run_backtest(bars, signals, CONFIG)
    trade = one_trade(result)
    qty = trade["qty"]
    assert qty == pytest.approx(4.934)  # 50 / 10,133001 = 4,9343
    assert trade["exit_reason"] == EXIT_SIGNAL
    assert trade["gross_pnl"] == 0.0
    assert trade["fees"] == pytest.approx(0.0005 * qty * (100.02 + 99.98))
    assert trade["slippage_cost"] == pytest.approx(qty * 0.04)
    assert trade["net_pnl"] == pytest.approx(-(trade["fees"] + trade["slippage_cost"]))
    assert result.final_equity == pytest.approx(10_000 + trade["net_pnl"])
    assert trade["exit_time"] == T0 + 3 * HOUR  # keputusan keluar candle 2, terisi di buka candle 3


def test_winning_long_take_profit_hand_calculation():
    bars = make_bars([FLAT, (100.0, 103.0, 99.5, 102.5), FLAT])
    signals = make_signals(bars, {0: {"side": 1, "stop": 99.0, "take_profit": 102.0}})
    trade = one_trade(run_backtest(bars, signals, CONFIG))
    assert trade["exit_reason"] == EXIT_TAKE_PROFIT
    assert trade["exit_ref"] == 102.0
    qty = 43.886
    fill_out = 102.0 * 0.9998
    expected = qty * (fill_out - 100.02) - 0.0005 * qty * (100.02 + fill_out)
    assert trade["net_pnl"] == pytest.approx(expected)
    assert trade["net_pnl"] < qty * 2.0  # biaya memotong untung kotor
    assert trade["gross_pnl"] == pytest.approx(qty * 2.0)


# ---------------------------------------------------------------- aturan waktu dan urutan


def test_entry_fills_at_next_open_not_at_signal_close():
    """Sinyal di candle 0 (tutup 100). Candle 1 buka di 105: harga isi harus 105, bukan 100."""
    bars = make_bars([FLAT, (105.0, 106.0, 104.5, 105.5), (105.5, 105.5, 105.5, 105.5)])
    result = run_backtest(bars, make_signals(bars, {0: {"side": 1, "stop": 99.0}}), CONFIG)
    trade = one_trade(result)
    assert trade["entry_ref"] == 105.0
    assert trade["entry_price"] == pytest.approx(105.0 * 1.0002)
    assert trade["exit_reason"] == EXIT_END


def test_signal_on_last_bar_is_never_executed():
    bars = make_bars([FLAT] * 3)
    result = run_backtest(bars, make_signals(bars, {2: {"side": 1, "stop": 99.0}}), CONFIG)
    assert result.n_trades == 0
    assert result.entry_signals == 0
    assert result.final_equity == 10_000.0


def test_gap_through_stop_fills_at_open_and_loses_more_than_planned():
    bars = make_bars([FLAT, (100.0, 101.0, 99.5, 100.5), (95.0, 96.0, 94.0, 95.5), (95.5, 95.5, 95.5, 95.5)])
    trade = one_trade(run_backtest(bars, make_signals(bars, {0: {"side": 1, "stop": 99.0}}), CONFIG))
    assert trade["exit_reason"] == EXIT_STOP_GAP
    assert trade["exit_ref"] == 95.0
    assert trade["r_multiple"] < -4.0  # rencana rugi 1 R, kenyataan jauh lebih besar


def test_gap_through_stop_short():
    bars = make_bars([FLAT, (100.0, 100.5, 99.0, 99.5), (104.0, 105.0, 103.0, 104.5), FLAT])
    trade = one_trade(run_backtest(bars, make_signals(bars, {0: {"side": -1, "stop": 101.0}}), CONFIG))
    assert trade["exit_reason"] == EXIT_STOP_GAP
    assert trade["exit_ref"] == 104.0


@pytest.mark.parametrize(
    ("side", "stop", "target"),
    [(1, 99.0, 102.0), (-1, 101.0, 98.0)],
)
def test_stop_wins_when_stop_and_target_hit_in_same_bar(side, stop, target):
    bars = make_bars([FLAT, (100.0, 103.0, 97.0, 100.0), FLAT])
    signals = make_signals(bars, {0: {"side": side, "stop": stop, "take_profit": target}})
    trade = one_trade(run_backtest(bars, signals, CONFIG))
    assert trade["exit_reason"] == EXIT_STOP
    assert trade["exit_ref"] == stop


def test_short_take_profit():
    bars = make_bars([FLAT, (100.0, 100.5, 97.0, 98.5), FLAT])
    signals = make_signals(bars, {0: {"side": -1, "stop": 101.0, "take_profit": 98.0}})
    trade = one_trade(run_backtest(bars, signals, CONFIG))
    assert trade["exit_reason"] == EXIT_TAKE_PROFIT
    assert trade["net_pnl"] > 0


def test_max_hold_bars_closes_at_open():
    bars = make_bars([FLAT] * 6)
    config = dataclasses.replace(CONFIG, max_hold_bars=2)
    trade = one_trade(run_backtest(bars, make_signals(bars, {0: {"side": 1, "stop": 90.0}}), config))
    assert trade["exit_reason"] == EXIT_TIME
    assert trade["bars_held"] == 2
    assert trade["exit_time"] == T0 + 3 * HOUR


def test_open_position_closed_at_last_close_with_costs():
    bars = make_bars([FLAT, FLAT, (100.0, 104.0, 100.0, 104.0)])
    signals = make_signals(bars, {0: {"side": 1, "stop": 90.0}})
    closed = run_backtest(bars, signals, CONFIG)
    trade = one_trade(closed)
    assert trade["exit_reason"] == EXIT_END
    assert trade["exit_ref"] == 104.0
    left_open = run_backtest(bars, signals, dataclasses.replace(CONFIG, close_at_end=False))
    assert left_open.n_trades == 0
    # Posisi yang dibiarkan terbuka dinilai di harga tutup tanpa biaya keluar, jadi ekuitasnya lebih tinggi.
    assert left_open.final_equity > closed.final_equity > 10_000


def test_entry_signal_while_in_position_is_ignored_and_counted():
    bars = make_bars([FLAT] * 6)
    signals = make_signals(
        bars, {0: {"side": 1, "stop": 90.0}, 1: {"side": 1, "stop": 90.0}, 2: {"side": -1, "stop": 110.0}}
    )
    result = run_backtest(bars, signals, CONFIG)
    assert result.n_trades == 1
    assert result.entry_signals == 1
    assert result.ignored_in_position == 2


def test_exit_and_reverse_on_same_open():
    bars = make_bars([FLAT] * 6)
    signals = make_signals(bars, {0: {"side": 1, "stop": 90.0}, 2: {"exit_long": True, "side": -1, "stop": 110.0}})
    result = run_backtest(bars, signals, CONFIG)
    assert list(result.trades["side"]) == ["LONG", "SHORT"]
    assert result.trades["exit_time"].iloc[0] == result.trades["entry_time"].iloc[1] == T0 + 3 * HOUR


def test_equity_curve_has_one_point_per_bar_and_matches_trades():
    bars = random_bars(600, seed=3)
    result = run_backtest(bars, get_strategy("donchian_breakout").signals(bars), CONFIG)
    assert result.n_trades > 5
    assert len(result.equity) == len(bars) == result.n_bars
    assert result.equity["time_ms"].iloc[0] == T0 + HOUR - 1
    assert result.final_equity == pytest.approx(10_000 + result.trades["net_pnl"].sum())
    trades = result.trades
    assert np.allclose(trades["net_pnl"], trades["gross_pnl"] - trades["slippage_cost"] - trades["fees"])
    assert (trades["entry_time"] >= trades["signal_time"]).all()
    assert (trades["exit_time"] >= trades["entry_time"]).all()
    assert (trades["fees"] > 0).all() and (trades["slippage_cost"] > 0).all()


def test_funding_is_charged_to_long_and_paid_to_short():
    bars = make_bars([FLAT] * 12)
    exits = {9: {"exit_long": True, "exit_short": True}}
    config = dataclasses.replace(CONFIG, funding_rate_8h=0.0001)
    long_trade = one_trade(run_backtest(bars, make_signals(bars, {0: {"side": 1, "stop": 90.0}, **exits}), config))
    short_trade = one_trade(run_backtest(bars, make_signals(bars, {0: {"side": -1, "stop": 110.0}, **exits}), config))
    # Masuk 01.00, keluar 10.00 UTC: melewati satu waktu funding (08.00).
    assert long_trade["funding"] == pytest.approx(0.0001 * long_trade["qty"] * 100.0)
    assert short_trade["funding"] == pytest.approx(-0.0001 * short_trade["qty"] * 100.0)
    no_funding = one_trade(run_backtest(bars, make_signals(bars, {0: {"side": 1, "stop": 90.0}, **exits}), CONFIG))
    assert long_trade["net_pnl"] == pytest.approx(no_funding["net_pnl"] - long_trade["funding"])


# ---------------------------------------------------------------- tanpa melihat masa depan


@pytest.mark.parametrize("cut", [150, 333, 420])
def test_future_bars_do_not_change_past_trades(cut):
    """Trade yang sudah selesai sebelum titik potong harus sama persis, ada atau tidak ada data sesudahnya."""
    bars = random_bars(600, seed=5)
    spec = get_strategy("donchian_breakout")
    config = dataclasses.replace(CONFIG, close_at_end=False)
    full = run_backtest(bars, spec.signals(bars), config)
    head = bars.iloc[:cut].reset_index(drop=True)
    part = run_backtest(head, spec.signals(head), config)
    assert part.n_trades > 0
    assert full.trades.iloc[: part.n_trades].equals(part.trades)
    assert np.array_equal(full.equity["equity"].to_numpy()[:cut], part.equity["equity"].to_numpy())


# ---------------------------------------------------------------- integrasi risk engine


def losing_round(n_trades: int, start_bar: int = 0) -> tuple[list, dict]:
    """Pasangan candle: sinyal di candle genap, masuk dan kena stop di candle ganjil."""
    rows, entries = [], {}
    for k in range(n_trades):
        entries[start_bar + 2 * k] = {"side": 1, "stop": 99.0}
        rows += [FLAT, (100.0, 100.0, 98.5, 100.0)]
    return rows, entries


def test_consecutive_losses_pause_trading_until_next_session():
    rows, entries = losing_round(5)
    rows += [FLAT] * (26 - len(rows))  # sampai lewat 00.00 UTC hari berikutnya
    entries[24] = {"side": 1, "stop": 99.0}
    bars = make_bars(rows)
    result = run_backtest(bars, make_signals(bars, entries), CONFIG)
    # Tiga rugi beruntun, lalu sinyal ke-4 dan ke-5 ditolak. Sinyal di session berikutnya diterima lagi.
    assert result.rejections == {"MAX_CONSECUTIVE_LOSSES": 2}
    assert result.n_trades == 4
    assert result.entry_signals == 6
    assert result.trades["entry_time"].iloc[3] == T0 + DAY + HOUR
    assert result.kill_switch_ms is None


def test_daily_loss_limit_blocks_new_entries():
    risk = RiskConfig(risk_per_trade=0.01, daily_loss_limit=0.015, max_consecutive_losses=10)
    rows, entries = losing_round(4)
    bars = make_bars(rows + [FLAT])
    result = run_backtest(bars, make_signals(bars, entries), dataclasses.replace(CONFIG, risk=risk))
    # Trade 1 rugi 1%. Trade 2 dikecilkan ke sisa jatah 0,5%. Setelah itu batas 1,5% tercapai.
    assert result.n_trades == 2
    assert list(result.trades["bound_by"]) == ["RISK", "DAILY_BUDGET"]
    assert result.trades["qty"].iloc[1] < result.trades["qty"].iloc[0]
    assert set(result.rejections) <= {"DAILY_LOSS_LIMIT", "NO_RISK_BUDGET", "BELOW_MIN_QTY"}
    assert sum(result.rejections.values()) == 2
    assert result.final_equity >= 10_000 * (1 - 0.015) - 1e-6


def test_kill_switch_stops_everything_after_max_drawdown():
    risk = RiskConfig(risk_per_trade=0.02, daily_loss_limit=0.02, max_drawdown=0.03, max_consecutive_losses=10)
    rows: list = []
    entries: dict = {}
    for _ in range(4):  # satu rugi 2% per session
        entries[len(rows)] = {"side": 1, "stop": 99.0}
        rows += [FLAT, (100.0, 100.0, 98.5, 100.0)] + [FLAT] * 22
    bars = make_bars(rows)
    result = run_backtest(bars, make_signals(bars, entries), dataclasses.replace(CONFIG, risk=risk))
    assert result.n_trades == 2  # rugi kedua membuat drawdown 3,96%, di atas batas 3%
    assert result.rejections == {"KILL_SWITCH": 2}
    assert result.kill_switch_ms == result.trades["exit_time"].iloc[1]


def test_kill_switch_trips_on_unrealized_loss_while_position_is_open():
    """Drawdown dipantau tiap candle tutup, bukan hanya saat ada order: rugi mengambang ikut dihitung."""
    risk = RiskConfig(risk_per_trade=0.02, daily_loss_limit=0.02, max_drawdown=0.03, max_consecutive_losses=10)
    rows = [FLAT, (100.0, 100.0, 98.5, 100.0)] + [FLAT] * 22  # session 1: rugi 2% lebih sedikit
    entries = {0: {"side": 1, "stop": 99.0}, 24: {"side": 1, "stop": 99.0}}
    # Session 2: posisi baru turun ke 99,4 tanpa menyentuh stop. Rugi mengambang 1,2% + rugi lama 2% > batas 3%.
    rows += [FLAT, (100.0, 100.0, 99.4, 99.4), (99.4, 99.4, 99.2, 99.3), (99.3, 99.3, 98.5, 99.0), FLAT]
    bars = make_bars(rows)
    result = run_backtest(bars, make_signals(bars, entries), dataclasses.replace(CONFIG, risk=risk))
    assert result.n_trades == 2
    second_exit = result.trades["exit_time"].iloc[1]
    assert second_exit == T0 + 28 * HOUR - 1  # stop baru kena di candle ke-27
    assert result.kill_switch_ms == T0 + 26 * HOUR - 1  # kill switch sudah aktif di tutup candle ke-25
    assert result.kill_switch_ms < second_exit


def test_quantity_is_a_multiple_of_exchange_step():
    bars = random_bars(600, seed=3)
    filters = SymbolFilters("BTCUSDT", Decimal("0.1"), Decimal("0.005"), Decimal("0.005"), Decimal("5"))
    result = run_backtest(bars, get_strategy("donchian_breakout").signals(bars), BacktestConfig(filters=filters))
    assert result.n_trades > 5
    for qty in result.trades["qty"]:
        assert Decimal(repr(qty)) % Decimal("0.005") == 0


def test_order_below_exchange_minimum_is_rejected_and_counted():
    bars = make_bars([FLAT] * 4)
    config = dataclasses.replace(CONFIG, initial_equity=5.0)  # qty aman 0,021 x 100 = 2,1 USDT, di bawah 5
    result = run_backtest(bars, make_signals(bars, {0: {"side": 1, "stop": 99.0}}), config)
    assert result.n_trades == 0
    assert result.rejections == {"BELOW_MIN_NOTIONAL": 1}
    assert result.final_equity == 5.0


def test_stop_on_wrong_side_of_fill_price_is_rejected():
    """Harga buka berikutnya sudah di bawah stop LONG: order tidak boleh masuk."""
    bars = make_bars([FLAT, (98.0, 98.5, 97.5, 98.0), (98.0, 98.0, 98.0, 98.0)])
    result = run_backtest(bars, make_signals(bars, {0: {"side": 1, "stop": 99.0}}), CONFIG)
    assert result.n_trades == 0
    assert result.rejections == {"INVALID_STOP": 1}


# ---------------------------------------------------------------- penjaga dan validasi


def test_holdout_range_is_refused_without_permit():
    bars = make_bars([FLAT] * 4, start=PROJECT_HOLDOUT.start_ms)
    signals = make_signals(bars, {})
    with pytest.raises(HoldoutError, match="holdout"):
        run_backtest(bars, signals, CONFIG)
    straddling = make_bars([FLAT] * 4, start=PROJECT_HOLDOUT.start_ms - 2 * HOUR)
    with pytest.raises(HoldoutError):
        run_backtest(straddling, make_signals(straddling, {}), CONFIG)
    just_before = make_bars([FLAT] * 4, start=PROJECT_HOLDOUT.start_ms - 4 * HOUR)
    assert run_backtest(just_before, make_signals(just_before, {}), CONFIG).touches_holdout is False
    after = make_bars([FLAT] * 4, start=PROJECT_HOLDOUT.end_ms)
    assert run_backtest(after, make_signals(after, {}), CONFIG).touches_holdout is False


def test_holdout_range_runs_with_recorded_permit():
    bars = make_bars([FLAT] * 4, start=PROJECT_HOLDOUT.start_ms)
    config = dataclasses.replace(CONFIG, permit=HoldoutPermit("T000001", "evaluasi final"))
    assert run_backtest(bars, make_signals(bars, {}), config).touches_holdout is True
    blank = dataclasses.replace(CONFIG, permit=HoldoutPermit("T000001", "  "))
    with pytest.raises(HoldoutError):
        run_backtest(bars, make_signals(bars, {}), blank)


def test_bad_inputs_are_refused():
    bars = make_bars([FLAT] * 4)
    with pytest.raises(SignalError):
        run_backtest(bars, make_signals(bars, {}).iloc[:3], CONFIG)
    with pytest.raises(SignalError, match="stop"):
        run_backtest(bars, make_signals(bars, {0: {"side": 1}}), CONFIG)
    duplicated = bars.copy()
    duplicated.loc[2, "open_time"] = duplicated.loc[1, "open_time"]
    with pytest.raises(BarError):
        run_backtest(duplicated, make_signals(duplicated, {}), CONFIG)
    with pytest.raises(BarError):
        run_backtest(bars.drop(columns="high"), make_signals(bars, {}), CONFIG)
    with pytest.raises(BarError, match="tumpang tindih"):
        run_backtest(bars, make_signals(bars, {}), dataclasses.replace(CONFIG, bar_ms=2 * HOUR))
    for bad in ({"initial_equity": 0.0}, {"max_hold_bars": 0}, {"bar_ms": 0}, {"funding_rate_8h": float("nan")}):
        with pytest.raises(ValueError):
            BacktestConfig(filters=FILTERS, **bad)


@pytest.mark.parametrize(
    ("side", "stop", "bar", "reason"),
    [
        (1, 99.0, (100.0, 100.5, 99.0, 100.0), EXIT_STOP),  # low tepat menyentuh stop
        (-1, 101.0, (100.0, 101.0, 99.5, 100.0), EXIT_STOP),  # high tepat menyentuh stop
        (1, 99.0, (100.0, 100.5, 99.01, 100.0), EXIT_END),  # hampir menyentuh: belum kena
    ],
)
def test_price_exactly_touching_the_stop_counts_as_hit(side, stop, bar, reason):
    bars = make_bars([FLAT, bar])
    trade = one_trade(run_backtest(bars, make_signals(bars, {0: {"side": side, "stop": stop}}), CONFIG))
    assert trade["exit_reason"] == reason


def test_max_trades_per_session_is_enforced_through_record_entry():
    risk = RiskConfig(max_trades_per_session=2)
    rows = [FLAT] * 12
    entries = {}
    for k in range(3):  # tiga trade datar: masuk, lalu keluar lewat sinyal
        entries[3 * k] = {"side": 1, "stop": 90.0}
        entries[3 * k + 1] = {"exit_long": True}
    bars = make_bars(rows)
    result = run_backtest(bars, make_signals(bars, entries), dataclasses.replace(CONFIG, risk=risk))
    assert result.n_trades == 2
    assert result.rejections == {"MAX_TRADES_PER_SESSION": 1}
