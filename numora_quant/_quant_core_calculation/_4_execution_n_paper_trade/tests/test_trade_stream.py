"""Pembaca stream aggTrade (footprint, hanya layar): urut, tanpa ganda, lubang dilaporkan; tanpa jaringan."""

from __future__ import annotations

import asyncio
import contextlib
import json

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.binance_client import BinanceRestClient
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_ws import AggTradeEvent
from numora_quant._quant_core_calculation._1_data_n_research.tests._binance_fakes import FakeResponse, FakeSession
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.stream import (
    StreamBlockedError,
    StreamError,
    websockets_connect,
)
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.trade_stream import (
    MAX_BACKFILL_PAGES,
    TradeGap,
    TradeStream,
    rest_trade_fetcher,
)

from ._helpers import T0, FakeClock, FakeConnection, FakeNetwork, Hang


def trade(k: int, symbol: str = "BTCUSDT") -> AggTradeEvent:
    """aggTrade buatan dengan id `k`, waktu T0 + k*10 ms; genap = pembeli maker (agresor jual)."""
    return AggTradeEvent(
        symbol=symbol,
        event_time=T0 + k * 10 + 5,
        agg_trade_id=k,
        price=100.0 + k,
        quantity=0.5,
        first_trade_id=k * 3,
        last_trade_id=k * 3 + 2,
        trade_time=T0 + k * 10,
        buyer_is_maker=k % 2 == 0,
    )


def payload(k: int, symbol: str = "BTCUSDT") -> dict:
    t = trade(k, symbol)
    return {
        "e": "aggTrade",
        "E": t.event_time,
        "s": symbol,
        "a": k,
        "p": str(t.price),
        "q": "0.5",
        "nq": "0.4",
        "f": t.first_trade_id,
        "l": t.last_trade_id,
        "T": t.trade_time,
        "m": t.buyer_is_maker,
        "st": 1,
    }


def msg(k: int, symbol: str = "BTCUSDT") -> str:
    return json.dumps(payload(k, symbol))


def no_fetch(from_id: int) -> list[AggTradeEvent]:
    raise AssertionError(f"REST tidak boleh dipanggil (fromId={from_id})")


class Server:
    """REST tiruan: melayani `ids` (urut) dengan id >= from_id, paling banyak `page` per panggilan."""

    def __init__(self, ids, page=1000, fail_on=()):
        self.ids = sorted(ids)
        self.page = page
        self.fail_on = set(fail_on)
        self.calls: list[int] = []

    def __call__(self, from_id):
        self.calls.append(from_id)
        if len(self.calls) in self.fail_on:
            raise OSError("REST gangguan")
        return [trade(k) for k in self.ids if k >= from_id][: self.page]


def make(network, *, fetch=no_fetch, last=None, statuses=None, clock=None, **kwargs):
    clock = clock or FakeClock(T0)
    kwargs.setdefault("max_retries", 0)
    kwargs.setdefault("stale_seconds", 0.05)
    stream = TradeStream(
        "btcusdt",
        last_trade_id=last,
        connect=network.connect,
        fetch_trades=fetch,
        on_status=None if statuses is None else lambda kind, fields: statuses.append((kind, fields)),
        now=clock,
        sleep=clock.sleep,
        rng=lambda: 0.0,
        **kwargs,
    )
    return stream, clock


def drain(stream, limit=None, on_item=None):
    """Kumpulkan keluaran sampai stream berhenti. Mengembalikan (daftar, exception atau None)."""

    async def run():
        out = []
        try:
            async with contextlib.aclosing(stream.events()) as source:
                async for item in source:
                    out.append(item)
                    if on_item is not None:
                        on_item(item)
                    if limit is not None and len(out) >= limit:
                        break
        except StreamError as exc:
            return out, exc
        return out, None

    return asyncio.run(run())


def ids(items):
    return [("gap", i.after_id, i.before_id) if isinstance(i, TradeGap) else i.agg_trade_id for i in items]


