"""Pembaca stream kline: hanya candle tutup, urut, tanpa lubang; sambung ulang; semuanya tanpa jaringan luar."""

from __future__ import annotations

import asyncio
import contextlib
import http
import json

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.features.incremental.bar import Bar
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.stream import (
    CLOSE_MARGIN_MS,
    FATAL_STATUS,
    KlineStream,
    StreamBlockedError,
    StreamError,
    StreamGapError,
    rest_fetcher,
    websockets_connect,
)

from ._helpers import MINUTE, T0, FakeClock, FakeConnection, FakeNetwork, Hang, flat_bar, kline_message


def bar(k: int, price: float = 100.0) -> Bar:
    return flat_bar(T0 + k * MINUTE, price + k)


def msg(k: int, **kwargs) -> str:
    return kline_message(bar(k), **kwargs)


def no_fetch(start_ms: int, end_ms: int) -> list[Bar]:
    raise AssertionError(f"REST tidak boleh dipanggil ({start_ms}, {end_ms})")


def make(network, *, clock=None, fetch=no_fetch, last=None, statuses=None, **kwargs):
    clock = clock or FakeClock(T0 + 60 * MINUTE)
    kwargs.setdefault("max_retries", 0)
    kwargs.setdefault("stale_seconds", 0.05)
    stream = KlineStream(
        "BTCUSDT",
        "1m",
        last_open_time=last,
        connect=network.connect,
        fetch_bars=fetch,
        on_status=None if statuses is None else lambda kind, fields: statuses.append((kind, fields)),
        now=clock,
        sleep=clock.sleep,
        rng=lambda: 0.0,
        **kwargs,
    )
    return stream, clock


def drain(stream, limit=None):
    """Kumpulkan candle sampai stream berhenti. Mengembalikan (daftar candle, exception atau None)."""

    async def run():
        out = []
        try:
            async with contextlib.aclosing(stream.bars()) as source:
                async for item in source:
                    out.append(item)
                    if limit is not None and len(out) >= limit:
                        break
        except StreamError as exc:
            return out, exc
        return out, None

    return asyncio.run(run())


