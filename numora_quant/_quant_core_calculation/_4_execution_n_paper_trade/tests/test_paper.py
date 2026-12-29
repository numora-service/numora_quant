"""Akun paper: rumus pengisian, biaya, dan aturan stop harus sama dengan mesin backtest."""

from __future__ import annotations

import json
import math

import pytest

from numora_quant._quant_core_calculation._3_backtest_n_optimizing.engine import TRADE_COLUMNS
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.paper import PaperBroker

from ._helpers import HOUR, T0, flat_bar

FEE, SLIP = 0.0005, 0.0002


def _open(broker, side=1, qty=2.0, ref=100.0, stop=95.0, take_profit=math.nan, base_time=T0, bar_index=5):
    return broker.open(
        side=side,
        qty=qty,
        ref_price=ref,
        time_ms=base_time,
        base_time=base_time,
        bar_index=bar_index,
        signal_time=base_time,
        stop=stop,
        take_profit=take_profit,
        risk_amount=10.0,
        bound_by="RISK",
    )


def test_long_round_trip_numbers():
    broker = PaperBroker(1_000.0, FEE, SLIP)
    pos = _open(broker)
    assert pos.entry_price == pytest.approx(100.02)
    assert pos.fee_in == pytest.approx(0.0005 * 100.02 * 2)
    assert broker.cash == pytest.approx(1_000.0 - 0.10002)
    assert pos.equity_before == 1_000.0
    assert broker.equity(101.0) == pytest.approx(broker.cash + 2 * (101.0 - 100.02))
    trade = broker.close(ref_price=110.0, time_ms=T0 + HOUR, reason="SIGNAL", bar_index=8)
    assert tuple(trade) == TRADE_COLUMNS
    assert trade["exit_price"] == pytest.approx(110.0 * (1 - SLIP))
    assert trade["gross_pnl"] == pytest.approx(20.0)
    assert trade["slippage_cost"] == pytest.approx(2 * (0.02 + 0.022))
    assert trade["fees"] == pytest.approx(0.0005 * 2 * (100.02 + 109.978))
    assert trade["net_pnl"] == pytest.approx(20.0 - 0.084 - 0.209998)
    assert trade["bars_held"] == 3 and trade["side"] == "LONG" and trade["exit_reason"] == "SIGNAL"
    assert trade["return_pct"] == pytest.approx(trade["net_pnl"] / 1_000.0 * 100)
    assert trade["r_multiple"] == pytest.approx(trade["net_pnl"] / 10.0)
    assert broker.cash == pytest.approx(1_000.0 + trade["net_pnl"])  # saldo = awal + hasil bersih
    assert broker.position is None and broker.equity(1.0) == broker.cash


def test_short_round_trip_numbers():
    broker = PaperBroker(1_000.0, FEE, SLIP)
    pos = _open(broker, side=-1, stop=105.0)
    assert pos.entry_price == pytest.approx(99.98)
    assert broker.equity(98.0) == pytest.approx(broker.cash + 2 * (99.98 - 98.0))
    trade = broker.close(ref_price=90.0, time_ms=T0 + HOUR, reason="TIME", bar_index=6)
    assert trade["side"] == "SHORT"
    assert trade["exit_price"] == pytest.approx(90.0 * (1 + SLIP))
    assert trade["gross_pnl"] == pytest.approx(20.0)
    assert trade["net_pnl"] == pytest.approx(20.0 - 2 * (0.02 + 0.018) - 0.0005 * 2 * (99.98 + 90.018))
    assert broker.cash == pytest.approx(1_000.0 + trade["net_pnl"])


def test_zero_risk_amount_gives_nan_r_multiple():
    broker = PaperBroker(1_000.0, FEE, SLIP)
    broker.open(
        side=1, qty=1.0, ref_price=100.0, time_ms=T0, base_time=T0, bar_index=0, signal_time=T0,
        stop=90.0, take_profit=math.nan, risk_amount=0.0, bound_by="X",
    )  # fmt: skip
    assert math.isnan(broker.close(ref_price=100.0, time_ms=T0, reason="END", bar_index=0)["r_multiple"])


def test_guards():
    with pytest.raises(ValueError):
        PaperBroker(0.0, FEE, SLIP)
    with pytest.raises(ValueError):
        PaperBroker(math.inf, FEE, SLIP)
    broker = PaperBroker(1_000.0, FEE, SLIP)
    with pytest.raises(RuntimeError, match="Tidak ada posisi"):
        broker.close(ref_price=1.0, time_ms=T0, reason="END", bar_index=0)
    with pytest.raises(ValueError):
        _open(broker, side=0)
    with pytest.raises(ValueError):
        _open(broker, qty=0.0)
    _open(broker)
    with pytest.raises(RuntimeError, match="satu posisi"):
        _open(broker)