# ---------------------------------------------------------------------- pesan
def test_normal_sequence_is_parsed_and_counted():
    network = FakeNetwork([FakeConnection([msg(1), msg(2), msg(3)])])
    stream, _ = make(network)
    items, exc = drain(stream)
    assert ids(items) == [1, 2, 3]
    assert items[0] == trade(1) and items[1].buyer_is_maker is True  # m true = agresor jual
    assert stream.url == "wss://fstream.binance.com/market/ws/btcusdt@aggTrade" and network.urls == [stream.url]
    assert stream.symbol == "BTCUSDT"
    assert stream.last_trade_id == 3 and stream.last_trade_time == T0 + 30
    assert stream.last_message_at == T0 / 1000.0
    assert isinstance(exc, StreamError) and stream.connected is False
    assert network.connections[0].closed


def test_duplicates_and_older_ids_are_dropped():
    network = FakeNetwork([FakeConnection([msg(1), msg(2), msg(2), msg(1), msg(3)])])
    stream, _ = make(network)
    items, _ = drain(stream)
    assert ids(items) == [1, 2, 3] and stream.duplicates == 2


def test_bad_and_foreign_messages_are_ignored():
    script = [
        "bukan json",
        json.dumps([1, 2]),
        json.dumps({"e": "kline", "s": "BTCUSDT"}),
        json.dumps({"e": "aggTrade", "s": "BTCUSDT"}),  # field kurang
        json.dumps({"result": None, "id": 1}),
        msg(1, symbol="ETHUSDT"),
        msg(1).encode("utf-8"),  # biner tetap dibaca
        json.dumps({"stream": "btcusdt@aggTrade", "data": payload(2)}),  # bentuk gabungan
    ]
    network = FakeNetwork([FakeConnection(script)])
    stream, _ = make(network)
    items, _ = drain(stream)
    assert ids(items) == [1, 2] and stream.ignored_messages == 6


def test_first_trade_without_owned_id_needs_no_rest():
    network = FakeNetwork([FakeConnection([msg(500), msg(501)])])
    stream, _ = make(network)
    items, _ = drain(stream)
    assert ids(items) == [500, 501]


def test_id_jump_inside_one_connection_does_not_call_rest():
    network = FakeNetwork([FakeConnection([msg(1), msg(5), msg(40), msg(41)])])
    stream, _ = make(network, fetch=no_fetch)
    items, _ = drain(stream)
    assert ids(items) == [1, 5, 40, 41] and stream.gaps == 0 and stream.backfilled == 0


def test_contiguous_first_trade_after_owned_id_needs_no_rest():
    network = FakeNetwork([FakeConnection([msg(11), msg(12)])])
    stream, _ = make(network, last=10)
    items, _ = drain(stream)
    assert ids(items) == [11, 12]


def test_duplicate_first_trade_does_not_skip_the_gap_check():
    # Transaksi ganda tidak membuktikan sambungan bersambung: lubang diperiksa pada transaksi BARU pertama.
    server = Server(range(11, 16))
    network = FakeNetwork([FakeConnection([msg(9), msg(10), msg(15)])])
    stream, _ = make(network, last=10, fetch=server)
    items, _ = drain(stream)
    assert ids(items) == [11, 12, 13, 14, 15] and stream.duplicates == 2
    assert server.calls == [11] and stream.backfilled == 4 and stream.gaps == 0


def test_duplicate_then_jump_is_backfilled_from_rest():
    server = Server([2, 3])
    network = FakeNetwork([FakeConnection([msg(1), msg(3)])])
    stream, _ = make(network, last=1, fetch=server)
    items, _ = drain(stream)
    assert ids(items) == [2, 3] and stream.backfilled == 1 and stream.gaps == 0 and stream.duplicates == 1


def test_duplicate_then_jump_without_rest_is_a_gap():
    network = FakeNetwork([FakeConnection([msg(1), msg(3)])])
    stream, _ = make(network, last=1, max_backfill_pages=0)
    items, _ = drain(stream)
    assert ids(items) == [("gap", 1, 3), 3] and stream.gaps == 1