def times(bars):
    return [(b.open_time - T0) // MINUTE for b in bars]


# ---------------------------------------------------------------------- pesan
def test_only_closed_candles_are_emitted_and_forming_is_kept_for_the_chart():
    network = FakeNetwork([FakeConnection([msg(0, closed=False), msg(0), msg(1, closed=False)])])
    stream, _ = make(network)
    bars, exc = drain(stream)
    assert times(bars) == [0]
    assert bars[0] == Bar(T0, 100.0, 100.0, 100.0, 100.0, 1.0, 0.5)  # taker buy ikut terbaca
    assert stream.forming is not None and stream.forming.open_time == T0 + MINUTE
    assert isinstance(exc, StreamError) and stream.last_open_time == T0
    assert network.connections[0].closed


def test_forming_is_cleared_when_the_candle_closes():
    network = FakeNetwork([FakeConnection([msg(0, closed=False), msg(0)])])
    stream, _ = make(network)
    drain(stream)
    assert stream.forming is None


def test_url_is_the_market_path_of_the_futures_stream():
    network = FakeNetwork([FakeConnection([msg(0)])])
    stream, _ = make(network)
    drain(stream)
    assert stream.url == "wss://fstream.binance.com/market/ws/btcusdt@kline_1m"
    assert network.urls == [stream.url]
    assert stream.symbol == "BTCUSDT" and stream.step == MINUTE


def test_duplicates_and_older_candles_are_dropped():
    network = FakeNetwork([FakeConnection([msg(0), msg(1), msg(1), msg(0), msg(2)])])
    stream, _ = make(network)
    bars, _ = drain(stream)
    assert times(bars) == [0, 1, 2]
    assert stream.duplicates == 2 and stream.backfilled == 0


def test_messages_that_are_not_our_kline_are_ignored():
    script = [
        "bukan json",
        json.dumps([1, 2]),
        json.dumps({"e": "aggTrade", "s": "BTCUSDT"}),
        json.dumps({"result": None, "id": 1}),
        msg(0, symbol="ETHUSDT"),
        kline_message(bar(0), interval="5m"),
        msg(0).encode("utf-8"),  # pesan biner tetap dibaca
        json.dumps({"stream": "btcusdt@kline_1m", "data": json.loads(msg(1))}),  # bentuk gabungan
    ]
    network = FakeNetwork([FakeConnection(script)])
    stream, _ = make(network)
    bars, _ = drain(stream)
    assert times(bars) == [0, 1]
    assert stream.ignored_messages == 6


def test_first_candle_starts_anywhere_when_nothing_is_owned_yet():
    network = FakeNetwork([FakeConnection([msg(7), msg(8)])])
    stream, _ = make(network)
    bars, _ = drain(stream)
    assert times(bars) == [7, 8]


# ---------------------------------------------------------------------- lubang
def test_gap_inside_the_stream_is_filled_from_rest():
    calls = []

    def fetch(start_ms, end_ms):
        calls.append((start_ms, end_ms))
        return [bar(3), bar(1), bar(2), bar(0), bar(4)]  # tidak urut dan berlebih: disaring

    statuses = []
    network = FakeNetwork([FakeConnection([msg(0), msg(4), msg(5)])])
    stream, _ = make(network, fetch=fetch, statuses=statuses)
    bars, _ = drain(stream)
    assert times(bars) == [0, 1, 2, 3, 4, 5]
    assert calls == [(T0 + MINUTE, T0 + 3 * MINUTE)]
    assert stream.backfilled == 3
    assert ("backfill", {"count": 3, "reason": "gap"}) in statuses
    assert bars[2].open_time == bar(2).open_time and bars[2].close == bar(2).close  # isi dari REST


@pytest.mark.parametrize(
    ("returned", "match"),
    [
        ([], "mulai waktu buka"),
        ([1], "mulai waktu buka"),
        ([1, 3], "tidak mengembalikan candle"),
        ([2, 3], "tidak mengembalikan candle"),
    ],
)
def test_gap_that_rest_cannot_fill_stops_the_stream(returned, match):
    network = FakeNetwork([FakeConnection([msg(0), msg(4), msg(5)])])
    stream, _ = make(network, fetch=lambda a, b: [bar(k) for k in returned])
    bars, exc = drain(stream)
    assert times(bars) == [0]
    assert isinstance(exc, StreamGapError) and match in str(exc)
    assert stream.last_open_time == T0  # candle sesudah lubang tidak ikut diterima
    assert network.connections[0].closed and not network.attempts


def test_gap_fill_refuses_a_candle_that_is_not_closed_yet_by_the_local_clock():
    clock = FakeClock(T0 + 3 * MINUTE)  # candle 2 baru tutup tepat sekarang: belum melewati margin 2 detik
    network = FakeNetwork([FakeConnection([msg(0), msg(3)])])
    stream, _ = make(network, clock=clock, fetch=lambda a, b: [bar(1), bar(2)])
    bars, exc = drain(stream)
    assert times(bars) == [0] and isinstance(exc, StreamGapError)


# ---------------------------------------------------------------------- mengejar ketinggalan saat tersambung
@pytest.mark.parametrize(("seconds_after", "expected"), [(1.0, [1, 2, 3]), (1.999, [1, 2, 3]), (2.0, [1, 2, 3, 4])])
def test_catch_up_on_connect_only_takes_candles_closed_for_two_seconds(seconds_after, expected):
    calls = []

    def fetch(start_ms, end_ms):
        calls.append((start_ms, end_ms))
        return [bar(k) for k in range(0, 6)]  # candle 5 masih berjalan

    clock = FakeClock(T0 + 5 * MINUTE + int(seconds_after * 1000))
    statuses = []
    network = FakeNetwork([FakeConnection([msg(4), msg(5)])])
    stream, _ = make(network, clock=clock, fetch=fetch, last=T0, statuses=statuses)
    bars, _ = drain(stream)
    assert CLOSE_MARGIN_MS == 2000
    assert times(bars) == [1, 2, 3, 4, 5]  # candle 4 datang dari REST atau dari WebSocket, tidak pernah ganda
    assert calls[0] == (T0 + MINUTE, T0 + 5 * MINUTE + int(seconds_after * 1000))
    assert stream.backfilled == len(expected)
    assert statuses[0][0] == "connected" and statuses[0][1]["url"] == stream.url
    assert statuses[1] == ("backfill", {"count": len(expected), "reason": "catch_up"})
    assert stream.duplicates == (1 if len(expected) == 4 else 0)


def test_catch_up_with_nothing_new_is_silent():
    statuses = []
    network = FakeNetwork([FakeConnection([msg(1)])])
    clock = FakeClock(T0 + MINUTE + 500)
    stream, _ = make(network, clock=clock, fetch=lambda a, b: [bar(1)], last=T0, statuses=statuses)
    bars, _ = drain(stream)
    assert times(bars) == [1] and stream.backfilled == 0
    assert [kind for kind, _ in statuses] == ["connected"]


def test_catch_up_with_a_hole_in_rest_stops_the_stream():
    network = FakeNetwork([FakeConnection([msg(9)])])
    stream, _ = make(network, fetch=lambda a, b: [bar(1), bar(3)], last=T0)
    bars, exc = drain(stream)
    assert bars == [] and isinstance(exc, StreamGapError)


def test_rest_failure_during_catch_up_reconnects_instead_of_crashing():
    attempts = []

    def fetch(start_ms, end_ms):
        attempts.append(start_ms)
        if len(attempts) == 1:
            raise OSError("REST sedang gangguan")
        return [bar(1), bar(2)]

    statuses = []
    network = FakeNetwork([FakeConnection([msg(3)]), FakeConnection([msg(3)])])
    stream, clock = make(network, fetch=fetch, last=T0, statuses=statuses, max_retries=1)
    bars, _ = drain(stream)
    assert times(bars) == [1, 2, 3]
    assert clock.sleeps[0] == 1.0 and stream.reconnects >= 1
    assert "REST sedang gangguan" in statuses[1][1]["reason"]


# ---------------------------------------------------------------------- sambung ulang
def test_reconnect_after_drop_continues_without_duplicates_or_holes():
    fetched = []

    def fetch(start_ms, end_ms):
        fetched.append(start_ms)
        return [bar(2), bar(3)]

    statuses = []
    network = FakeNetwork(
        [FakeConnection([msg(0), msg(1), ConnectionError("putus")]), FakeConnection([msg(3), msg(4)])]
    )
    stream, clock = make(network, fetch=fetch, statuses=statuses, max_retries=1)
    bars, exc = drain(stream, limit=5)
    assert times(bars) == [0, 1, 2, 3, 4] and exc is None
    assert fetched == [T0 + 2 * MINUTE]
    assert stream.reconnects == 1 and clock.sleeps == [1.0]
    kinds = [kind for kind, _ in statuses]
    assert kinds == ["connected", "reconnect", "connected", "backfill"]
    assert "ConnectionError: putus" in statuses[1][1]["reason"] and statuses[1][1]["delay"] == 1.0
    assert all(c.closed for c in network.connections)


def test_backoff_doubles_up_to_sixty_seconds_with_jitter():
    stream, _ = make(FakeNetwork([]))
    assert [stream.backoff(n) for n in range(1, 9)] == [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 60.0, 60.0]
    jittery = KlineStream("BTCUSDT", "1m", connect=FakeNetwork([]).connect, fetch_bars=no_fetch, rng=lambda: 1.0)
    assert jittery.backoff(1) == 1.25 and jittery.backoff(10) == 75.0
    half = KlineStream("BTCUSDT", "1m", connect=FakeNetwork([]).connect, fetch_bars=no_fetch, rng=lambda: 0.5)
    assert half.backoff(3) == 4.5


def test_failed_connects_back_off_then_give_up_after_max_retries():
    statuses = []
    network = FakeNetwork([OSError("dns")] * 4)
    stream, clock = make(network, max_retries=3, statuses=statuses)
    bars, exc = drain(stream)
    assert bars == [] and clock.sleeps == [1.0, 2.0, 4.0]
    assert isinstance(exc, StreamError) and not isinstance(exc, StreamBlockedError)
    assert "4 kali" in str(exc) and "dns" in str(exc)
    assert stream.reconnects == 3 and len(network.urls) == 4
    assert [s[1]["delay"] for s in statuses] == [1.0, 2.0, 4.0]


def test_failure_counter_resets_after_a_message_arrives():
    network = FakeNetwork(
        [OSError("a"), OSError("b"), FakeConnection([msg(0)]), OSError("c"), FakeConnection([msg(1)])]
    )
    stream, clock = make(network, max_retries=3, fetch=lambda a, b: [])
    bars, exc = drain(stream)
    assert times(bars) == [0, 1]
    # Dua gagal (1, 2), lalu pesan masuk; putus dihitung dari 1 lagi, gagal sambung jadi 2, putus lagi 1.
    assert clock.sleeps[:4] == [1.0, 2.0, 1.0, 2.0]
    assert isinstance(exc, StreamError)


def test_unlimited_retries_by_default():
    network = FakeNetwork([OSError("x")] * 12 + [FakeConnection([msg(0)])])
    clock = FakeClock(T0)
    stream = KlineStream(
        "BTCUSDT", "1m", connect=network.connect, fetch_bars=no_fetch, now=clock, sleep=clock.sleep, rng=lambda: 0.0
    )
    assert stream.max_retries is None
    bars, _ = drain(stream, limit=1)
    assert times(bars) == [0]
    assert clock.sleeps == [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 60.0, 60.0, 60.0, 60.0, 60.0, 60.0]


class _Refused(Exception):
    def __init__(self, status_code):
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


class _Response:
    def __init__(self, status_code):
        self.status_code = status_code


class _Handshake(Exception):
    def __init__(self, status_code):
        super().__init__(f"server rejected: HTTP {status_code}")
        self.response = _Response(status_code)


@pytest.mark.parametrize("code", [403, 418, 451])
@pytest.mark.parametrize("kind", [_Refused, _Handshake])
def test_permanent_rejection_is_not_retried(code, kind):
    network = FakeNetwork([kind(code), FakeConnection([msg(0)])])
    stream, clock = make(network, max_retries=None)
    bars, exc = drain(stream)
    assert FATAL_STATUS == (403, 418, 451)
    assert bars == [] and isinstance(exc, StreamBlockedError)
    assert str(code) in str(exc) and stream.url in str(exc)
    assert clock.sleeps == [] and len(network.urls) == 1


@pytest.mark.parametrize("code", [429, 500, 502, 503])
def test_temporary_rejection_is_retried(code):
    network = FakeNetwork([_Handshake(code), FakeConnection([msg(0)])])
    stream, clock = make(network, max_retries=5)
    bars, _ = drain(stream, limit=1)
    assert times(bars) == [0] and clock.sleeps == [1.0]


def test_silent_connection_is_treated_as_dead_and_replaced():
    statuses = []
    network = FakeNetwork([FakeConnection([msg(0), Hang()]), FakeConnection([msg(1)])])
    stream, clock = make(network, statuses=statuses, max_retries=1, fetch=lambda a, b: [], stale_seconds=0.05)
    bars, _ = drain(stream, limit=2)
    assert times(bars) == [0, 1]
    assert statuses[1] == ("reconnect", {"reason": "tidak ada pesan", "delay": 1.0})
    assert network.connections[0].closed and stream.reconnects == 1


class _AgingConnection(FakeConnection):
    """Tiap `recv` memajukan jam tiruan, seolah waktu berjalan di antara pesan."""

    def __init__(self, script, clock, seconds):
        super().__init__(script)
        self.clock = clock
        self.seconds = seconds

    async def recv(self):
        self.clock.advance(self.seconds)
        return await super().recv()


def test_connection_is_rotated_before_the_24_hour_limit():
    clock = FakeClock(T0 + 60 * MINUTE)
    statuses = []
    first = _AgingConnection([msg(0), msg(1), msg(2), msg(3)], clock, 40.0)
    network = FakeNetwork([first, FakeConnection([msg(3), msg(4)])])
    stream, _ = make(
        network, clock=clock, statuses=statuses, max_connection_seconds=100.0, fetch=lambda a, b: [], max_retries=0
    )
    bars, exc = drain(stream)
    # Umur 40, 80, 120 detik: setelah pesan ketiga koneksi diputar; candle 3 datang dari koneksi baru.
    assert times(bars) == [0, 1, 2, 3, 4]
    assert first.closed and len(first.script) == 1
    rotate = [fields for kind, fields in statuses if kind == "rotate"]
    assert rotate == [{"age_seconds": 120.0}]
    assert clock.sleeps == []  # memutar koneksi bukan kegagalan: tanpa jeda
    assert stream.reconnects == 0  # memutar koneksi tidak dihitung sebagai sambung ulang
    assert isinstance(exc, StreamError) and "1 kali" in str(exc)  # skrip habis, max_retries 0


def test_rotation_also_happens_when_the_wait_times_out_at_the_age_limit():
    clock = FakeClock(T0 + 60 * MINUTE)
    statuses = []
    first = _AgingConnection([msg(0), Hang()], clock, 60.0)
    network = FakeNetwork([first, FakeConnection([msg(1)])])
    stream, _ = make(
        network, clock=clock, statuses=statuses, max_connection_seconds=100.0, fetch=lambda a, b: [], max_retries=0
    )
    bars, _ = drain(stream)
    assert times(bars) == [0, 1]
    assert [kind for kind, _ in statuses][:3] == ["connected", "rotate", "connected"]
    assert clock.sleeps == []


def test_default_limits_match_the_documented_binance_rules():
    stream = KlineStream("btcusdt", "1m", connect=FakeNetwork([]).connect, fetch_bars=no_fetch)
    assert stream.stale_seconds == 60.0
    assert stream.max_connection_seconds == 23 * 3600.0  # di bawah batas 24 jam Binance
    assert stream.symbol == "BTCUSDT"


# ---------------------------------------------------------------------- berhenti dan masukan
def test_stop_ends_the_stream_cleanly():
    network = FakeNetwork([FakeConnection([msg(0), msg(1), msg(2)])])
    stream, clock = make(network)

    async def run():
        out = []
        async for item in stream.bars():
            out.append(item)
            if len(out) == 2:
                stream.stop()
        return out

    assert times(asyncio.run(run())) == [0, 1]
    assert network.connections[0].closed and clock.sleeps == []


def test_stop_before_start_never_connects():
    network = FakeNetwork([])
    stream, _ = make(network)
    stream.stop()
    assert drain(stream) == ([], None) and network.urls == []


def test_stop_while_waiting_does_not_reconnect():
    network = FakeNetwork([FakeConnection([msg(0), Hang()])])
    stream, clock = make(network, stale_seconds=0.05)

    async def run():
        out = []
        async for item in stream.bars():
            out.append(item)
            stream.stop()  # diminta berhenti; koneksi lalu diam sampai dianggap mati
        return out

    assert times(asyncio.run(run())) == [0]
    assert clock.sleeps == [] and stream.reconnects == 0


@pytest.mark.parametrize(
    "kwargs",
    [{"interval": "7m"}, {"stale_seconds": 0}, {"stale_seconds": -1}, {"max_connection_seconds": 0}],
)
def test_invalid_settings_are_rejected(kwargs):
    values = {"interval": "1m", **kwargs}
    with pytest.raises(ValueError, match="tidak didukung|harus lebih dari 0"):
        KlineStream("BTCUSDT", values.pop("interval"), connect=FakeNetwork([]).connect, fetch_bars=no_fetch, **values)


def test_testnet_and_spot_urls():
    def url(market):
        return KlineStream("BTCUSDT", "1m", market=market, connect=FakeNetwork([]).connect, fetch_bars=no_fetch).url

    assert url("futures_testnet").startswith("wss://demo-fstream.binance.com")
    assert url("futures_testnet").endswith("btcusdt@kline_1m")
    assert url("spot").endswith("/ws/btcusdt@kline_1m") and "fstream" not in url("spot")


# ---------------------------------------------------------------------- pengambil REST
class _FakeClient:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def iter_klines(self, symbol, interval, start_ms, end_ms):
        self.calls.append((symbol, interval, start_ms, end_ms))
        yield from self.pages


def test_rest_fetcher_turns_raw_kline_rows_into_bars():
    def row(k):
        t = T0 + k * MINUTE
        return [t, "100.5", "101", "99.5", "100", "12.5", t + MINUTE - 1, "1250", 42, "5.25", "525", "0"]

    client = _FakeClient([[row(0), row(1)], [row(2)]])
    fetch = rest_fetcher("BTCUSDT", "1m", client)
    bars = fetch(T0, T0 + 2 * MINUTE)
    assert client.calls == [("BTCUSDT", "1m", T0, T0 + 2 * MINUTE)]
    assert times(bars) == [0, 1, 2]
    assert bars[0] == Bar(T0, 100.5, 101.0, 99.5, 100.0, 12.5, 5.25)


# ---------------------------------------------------------------------- pustaka websockets asli lewat 127.0.0.1
def _loopback(handler, *, process_request=None, **stream_kwargs):
    from websockets.asyncio.server import serve

    async def run():
        async with serve(handler, "127.0.0.1", 0, process_request=process_request) as server:
            port = server.sockets[0].getsockname()[1]
            paths = []

            async def connect(url):
                paths.append(url)
                return await websockets_connect(f"ws://127.0.0.1:{port}/market/ws/btcusdt@kline_1m")

            stream = KlineStream("BTCUSDT", "1m", connect=connect, fetch_bars=no_fetch, max_retries=0, **stream_kwargs)
            out = []
            try:
                async with asyncio.timeout(10):
                    async for item in stream.bars():
                        out.append(item)
            except StreamError as exc:
                return out, exc
            return out, None

    return asyncio.run(run())


def test_real_websocket_library_reads_messages_and_answers_server_ping():
    seen = {}

    async def handler(ws):
        seen["path"] = ws.request.path
        await ws.send(msg(0))
        waiter = await ws.ping()  # Binance mengirim ping; klien harus menjawab pong tanpa kode tambahan
        seen["latency"] = await asyncio.wait_for(waiter, 3)
        await ws.send(msg(1, closed=False))
        await ws.send(msg(1).encode("utf-8"))

    bars, exc = _loopback(handler)
    assert times(bars) == [0, 1]
    assert seen["path"] == "/market/ws/btcusdt@kline_1m" and seen["latency"] >= 0
    assert isinstance(exc, StreamError)  # server menutup koneksi; max_retries 0


def test_real_websocket_handshake_rejected_with_451_is_fatal():
    async def handler(ws):  # pragma: no cover - jabat tangan ditolak sebelum sampai sini
        await ws.send(msg(0))

    def reject(connection, request):
        return connection.respond(http.HTTPStatus.UNAVAILABLE_FOR_LEGAL_REASONS, "wilayah tidak dilayani\n")

    bars, exc = _loopback(handler, process_request=reject)
    assert bars == [] and isinstance(exc, StreamBlockedError) and "451" in str(exc)


def test_real_websocket_silent_server_is_detected_as_stale():
    async def handler(ws):
        await ws.send(msg(0))
        await asyncio.sleep(5)

    bars, exc = _loopback(handler, stale_seconds=0.2)
    assert times(bars) == [0]
    assert isinstance(exc, StreamError) and "tidak ada pesan" in str(exc)


def test_library_connection_is_opened_without_client_pings(monkeypatch):
    """Binance yang mengirim ping; ping dari klien dimatikan supaya koneksi tidak diputus pustaka sendiri."""
    import websockets

    seen = {}

    async def fake_connect(url, **options):
        seen["url"] = url
        seen.update(options)
        return FakeConnection([])

    monkeypatch.setattr(websockets, "connect", fake_connect)
    connection = asyncio.run(websockets_connect("ws://127.0.0.1:9/market/ws/btcusdt@kline_1m"))
    assert isinstance(connection, FakeConnection)
    assert seen["url"].endswith("/market/ws/btcusdt@kline_1m") and seen["ping_interval"] is None
    assert seen["open_timeout"] == 10 and seen["max_size"] == 2**20


# ---------------------------------------------------------------------- keterangan untuk layar
def test_connected_flag_and_last_message_time_follow_the_connection():
    seen: list[tuple[bool, float | None]] = []

    class Peek(FakeConnection):
        async def recv(self):
            seen.append((stream.connected, stream.last_message_at))
            return await super().recv()

    network = FakeNetwork([Peek([msg(0), msg(1)])])
    stream, clock = make(network)
    assert stream.connected is False and stream.last_message_at is None
    drain(stream)
    # Selama koneksi terbuka: tersambung. Waktu pesan terakhir terisi setelah pesan pertama diterima.
    assert seen[0] == (True, None) and seen[1] == (True, clock()) and seen[2] == (True, clock())
    assert stream.connected is False and stream.last_message_at == clock()
