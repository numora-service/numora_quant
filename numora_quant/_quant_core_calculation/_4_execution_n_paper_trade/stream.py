"""Pembaca stream kline WebSocket Binance: menghasilkan candle yang sudah tutup, urut, dan tanpa lubang.

Yang dijaga modul ini:

- Hanya candle yang sudah tutup (`k.x` bernilai true) yang diteruskan sebagai candle. Candle yang masih berjalan
  disimpan di `forming` untuk chart, tidak pernah dipakai untuk menghitung sinyal.
- `updates()` juga mengabarkan saat candle BARU mulai (`UPDATE_OPENED`), sekali per candle, begitu pesan
  pertamanya datang. Dari candle itu hanya harga BUKA yang boleh dipakai: harga buka sudah pasti saat itu,
  sedangkan high, low, dan close masih berubah.
- Koneksi putus disambung ulang dengan jeda yang makin panjang (1 detik sampai 60 detik, ditambah acak).
- Setiap tersambung, candle yang terlewat ditambal lewat REST. Candle ganda dibuang.
- Lubang yang tidak bisa ditambal menghentikan stream dengan `StreamGapError` (lebih baik berhenti daripada
  trading dengan data bolong).
- Tanpa pesan selama `stale_seconds` dianggap koneksi mati dan disambung ulang.
- Koneksi diputar sebelum batas 24 jam dari Binance.

Koneksi dan pengambil REST bisa diganti lewat argumen, jadi semua logika di sini diuji tanpa jaringan.
Sumber aturan (dicek 29 Des 2026): dokumentasi resmi Binance USD-M Futures, bagian WebSocket Market Streams.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import random
import time
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from typing import Any, Protocol

from .._1_data_n_research.features.incremental.bar import Bar
from .._1_data_n_research.io.binance_client import BinanceRestClient
from .._1_data_n_research.io.binance_endpoints import INTERVAL_MS, BinanceMarket
from .._1_data_n_research.io.binance_ws import KlineEvent, kline_stream, parse_kline, stream_url

FATAL_STATUS = (403, 418, 451)  # ditolak, IP diblokir, atau wilayah tidak dilayani: jangan dicoba terus
MAX_CONNECTION_SECONDS = 23 * 3600.0  # Binance memutus koneksi pada 24 jam; diputar lebih awal
STALE_SECONDS = 60.0
BACKOFF_BASE = 1.0
BACKOFF_MAX = 60.0
CLOSE_MARGIN_MS = 2_000  # candle REST baru dianggap tutup 2 detik setelah waktunya (jam lokal bisa meleset)

STATUS_CONNECTED = "connected"
STATUS_RECONNECT = "reconnect"
STATUS_BACKFILL = "backfill"
STATUS_ROTATE = "rotate"

UPDATE_CLOSED = "closed"  # candle sudah tutup: semua angkanya final
UPDATE_OPENED = "opened"  # candle baru mulai: hanya harga bukanya yang pasti


class StreamError(RuntimeError):
    """Stream tidak bisa dilanjutkan."""


class StreamGapError(StreamError):
    """Ada candle yang hilang dan tidak bisa ditambal lewat REST."""


class StreamBlockedError(StreamError):
    """Server menolak koneksi secara permanen (HTTP 403, 418, atau 451)."""


class Connection(Protocol):
    """Bentuk minimal koneksi WebSocket yang dibutuhkan stream."""

    async def recv(self) -> str | bytes: ...

    async def close(self) -> None: ...


Connect = Callable[[str], Awaitable[Connection]]
FetchBars = Callable[[int, int], list[Bar]]
StatusHook = Callable[[str, dict[str, Any]], None]


async def websockets_connect(url: str) -> Connection:
    """Buka koneksi dengan pustaka `websockets`.

    Ping dari sisi klien dimatikan (`ping_interval=None`): Binance yang mengirim ping tiap 3 menit dan pustaka
    ini menjawab pong secara otomatis. Koneksi yang mati dideteksi lewat `stale_seconds`, bukan lewat ping.
    """
    import websockets

    connection: Connection = await websockets.connect(
        url, ping_interval=None, open_timeout=10, close_timeout=5, max_size=2**20
    )
    return connection


def rest_fetcher(symbol: str, interval: str, client: BinanceRestClient) -> FetchBars:
    """Pengambil candle lewat REST untuk menambal lubang: `(start_ms, end_ms) -> daftar Bar` (waktu buka)."""

    def fetch(start_ms: int, end_ms: int) -> list[Bar]:
        out: list[Bar] = []
        for page in client.iter_klines(symbol, interval, start_ms, end_ms):
            for row in page:
                out.append(
                    Bar(
                        int(row[0]),
                        float(row[1]),
                        float(row[2]),
                        float(row[3]),
                        float(row[4]),
                        float(row[5]),
                        float(row[9]),
                    )
                )
        return out

    return fetch


def _status_code(exc: BaseException) -> int | None:
    """Kode status HTTP dari kegagalan jabat tangan WebSocket, bila ada."""
    for holder in (exc, getattr(exc, "response", None)):
        code = getattr(holder, "status_code", None)
        if isinstance(code, int):
            return code
    return None


class KlineStream:
    """Stream candle tutup untuk satu simbol dan satu interval.

    Args:
        symbol: Nama simbol, mis. "BTCUSDT".
        interval: Interval Binance, mis. "1m".
        market: Nama pasar ("futures", "futures_testnet", "spot", ...).
        last_open_time: Waktu buka candle terakhir yang SUDAH dimiliki pemakai. Candle sesudahnya ditambal
            lewat REST saat tersambung. Kosong = mulai dari candle tutup pertama yang datang.
        connect: Pembuka koneksi `async (url) -> koneksi`. Bawaan memakai pustaka `websockets`.
        fetch_bars: Pengambil candle REST `(start_ms, end_ms) -> daftar Bar`. Bawaan memakai
            `BinanceRestClient`. Dipanggil di thread terpisah supaya tidak menahan event loop.
        stale_seconds: Tanpa pesan selama ini = koneksi dianggap mati.
        max_connection_seconds: Umur koneksi sebelum diputar.
        max_retries: Batas gagal sambung berturut-turut sebelum menyerah. Kosong = coba terus.
        on_status: Dipanggil saat tersambung, sambung ulang, menambal, atau memutar koneksi (untuk jurnal).
        now, sleep, rng: Jam, penunda, dan pengacak; diganti di tes.
    """

    def __init__(
        self,
        symbol: str,
        interval: str,
        *,
        market: str | BinanceMarket = "futures",
        last_open_time: int | None = None,
        connect: Connect | None = None,
        fetch_bars: FetchBars | None = None,
        stale_seconds: float = STALE_SECONDS,
        max_connection_seconds: float = MAX_CONNECTION_SECONDS,
        max_retries: int | None = None,
        on_status: StatusHook | None = None,
        now: Callable[[], float] = time.time,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        rng: Callable[[], float] = random.random,
    ) -> None:
        if interval not in INTERVAL_MS:
            raise ValueError(f"Interval '{interval}' tidak didukung. Pilihan: {sorted(INTERVAL_MS)}")
        if stale_seconds <= 0 or max_connection_seconds <= 0:
            raise ValueError("stale_seconds dan max_connection_seconds harus lebih dari 0")
        self.symbol = symbol.upper()
        self.interval = interval
        self.step = INTERVAL_MS[interval]
        self.url = stream_url(market, [kline_stream(symbol, interval)])
        self.last_open_time = last_open_time
        self.forming: Bar | None = None
        self._opened: int | None = None  # waktu buka candle yang awalnya sudah dikabarkan lewat `updates()`
        self.connected = False  # True selama koneksi terbuka (untuk layar; bukan untuk keputusan)
        self.last_message_at: float | None = None  # jam (detik) pesan terakhir diterima
        self.stale_seconds = stale_seconds
        self.max_connection_seconds = max_connection_seconds
        self.max_retries = max_retries
        self.reconnects = 0
        self.backfilled = 0
        self.duplicates = 0
        self.ignored_messages = 0
        self._connect = connect or websockets_connect
        self._fetch = fetch_bars or rest_fetcher(self.symbol, interval, BinanceRestClient(market))
        self._on_status = on_status
        self._now = now
        self._sleep = sleep
        self._rng = rng
        self._stopped = False

    def stop(self) -> None:
        """Minta stream berhenti. `bars()` selesai setelah pesan berikutnya atau saat koneksi ditutup."""
        self._stopped = True

    def _emit(self, kind: str, **fields: Any) -> None:
        if self._on_status is not None:
            self._on_status(kind, fields)

    def backoff(self, attempt: int) -> float:
        """Jeda sebelum percobaan sambung ke-`attempt` (mulai 1): 1, 2, 4, ... maksimal 60 detik, plus acak."""
        base = min(BACKOFF_MAX, BACKOFF_BASE * 2 ** (attempt - 1))
        return base * (1.0 + 0.25 * self._rng())

    # ------------------------------------------------------------------ pesan
    def _parse(self, raw: str | bytes) -> KlineEvent | None:
        """Baca satu pesan. Pesan yang bukan kline untuk simbol dan interval ini diabaikan."""
        try:
            message = json.loads(raw)
            if not isinstance(message, dict):
                raise ValueError("bukan objek")
            event = parse_kline(message)
        except (ValueError, KeyError, TypeError):
            self.ignored_messages += 1
            return None
        if event.symbol.upper() != self.symbol or event.interval != self.interval:
            self.ignored_messages += 1
            return None
        return event

    async def _fill(self, start_ms: int, end_ms: int, *, must_reach_end: bool) -> list[Bar]:
        """Ambil candle tutup dengan waktu buka di [start_ms, end_ms] lewat REST, urut dan bersambung.

        `must_reach_end` True (menambal lubang di tengah): semua candle sampai `end_ms` wajib ada.
        False (mengejar ketinggalan saat tersambung): candle yang belum tutup di ujung boleh belum ada.
        """
        if end_ms < start_ms:
            return []
        fetched = await asyncio.to_thread(self._fetch, start_ms, end_ms)
        cutoff = int(self._now() * 1000) - CLOSE_MARGIN_MS
        out: list[Bar] = []
        expected = start_ms
        for bar in sorted(fetched, key=lambda item: item.open_time):
            if bar.open_time < expected:
                continue
            if bar.open_time > end_ms or bar.open_time + self.step > cutoff:
                break
            if bar.open_time != expected:
                raise StreamGapError(
                    f"REST tidak mengembalikan candle {self.symbol} {self.interval} dengan waktu buka {expected}."
                )
            out.append(bar)
            expected += self.step
        if must_reach_end and expected <= end_ms:
            raise StreamGapError(
                f"Lubang candle {self.symbol} {self.interval} mulai waktu buka {expected} tidak bisa ditambal."
            )
        return out

    async def _accept(self, bar: Bar) -> list[Bar]:
        """Candle tutup dari WebSocket: buang yang ganda, tambal bila ada yang terlewat."""
        last = self.last_open_time
        if last is not None and bar.open_time <= last:
            self.duplicates += 1
            return []
        out: list[Bar] = []
        if last is not None and bar.open_time != last + self.step:
            out = await self._fill(last + self.step, bar.open_time - self.step, must_reach_end=True)
            self.backfilled += len(out)
            self._emit(STATUS_BACKFILL, count=len(out), reason="gap")
        out.append(bar)
        self.last_open_time = bar.open_time
        return out

    def _fresh_open(self, bar: Bar) -> bool:
        """True sekali saja per candle: pesan pertama dari candle yang tepat sesudah candle tutup terakhir.

        Candle yang melompat (candle tutup sebelumnya belum datang) tidak dikabarkan; ia dikabarkan nanti, saat
        candle tutup itu sudah diterima dan pesan berikutnya dari candle yang sama datang.
        """
        last = self.last_open_time
        if last is None or bar.open_time != last + self.step or bar.open_time == self._opened:
            return False
        self._opened = bar.open_time
        return True

    # ------------------------------------------------------------------ putaran utama
    async def bars(self) -> AsyncIterator[Bar]:
        """Candle tutup satu per satu, terus-menerus sampai `stop()` dipanggil atau terjadi error fatal."""
        async with contextlib.aclosing(self.updates()) as feed:
            async for kind, bar in feed:
                if kind == UPDATE_CLOSED:
                    yield bar

    async def updates(self) -> AsyncGenerator[tuple[str, Bar], None]:
        """Kabar dari stream, terus-menerus sampai `stop()` dipanggil atau terjadi error fatal.

        Tiap kabar adalah pasangan `(jenis, candle)`:

        - `UPDATE_CLOSED`: candle yang sudah tutup, urut dan tanpa lubang (sama dengan isi `bars()`).
        - `UPDATE_OPENED`: candle baru saja mulai. Hanya `open_time` dan `open` yang boleh dipakai.
        """
        failures = 0
        while not self._stopped:
            try:
                connection = await self._connect(self.url)
            except Exception as exc:
                code = _status_code(exc)
                if code in FATAL_STATUS:
                    raise StreamBlockedError(
                        f"Server menolak koneksi WebSocket (HTTP {code}). Tidak dicoba lagi: {self.url}"
                    ) from exc
                failures += 1
                if self.max_retries is not None and failures > self.max_retries:
                    raise StreamError(f"Gagal tersambung {failures} kali berturut-turut: {exc}") from exc
                delay = self.backoff(failures)
                self.reconnects += 1
                self._emit(STATUS_RECONNECT, reason=f"gagal tersambung: {exc}", delay=delay)
                await self._sleep(delay)
                continue
            started = self._now()
            self.connected = True
            self._emit(STATUS_CONNECTED, url=self.url)
            reason = ""
            try:
                if self.last_open_time is not None:
                    first = self.last_open_time + self.step
                    caught = await self._fill(first, int(self._now() * 1000), must_reach_end=False)
                    if caught:
                        self.backfilled += len(caught)
                        self._emit(STATUS_BACKFILL, count=len(caught), reason="catch_up")
                    for bar in caught:
                        self.last_open_time = bar.open_time
                        yield UPDATE_CLOSED, bar
                while not self._stopped:
                    remaining = self.max_connection_seconds - (self._now() - started)
                    if remaining <= 0:
                        reason = STATUS_ROTATE
                        break
                    raw = await asyncio.wait_for(connection.recv(), timeout=min(self.stale_seconds, remaining))
                    failures = 0
                    self.last_message_at = self._now()
                    event = self._parse(raw)
                    if event is None:
                        continue
                    bar = Bar.from_kline_event(event)
                    if not event.is_closed:
                        self.forming = bar
                        if self._fresh_open(bar):
                            yield UPDATE_OPENED, bar
                        continue
                    self.forming = None
                    for item in await self._accept(bar):
                        yield UPDATE_CLOSED, item
            except StreamError:
                raise
            except TimeoutError:
                elapsed = self._now() - started
                reason = STATUS_ROTATE if elapsed >= self.max_connection_seconds else "tidak ada pesan"
            except Exception as exc:  # koneksi putus, REST gagal, dan sejenisnya: sambung ulang
                reason = f"koneksi bermasalah: {type(exc).__name__}: {exc}"
            finally:
                self.connected = False
                try:
                    await connection.close()
                except Exception:  # noqa: S110 - menutup koneksi yang sudah mati boleh gagal
                    pass
            if self._stopped:
                return
            if reason == STATUS_ROTATE:
                self._emit(STATUS_ROTATE, age_seconds=self._now() - started)
                continue
            failures += 1
            if self.max_retries is not None and failures > self.max_retries:
                raise StreamError(f"Koneksi gagal {failures} kali berturut-turut: {reason}")
            delay = self.backoff(failures)
            self.reconnects += 1
            self._emit(STATUS_RECONNECT, reason=reason, delay=delay)
            await self._sleep(delay)


__all__ = [
    "FATAL_STATUS",
    "STATUS_BACKFILL",
    "STATUS_CONNECTED",
    "STATUS_RECONNECT",
    "STATUS_ROTATE",
    "UPDATE_CLOSED",
    "UPDATE_OPENED",
    "Connection",
    "KlineStream",
    "StreamBlockedError",
    "StreamError",
    "StreamGapError",
    "rest_fetcher",
    "websockets_connect",
]