# ---------------------------------------------------------------------- penambalan
def test_reconnect_without_gap():
    statuses = []
    network = FakeNetwork(
        [FakeConnection([msg(1), msg(2), ConnectionError("putus")]), FakeConnection([msg(2), msg(3)])]
    )
    stream, clock = make(network, statuses=statuses, max_retries=1)
    items, _ = drain(stream, limit=3)
    assert ids(items) == [1, 2, 3] and stream.duplicates == 1
    assert stream.reconnects == 1 and clock.sleeps == [1.0]
    assert [k for k, _ in statuses] == ["connected", "reconnect", "connected"]
    assert "ConnectionError: putus" in statuses[1][1]["reason"]


def test_gap_after_reconnect_is_filled_across_pages():
    statuses = []
    server = Server(range(1, 100), page=3)
    network = FakeNetwork([FakeConnection([msg(1), msg(2), ConnectionError("putus")]), FakeConnection([msg(10)])])
    stream, _ = make(network, fetch=server, statuses=statuses, max_retries=1)
    items, _ = drain(stream, limit=10)
    assert ids(items) == list(range(1, 11))
    assert items[2] == trade(3)  # isi dari REST
    assert server.calls == [3, 6, 9]
    assert stream.backfilled == 7 and stream.gaps == 0
    assert ("backfill", {"count": 7, "reason": "gap", "complete": True, "pages": 3, "error": ""}) in statuses


def test_owned_last_trade_id_is_filled_on_first_connect():
    server = Server([5, 6, 7, 8])
    network = FakeNetwork([FakeConnection([msg(8)])])
    stream, _ = make(network, fetch=server, last=4)
    items, _ = drain(stream)
    assert ids(items) == [5, 6, 7, 8] and server.calls == [5]


def test_sparse_ids_returned_by_rest_from_the_target_are_not_a_gap():
    server = Server([20, 21])
    network = FakeNetwork([FakeConnection([msg(20), msg(21)])])
    stream, _ = make(network, fetch=server, last=2)
    items, _ = drain(stream)
    assert ids(items) == [20, 21]
    assert stream.gaps == 0 and stream.backfilled == 0 and server.calls == [3]


def test_unsorted_and_overlapping_rest_page_is_filtered():
    network = FakeNetwork([FakeConnection([msg(6)])])
    stream, _ = make(network, fetch=lambda f: [trade(k) for k in (5, 2, 4, 3, 1, 7)], last=2)
    items, _ = drain(stream)
    assert ids(items) == [3, 4, 5, 6]


def test_rest_failure_gives_one_gap_then_stream_continues():
    statuses = []
    server = Server(range(1, 100), page=2, fail_on={2})
    network = FakeNetwork([FakeConnection([msg(1), ConnectionError("putus")]), FakeConnection([msg(9), msg(10)])])
    stream, _ = make(network, fetch=server, statuses=statuses, max_retries=1)
    items, _ = drain(stream, limit=6)
    assert ids(items) == [1, 2, 3, ("gap", 3, 9), 9, 10]
    gap = items[3]
    assert gap == TradeGap(after_id=3, before_id=9, start_ms=T0 + 30, end_ms=T0 + 90)
    assert stream.gaps == 1 and stream.backfilled == 2 and stream.last_trade_id == 10
    backfill = [f for k, f in statuses if k == "backfill"][0]
    assert backfill["complete"] is False and "OSError: REST gangguan" in backfill["error"]


def test_rest_failure_on_first_page_uses_owned_id_and_unknown_time():
    network = FakeNetwork([FakeConnection([msg(9)])])
    stream, _ = make(network, fetch=Server([], fail_on={1}), last=4)
    items, _ = drain(stream)
    assert items[0] == TradeGap(after_id=4, before_id=9, start_ms=None, end_ms=T0 + 90)
    assert ids(items[1:]) == [9]


def test_page_limit_reached_gives_gap():
    server = Server(range(1, 100), page=2)
    network = FakeNetwork([FakeConnection([msg(20)])])
    stream, _ = make(network, fetch=server, last=1, max_backfill_pages=3)
    items, _ = drain(stream)
    assert ids(items) == [2, 3, 4, 5, 6, 7, ("gap", 7, 20), 20]
    assert len(server.calls) == 3 and stream.gaps == 1


