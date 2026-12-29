"""Transaksi buatan demo (bahan Footprint): cocok dengan candle-nya dan tidak mengubah urutan candle."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.binance_ws import parse_agg_trade
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.demo import (
    TRADES_PER_UPDATE,
    DemoFinished,
    SyntheticFeed,
    SyntheticTradeConnection,
)

from ._helpers import MINUTE, T0


async def _no_sleep(seconds):
    return None


def feed(**overrides):
    values = {"anchor_ms": T0, "history_bars": 5, "speed": 1e9, "max_live_bars": 8, "sleep": _no_sleep, "seed": 3}
    values.update(overrides)
    return SyntheticFeed(**values)


async def _run(source, *, trades):
    """Jalankan feed sampai habis. Mengembalikan (pesan kline, pesan transaksi yang dibaca)."""
    connection = await source.connect_trades("wss://diabaikan") if trades else None
    klines, deals = [], []
    while True:
        try:
            klines.append(json.loads(await source.next_message()))
        except DemoFinished:
            break
        while connection is not None and source._trades:
            deals.append(await connection.recv())
    return klines, deals


def _closed_bars(klines):
    return [m["k"] for m in klines if m["k"]["x"]]


@pytest.mark.parametrize(("seed", "updates"), [(3, 4), (11, 1), (5, 7)])
def test_trades_of_each_live_candle_add_up_to_its_volume_and_taker_buy(seed, updates):
    source = feed(seed=seed, updates_per_bar=updates)
    klines, deals = asyncio.run(_run(source, trades=True))
    bars = _closed_bars(klines)
    assert len(bars) == 8
    events = [parse_agg_trade(json.loads(raw)) for raw in deals]
    assert len(events) == source.trades_sent and len(events) <= 8 * updates * TRADES_PER_UPDATE
    per_minute = defaultdict(list)
    for event in events:
        per_minute[event.trade_time // MINUTE * MINUTE].append(event)
    assert sorted(per_minute) == [b["t"] for b in bars]
    for bar in bars:
        group = per_minute[bar["t"]]
        volume = sum(e.quantity for e in group)
        bought = sum(e.quantity for e in group if not e.buyer_is_maker)
        assert volume == pytest.approx(float(bar["v"]), abs=1e-6)
        assert bought == pytest.approx(float(bar["V"]), abs=1e-6)
        for e in group:
            assert float(bar["l"]) - 0.05 <= e.price <= float(bar["h"]) + 0.05
            assert bar["t"] <= e.trade_time < bar["t"] + MINUTE
            assert e.event_time == e.trade_time and e.symbol == "BTCUSDT"
            assert round(e.price * 10) == pytest.approx(e.price * 10, abs=1e-6)  # kelipatan 0,1
    ids = [e.agg_trade_id for e in events]
    assert ids == list(range(1, len(ids) + 1))  # urut, tanpa lubang
    times = [e.trade_time for e in events]
    assert times == sorted(times)


def test_trades_do_not_change_the_candles():
    with_trades, _ = asyncio.run(_run(feed(), trades=True))
    without, deals = asyncio.run(_run(feed(), trades=False))
    assert with_trades == without and deals == []


def test_without_connect_trades_nothing_is_queued():
    source = feed()
    klines, _ = asyncio.run(_run(source, trades=False))
    assert len(_closed_bars(klines)) == 8
    assert len(source._trades) == 0 and source.trades_sent == 0 and source._trade_id == 0


def test_warmup_candles_have_no_trades_and_fetch_trades_is_empty():
    source = feed()
    _, deals = asyncio.run(_run(source, trades=True))
    times = {json.loads(raw)["T"] for raw in deals}
    assert min(times) >= T0  # candle pemanasan (sebelum anchor) tidak punya transaksi
    assert source.fetch_trades(0) == [] and source.fetch_trades(10**9) == []


def test_trade_connection_waits_for_the_next_kline_message():
    async def scenario():
        source = feed(max_live_bars=1)
        connection = await source.connect_trades("wss://diabaikan")
        assert isinstance(connection, SyntheticTradeConnection) and connection.closed is False
        waiting = asyncio.ensure_future(connection.recv())
        await asyncio.sleep(0)
        assert not waiting.done()  # belum ada pesan kline, belum ada transaksi
        await source.next_message()
        first = json.loads(await asyncio.wait_for(waiting, 1))
        await connection.close()
        return first, connection.closed

    first, closed = asyncio.run(scenario())
    assert first["e"] == "aggTrade" and first["a"] == 1 and closed is True


def test_trades_are_only_made_after_connect_trades():
    async def scenario():
        source = feed()
        before = json.loads(await source.next_message())
        connection = await source.connect_trades("wss://diabaikan")
        after = json.loads(await source.next_message())
        first = json.loads(await connection.recv())
        return before, after, first

    before, after, first = asyncio.run(scenario())
    assert before["k"]["t"] == after["k"]["t"] == T0  # pesan kedua candle yang sama
    assert first["T"] >= T0 + MINUTE // 4  # tidak ada transaksi untuk bagian candle sebelum tersambung