@pytest.mark.parametrize(
    ("side", "stop", "target", "bar", "expected"),
    [
        (1, 95.0, 110.0, flat_bar(T0 + HOUR, 100.0, high=101.0, low=96.0), None),
        (1, 95.0, 110.0, flat_bar(T0 + HOUR, 100.0, high=101.0, low=95.0), (95.0, "STOP")),
        (1, 95.0, 110.0, flat_bar(T0 + HOUR, 100.0, high=110.0, low=99.0), (110.0, "TAKE_PROFIT")),
        (1, 95.0, 110.0, flat_bar(T0 + HOUR, 100.0, high=111.0, low=94.0), (95.0, "STOP")),  # stop didahulukan
        (1, 95.0, 110.0, flat_bar(T0 + HOUR, 94.0, high=94.5, low=93.0), (94.0, "STOP_GAP")),
        (1, 95.0, 110.0, flat_bar(T0 + HOUR, 95.0, high=95.0, low=95.0), (95.0, "STOP_GAP")),
        (1, 95.0, math.nan, flat_bar(T0 + HOUR, 100.0, high=500.0, low=99.0), None),
        (-1, 105.0, 90.0, flat_bar(T0 + HOUR, 100.0, high=104.0, low=91.0), None),
        (-1, 105.0, 90.0, flat_bar(T0 + HOUR, 100.0, high=105.0, low=99.0), (105.0, "STOP")),
        (-1, 105.0, 90.0, flat_bar(T0 + HOUR, 100.0, high=101.0, low=90.0), (90.0, "TAKE_PROFIT")),
        (-1, 105.0, 90.0, flat_bar(T0 + HOUR, 100.0, high=106.0, low=89.0), (105.0, "STOP")),
        (-1, 105.0, 90.0, flat_bar(T0 + HOUR, 106.0, high=107.0, low=105.5), (106.0, "STOP_GAP")),
        (-1, 105.0, math.nan, flat_bar(T0 + HOUR, 100.0, high=101.0, low=1.0), None),
    ],
)
def test_protective_exit_rules(side, stop, target, bar, expected):
    broker = PaperBroker(1_000.0, FEE, SLIP)
    _open(broker, side=side, stop=stop, take_profit=target)
    assert broker.protective_exit(bar) == expected


@pytest.mark.parametrize("side", [1, -1])
def test_gap_rule_does_not_apply_on_the_entry_candle(side):
    """Di candle saat masuk, harga buka adalah harga masuk itu sendiri, jadi stop terisi di harga stop."""
    broker = PaperBroker(1_000.0, FEE, SLIP)
    stop = 101.0 if side == 1 else 99.0  # stop di sisi yang salah: langsung tersentuh di candle masuk
    _open(broker, side=side, stop=stop, base_time=T0)
    assert broker.protective_exit(flat_bar(T0, 100.0, high=102.0, low=98.0)) == (stop, "STOP")
    assert broker.protective_exit(flat_bar(T0 + 60_000, 100.0, high=102.0, low=98.0)) == (100.0, "STOP_GAP")


def test_no_position_means_no_exit():
    assert PaperBroker(1_000.0, FEE, SLIP).protective_exit(flat_bar(T0)) is None


@pytest.mark.parametrize("target", [math.nan, 120.0])
def test_state_roundtrip_with_and_without_position(target):
    broker = PaperBroker(1_000.0, FEE, SLIP)
    empty = PaperBroker(1_000.0, FEE, SLIP)
    empty.load_state_dict(json.loads(json.dumps(broker.state_dict(), allow_nan=False)))
    assert empty.position is None and empty.cash == 1_000.0

    _open(broker, take_profit=target)
    clone = PaperBroker(1_000.0, FEE, SLIP)
    clone.load_state_dict(json.loads(json.dumps(broker.state_dict(), allow_nan=False)))
    assert clone.cash == broker.cash
    assert repr(clone.position) == repr(broker.position)
    a = broker.close(ref_price=104.0, time_ms=T0 + HOUR, reason="SIGNAL", bar_index=9)
    b = clone.close(ref_price=104.0, time_ms=T0 + HOUR, reason="SIGNAL", bar_index=9)
    assert repr(a) == repr(b) and clone.cash == broker.cash
    clone.load_state_dict(json.loads(json.dumps(broker.state_dict())))
    assert clone.position is None


def test_state_version_checked():
    broker = PaperBroker(1_000.0, FEE, SLIP)
    with pytest.raises(ValueError, match="Versi"):
        broker.load_state_dict({**broker.state_dict(), "version": 2})