def test_zero_pages_means_report_gap_without_rest():
    network = FakeNetwork([FakeConnection([msg(20)])])
    stream, _ = make(network, last=1, max_backfill_pages=0)
    items, _ = drain(stream)
    assert ids(items) == [("gap", 1, 20), 20]


def test_empty_rest_page_before_target_gives_gap():
    server = Server([2, 3])  # lalu kosong: REST belum punya id 4..19
    network = FakeNetwork([FakeConnection([msg(20)])])
    stream, _ = make(network, fetch=server, last=1)
    items, _ = drain(stream)
    assert ids(items) == [2, 3, ("gap", 3, 20), 20] and server.calls == [2, 4]


def test_rest_page_that_does_not_advance_gives_gap():
    network = FakeNetwork([FakeConnection([msg(20)])])
    stream, _ = make(network, fetch=lambda f: [trade(1)], last=1)
    items, _ = drain(stream)
    assert ids(items) == [("gap", 1, 20), 20]


def test_cancellation_during_rest_is_not_swallowed():
    def fetch(from_id):
        raise asyncio.CancelledError

    network = FakeNetwork([FakeConnection([msg(20)])])
    stream, _ = make(network, fetch=fetch, last=1)
    with pytest.raises(asyncio.CancelledError):
        drain(stream)


# ---------------------------------------------------------------------- koneksi
def test_silent_connection_is_replaced():
    statuses = []
    network = FakeNetwork([FakeConnection([msg(1), Hang()]), FakeConnection([msg(2)])])
    stream, _ = make(network, statuses=statuses, max_retries=1)
    items, _ = drain(stream, limit=2)
    assert ids(items) == [1, 2]
    assert statuses[1] == ("reconnect", {"reason": "tidak ada pesan", "delay": 1.0})
    assert network.connections[0].closed


class _AgingConnection(FakeConnection):
    def __init__(self, script, clock, seconds):
        super().__init__(script)
        self.clock = clock
        self.seconds = seconds

    async def recv(self):
        self.clock.advance(self.seconds)
        return await super().recv()


def test_connection_is_rotated_and_the_next_one_is_checked_for_a_gap():
    clock = FakeClock(T0)
    statuses = []
    first = _AgingConnection([msg(1), msg(2), msg(3), msg(4)], clock, 40.0)
    server = Server([4, 5, 6])
    network = FakeNetwork([first, FakeConnection([msg(6)])])
    stream, _ = make(network, clock=clock, statuses=statuses, fetch=server, max_connection_seconds=100.0)
    items, _ = drain(stream)
    assert ids(items) == [1, 2, 3, 4, 5, 6] and server.calls == [4]
    assert [f for k, f in statuses if k == "rotate"] == [{"age_seconds": 120.0}]
    assert clock.sleeps == [] and stream.reconnects == 0


def test_rotation_when_waiting_times_out_at_the_age_limit():
    clock = FakeClock(T0)
    statuses = []
    first = _AgingConnection([msg(1), Hang()], clock, 60.0)  # umur 60 lalu 120 detik saat menunggu
    network = FakeNetwork([first, FakeConnection([msg(2)])])
    stream, _ = make(network, clock=clock, statuses=statuses, max_connection_seconds=100.0)
    items, _ = drain(stream, limit=2)
    assert ids(items) == [1, 2]
    assert [f for k, f in statuses if k == "rotate"] == [{"age_seconds": 120.0}] and stream.reconnects == 0


@pytest.mark.parametrize("code", [403, 418, 451])
def test_permanent_rejection_raises_blocked(code):
    class Handshake(Exception):
        def __init__(self):
            super().__init__(f"HTTP {code}")
            self.status_code = code

    network = FakeNetwork([Handshake(), FakeConnection([msg(1)])])
    stream, clock = make(network, max_retries=None)
    items, exc = drain(stream)
    assert items == [] and isinstance(exc, StreamBlockedError) and str(code) in str(exc)
    assert clock.sleeps == [] and len(network.urls) == 1


