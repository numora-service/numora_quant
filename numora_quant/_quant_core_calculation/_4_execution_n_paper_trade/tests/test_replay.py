"""Replay: candle tersimpan dan rekaman pesan WebSocket diputar lewat kode yang sama dengan jalur live."""

from __future__ import annotations

import asyncio
import json
import math

import pandas as pd
import pytest

from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import (
    PROJECT_HOLDOUT,
    HoldoutError,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tests._helpers import FILTERS
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.engine import EVENT_BAR, EngineConfig, LiveEngine
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.replay import (
    RecordingConnection,
    ReplayConnection,
    ReplayFinished,
    frame_bars,
    replay_bars,
)
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.stream import KlineStream, StreamError

from ._helpers import HOUR, MINUTE, T0, FakeConnection, gappy_bars, kline_message, random_signal_table, scripted_spec


def _config(**overrides):
    values = {"filters": FILTERS, "timeframe_minutes": 60, "base_minutes": 60, "max_history": None}
    values.update(overrides)
    return EngineConfig(**values)


def _setup(n=80, seed=3):
    bars = gappy_bars(n, seed=seed)
    return bars, scripted_spec(random_signal_table(bars, seed=seed, entry_prob=0.3))


def test_frame_bars_reads_rows_in_order_with_and_without_taker_volume():
    bars = gappy_bars(5, seed=1)
    plain = list(frame_bars(bars))
    assert [b.open_time for b in plain] == bars["open_time"].tolist()
    assert plain[2].high == bars["high"].iloc[2] and plain[2].volume == bars["volume"].iloc[2]
    assert all(math.isnan(b.taker_buy_base) for b in plain)
    with_taker = list(frame_bars(bars.assign(taker_buy_base=bars["volume"] / 2)))
    assert with_taker[4].taker_buy_base == bars["volume"].iloc[4] / 2
    assert list(frame_bars(bars.iloc[:0])) == []


def test_final_flag_closes_the_open_position_only_on_the_last_candle():
    bars, spec = _setup()
    closed = replay_bars(LiveEngine(spec, {}, _config()), bars)
    assert (closed.trades["exit_reason"] == "END").sum() == 1
    assert closed.trades["exit_reason"].iloc[-1] == "END"
    engine = LiveEngine(spec, {}, _config())
    left_open = replay_bars(engine, bars, final=False)
    assert (left_open.trades["exit_reason"] == "END").sum() == 0
    assert engine.broker.position is not None and left_open.n_trades == closed.n_trades - 1


def test_on_events_receives_every_event_once_in_order():
    bars, spec = _setup()
    seen = []
    engine = LiveEngine(spec, {}, _config())
    replay_bars(engine, bars, on_events=seen.append)
    assert len(seen) == len(bars)  # tiap candle dasar di sini menutup satu candle strategi
    flat = [event for batch in seen for event in batch]
    assert [e["open_time"] for e in flat if e["type"] == EVENT_BAR] == bars["open_time"].tolist()
    assert sum(e["type"] == "exit" for e in flat) == engine.result().n_trades


def test_on_events_is_not_called_for_candles_without_events():
    bars = gappy_bars(30, seed=2, step=MINUTE)
    frame = pd.DataFrame({"open_time": [T0, T0 + 15 * MINUTE], "close": 30_000.0})
    spec = scripted_spec(random_signal_table(frame, seed=2, entry_prob=0.0))
    seen = []
    replay_bars(LiveEngine(spec, {}, _config(timeframe_minutes=15, base_minutes=1)), bars, on_events=seen.append)
    assert len(seen) == 2  # hanya dua candle 15 menit yang tutup


def test_replay_refuses_candles_inside_the_holdout_before_processing_any():
    bars, spec = _setup()
    inside = bars.assign(open_time=bars["open_time"] - T0 + PROJECT_HOLDOUT.start_ms)
    engine = LiveEngine(spec, {}, _config())
    with pytest.raises(HoldoutError, match="holdout"):
        replay_bars(engine, inside)
    assert engine.history_length == 0 and engine.last_base_time is None
    # Candle terakhir saja yang menyentuh awal holdout pun ditolak.
    edge = bars.assign(open_time=bars["open_time"] - bars["open_time"].iloc[-1] + PROJECT_HOLDOUT.start_ms - HOUR + 1)
    with pytest.raises(HoldoutError):
        replay_bars(LiveEngine(spec, {}, _config()), edge)
    before = bars.assign(open_time=bars["open_time"] - bars["open_time"].iloc[-1] + PROJECT_HOLDOUT.start_ms - HOUR)
    assert replay_bars(LiveEngine(spec, {}, _config()), before).n_bars == len(bars)
    # Penjagaan hanya bisa dimatikan secara eksplisit (dipakai tes mesin dengan data buatan).
    assert replay_bars(LiveEngine(spec, {}, _config()), inside, holdout=None).n_bars == len(bars)


def test_empty_frame_gives_an_empty_result():
    bars, spec = _setup()
    result = replay_bars(LiveEngine(spec, {}, _config()), bars.iloc[:0])
    assert result.n_trades == 0 and result.n_bars == 0


# ---------------------------------------------------------------------- rekaman pesan WebSocket
def _stream(connection, **kwargs):
    async def connect(url):
        return connection

    return KlineStream("BTCUSDT", "1h", connect=connect, fetch_bars=lambda a, b: [], max_retries=0, **kwargs)


def _feed(stream, engine):
    async def run():
        try:
            async for bar in stream.bars():
                engine.on_bar(bar)
        except StreamError as exc:
            return exc
        return None

    return asyncio.run(run())


def test_recorded_websocket_messages_replay_to_the_same_trades(tmp_path):
    bars, spec = _setup()
    rows = list(frame_bars(bars))
    messages = []
    for row in rows:
        messages.append(kline_message(row, closed=False, interval="1h"))
        messages.append(kline_message(row, interval="1h"))
    messages.insert(3, json.dumps({"e": "lain"}))

    record_path = tmp_path / "rekaman" / "ws.jsonl"
    live_engine = LiveEngine(spec, {}, _config())
    inner = FakeConnection([*messages[:40], *(m.encode("utf-8") for m in messages[40:])])
    recorder = RecordingConnection(inner, record_path)
    exc = _feed(_stream(recorder), live_engine)
    assert isinstance(exc, StreamError) and inner.closed  # koneksi tiruan habis; penutupan diteruskan ke dalam
    lines = record_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(messages)
    assert json.loads(lines[0]) == {"raw": messages[0]}
    assert json.loads(lines[-1]) == {"raw": messages[-1]}  # pesan biner direkam sebagai teks

    replay_engine = LiveEngine(spec, {}, _config())
    connection = ReplayConnection.from_file(record_path)
    stream = _stream(connection)
    finished = _feed(stream, replay_engine)
    assert isinstance(finished, ReplayFinished) and connection.closed
    assert stream.ignored_messages == 1

    direct = LiveEngine(spec, {}, _config())
    for row in rows:
        direct.on_bar(row)
    for engine in (live_engine, replay_engine):
        pd.testing.assert_frame_equal(engine.result().trades, direct.result().trades, check_exact=True)
        pd.testing.assert_frame_equal(engine.result().equity, direct.result().equity, check_exact=True)
    assert direct.result().n_trades > 5


def test_recording_appends_across_connections(tmp_path):
    path = tmp_path / "ws.jsonl"

    async def run():
        for text in ("a", "b"):
            connection = RecordingConnection(FakeConnection([text]), path)
            assert await connection.recv() == text
            await connection.close()

    asyncio.run(run())
    assert [json.loads(line)["raw"] for line in path.read_text(encoding="utf-8").splitlines()] == ["a", "b"]


def test_replay_connection_accepts_dicts_and_skips_blank_lines(tmp_path):
    async def run(connection):
        out = []
        with pytest.raises(ReplayFinished, match="habis"):
            while True:
                out.append(await connection.recv())
        return out

    assert asyncio.run(run(ReplayConnection([{"a": 1}, "teks"]))) == ['{"a": 1}', "teks"]
    path = tmp_path / "ws.jsonl"
    path.write_text('{"raw": "x"}\n\n{"raw": "y"}\n', encoding="utf-8")
    assert asyncio.run(run(ReplayConnection.from_file(path))) == ["x", "y"]
    assert issubclass(ReplayFinished, StreamError)