def test_failed_connects_back_off_then_give_up_after_max_retries():
    statuses = []
    network = FakeNetwork([OSError("dns")] * 3)
    stream, clock = make(network, max_retries=2, statuses=statuses)
    items, exc = drain(stream)
    assert items == [] and clock.sleeps == [1.0, 2.0]
    assert isinstance(exc, StreamError) and not isinstance(exc, StreamBlockedError) and "3 kali" in str(exc)
    assert stream.reconnects == 2 and [f["delay"] for _, f in statuses] == [1.0, 2.0]


def test_drops_count_toward_max_retries_and_reset_after_a_message():
    network = FakeNetwork([OSError("a"), FakeConnection([msg(1)]), FakeConnection([])])
    stream, clock = make(network, max_retries=1)
    items, exc = drain(stream)
    assert ids(items) == [1] and clock.sleeps == [1.0, 1.0]
    assert isinstance(exc, StreamError) and "2 kali" in str(exc)


def test_backoff_and_jitter():
    stream, _ = make(FakeNetwork([]))
    assert [stream.backoff(n) for n in range(1, 9)] == [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 60.0, 60.0]
    jittery = TradeStream("BTCUSDT", connect=FakeNetwork([]).connect, fetch_trades=no_fetch, rng=lambda: 1.0)
    assert jittery.backoff(1) == 1.25 and jittery.backoff(10) == 75.0


def test_stop_ends_events():
    network = FakeNetwork([FakeConnection([msg(1), msg(2), msg(3)])])
    stream, _ = make(network)
    items, exc = drain(stream, on_item=lambda item: stream.stop())
    assert ids(items) == [1] and exc is None and network.connections[0].closed


def test_stop_during_backoff_ends_without_new_connection():
    network = FakeNetwork([OSError("a"), FakeConnection([msg(1)])])
    clock = FakeClock(T0)
    stream = TradeStream("BTCUSDT", connect=network.connect, fetch_trades=no_fetch, now=clock, rng=lambda: 0.0)

    async def sleep(seconds):
        stream.stop()

    stream._sleep = sleep
    items, exc = drain(stream)
    assert items == [] and exc is None and len(network.urls) == 1


def test_stop_after_a_dropped_connection_returns_without_reconnect():
    clock = FakeClock(T0)
    network = FakeNetwork([])
    stream = TradeStream("BTCUSDT", connect=network.connect, fetch_trades=no_fetch, now=clock, sleep=clock.sleep)

    class StopOnClose(FakeConnection):
        async def close(self):
            stream.stop()
            await super().close()

    network.attempts = [StopOnClose([msg(1), ConnectionError("x")])]
    items, exc = drain(stream)
    assert ids(items) == [1] and exc is None and clock.sleeps == [] and len(network.urls) == 1


def test_close_errors_are_ignored():
    class BadClose(FakeConnection):
        async def close(self):
            raise OSError("sudah mati")

    network = FakeNetwork([BadClose([msg(1)])])
    stream, _ = make(network)
    items, exc = drain(stream)
    assert ids(items) == [1] and isinstance(exc, StreamError)


def test_invalid_arguments():
    connect = FakeNetwork([]).connect
    with pytest.raises(ValueError):
        TradeStream("BTCUSDT", connect=connect, fetch_trades=no_fetch, stale_seconds=0)
    with pytest.raises(ValueError):
        TradeStream("BTCUSDT", connect=connect, fetch_trades=no_fetch, max_backfill_pages=-1)


def test_defaults_use_websockets_and_rest_client():
    stream = TradeStream("BTCUSDT", market="spot")
    assert stream._connect is websockets_connect
    assert stream.max_backfill_pages == MAX_BACKFILL_PAGES == 20
    assert stream.url == "wss://stream.binance.com:9443/ws/btcusdt@aggTrade"
    assert stream.stale_seconds == 60.0 and stream.max_connection_seconds == 23 * 3600.0


# ---------------------------------------------------------------------- pengambil REST
def test_rest_trade_fetcher_converts_rows_and_sorts():
    rows = [{k: v for k, v in payload(k).items() if k not in ("e", "E", "s", "st")} for k in (8, 7)]
    session = FakeSession([FakeResponse(200, rows)])
    client = BinanceRestClient("futures", session=session, sleep=lambda s: None)
    fetch = rest_trade_fetcher("btcusdt", client)
    out = fetch(7)
    url, params = session.calls[0]
    assert url == "https://fapi.binance.com/fapi/v1/aggTrades"
    assert params == {"symbol": "BTCUSDT", "limit": 1000, "fromId": 7}
    assert [t.agg_trade_id for t in out] == [7, 8]
    assert out[0] == AggTradeEvent("BTCUSDT", T0 + 70, 7, 107.0, 0.5, 21, 23, T0 + 70, False)


# ---------------------------------------------------------------------- settled
class _Watched(FakeConnection):
    """Koneksi yang mencatat `stream.settled` tepat saat ditutup."""

    def __init__(self, script, seen):
        super().__init__(script)
        self.seen = seen
        self.stream = None

    async def close(self):
        self.seen.append(("close", self.stream.settled))
        await super().close()


def _watch(stream, *connections):
    for connection in connections:
        connection.stream = stream


def test_settled_follows_the_first_checked_trade_of_each_connection():
    seen: list = []
    first = _Watched([msg(1), msg(2), ConnectionError("putus")], seen)
    second = _Watched([msg(4), msg(5)], seen)
    network = FakeNetwork([first, second])
    stream, _ = make(network, fetch=Server([3, 4]), max_retries=1)
    _watch(stream, first, second)
    assert stream.settled is False  # belum tersambung
    items, _ = drain(stream, limit=5, on_item=lambda item: seen.append((item.agg_trade_id, stream.settled)))
    assert ids(items) == [1, 2, 3, 4, 5]
    assert seen == [
        (1, False),  # transaksi pertama koneksi baru belum selesai diperiksa saat diteruskan
        (2, True),
        ("close", False),  # putus: tidak utuh lagi sebelum koneksi ditutup
        (3, False),  # hasil tambalan REST: belum utuh
        (4, False),
        (5, True),
        ("close", True),  # pembaca berhenti sendiri (seperti pembatalan): status terakhir dibiarkan
    ]


def test_duplicates_alone_never_settle_the_stream():
    async def run():
        network = FakeNetwork([FakeConnection([msg(9), msg(10), Hang()])])
        stream, _ = make(network, last=10, stale_seconds=60.0)
        source = stream.events()
        task = asyncio.ensure_future(source.__anext__())
        for _ in range(20):
            await asyncio.sleep(0)
        assert stream.connected is True and stream.duplicates == 2
        assert stream.settled is False
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        await source.aclose()

    asyncio.run(run())


def test_settled_is_kept_when_the_task_is_cancelled():
    async def run():
        network = FakeNetwork([FakeConnection([msg(1), msg(2), Hang()])])
        stream, _ = make(network, stale_seconds=60.0)
        got = []

        async def read():
            async for item in stream.events():
                got.append(item)

        task = asyncio.ensure_future(read())
        for _ in range(20):
            await asyncio.sleep(0)
        assert ids(got) == [1, 2] and stream.settled is True
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        assert stream.settled is True and stream.connected is False and network.connections[0].closed

    asyncio.run(run())


def test_settled_is_off_before_closing_a_silent_connection():
    seen: list = []
    silent = _Watched([msg(1), msg(2), Hang()], seen)
    network = FakeNetwork([silent, FakeConnection([msg(3)])])
    stream, _ = make(network, max_retries=1)
    _watch(stream, silent)
    items, _ = drain(stream, limit=3)
    assert ids(items) == [1, 2, 3] and seen == [("close", False)]


def test_settled_is_off_before_closing_a_rotated_connection():
    clock = FakeClock(T0)
    seen: list = []

    class Aging(_Watched):
        async def recv(self):
            clock.advance(40.0)
            return await super().recv()

    old = Aging([msg(1), msg(2), msg(3), msg(9)], seen)  # umur 120 dtk setelah id 3: diganti sebelum id 9
    network = FakeNetwork([old, FakeConnection([msg(4)])])
    stream, _ = make(network, clock=clock, max_connection_seconds=100.0)
    _watch(stream, old)
    items, _ = drain(stream, limit=4)
    assert ids(items) == [1, 2, 3, 4] and seen == [("close", False)]
