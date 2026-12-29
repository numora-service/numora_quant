"""Pembaca stream aggTrade WebSocket Binance untuk footprint di chart live. HANYA UNTUK LAYAR.

Data dari modul ini tidak pernah dipakai untuk keputusan trading. Karena itu lubang data tidak menghentikan
apa pun: transaksi yang tidak bisa didapat dilaporkan sebagai `TradeGap` di antara transaksi, lalu stream
berjalan terus. Bandingkan dengan `stream.KlineStream` yang berhenti bila ada candle hilang.

Yang dijaga modul ini:

- Transaksi diteruskan urut id aggTrade; id yang sudah pernah diteruskan (ganda) dibuang.
- Koneksi putus disambung ulang dengan jeda 1 sampai 60 detik ditambah acak, sama dengan `KlineStream`.
- Tanpa pesan selama `stale_seconds` dianggap koneksi mati. Koneksi diputar sebelum batas 24 jam Binance.
- Setelah tersambung (ulang), transaksi yang terlewat ditambal lewat REST `GET /fapi/v1/aggTrades` dengan
  `fromId`. Bila REST gagal atau belum sampai setelah `max_backfill_pages` halaman, sisanya menjadi `TradeGap`.

Asumsi eksplisit: dokumentasi Binance TIDAK menyebut bahwa id aggTrade selalu naik tepat 1. Jadi lompatan id
di dalam satu koneksi TIDAK dianggap lubang (menganggapnya lubang bisa memicu banyak permintaan REST berbobot
20). Lubang hanya diperiksa pada transaksi pertama setelah tersambung, dan hanya REST yang memutuskan: bila
halaman pertama REST langsung dimulai dari id transaksi itu, tidak ada yang terlewat.

Sumber aturan (dicek 29 Des 2026): dokumentasi resmi Binance USD-M Futures, lihat `docs/BINANCE.md`.
"""

from __future__ import annotations

import asyncio
import json
import random
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from .._1_data_n_research.io.binance_client import BinanceRestClient
from .._1_data_n_research.io.binance_endpoints import AGG_TRADES_MAX_LIMIT, BinanceMarket
from .._1_data_n_research.io.binance_ws import AggTradeEvent, agg_trade_stream, parse_agg_trade, stream_url
from .stream import (
    BACKOFF_BASE,
    BACKOFF_MAX,
    FATAL_STATUS,
    MAX_CONNECTION_SECONDS,
    STALE_SECONDS,
    STATUS_BACKFILL,
    STATUS_CONNECTED,
    STATUS_RECONNECT,
    STATUS_ROTATE,
    Connect,
    StatusHook,
    StreamBlockedError,
    StreamError,
    _status_code,
    websockets_connect,
)

MAX_BACKFILL_PAGES = 20  # 20 halaman x 1000 aggTrade x bobot 20 = 400 dari 2400 bobot per menit


@dataclass(frozen=True)
class TradeGap:
    """Transaksi di antara dua titik tidak didapat (koneksi putus dan REST tidak bisa menambal).

    Attributes:
        after_id: Id aggTrade terakhir sebelum lubang (None bila tidak diketahui).
        before_id: Id aggTrade pertama setelah lubang.
        start_ms: Waktu transaksi terakhir sebelum lubang (milidetik epoch UTC; None bila tidak diketahui).
        end_ms: Waktu transaksi pertama setelah lubang (milidetik epoch UTC).
    """

    after_id: int | None
    before_id: int
    start_ms: int | None
    end_ms: int


FetchTrades = Callable[[int], list[AggTradeEvent]]
"""`(from_id) -> paling banyak 1000 aggTrade dengan id >= from_id, urut naik`."""


def rest_trade_fetcher(symbol: str, client: BinanceRestClient) -> FetchTrades:
    """Pengambil aggTrade lewat REST (`fromId`, 1000 per halaman) untuk menambal transaksi yang terlewat.

    Jawaban REST tidak punya waktu event (`E`), jadi `event_time` diisi waktu transaksi (`T`).
    """
    name = symbol.upper()

    def fetch(from_id: int) -> list[AggTradeEvent]:
        rows = client.agg_trades(name, from_id=from_id, limit=AGG_TRADES_MAX_LIMIT)
        out = [parse_agg_trade({**row, "e": "aggTrade", "E": row["T"], "s": name}) for row in rows]
        return sorted(out, key=lambda trade: trade.agg_trade_id)

    return fetch


class TradeStream:
    """Stream aggTrade satu simbol, urut dan tanpa ganda; lubang dilaporkan sebagai `TradeGap`.

    Args:
        symbol: Nama simbol, mis. "BTCUSDT".
        market: Nama pasar ("futures", "futures_testnet", "spot", ...).
        last_trade_id: Id aggTrade terakhir yang SUDAH dimiliki pemakai. Transaksi sesudahnya ditambal lewat
            REST saat transaksi pertama datang. Kosong = mulai dari transaksi pertama yang datang.
        connect: Pembuka koneksi `async (url) -> koneksi`. Bawaan memakai pustaka `websockets`.
        fetch_trades: Pengambil REST `(from_id) -> daftar AggTradeEvent`. Bawaan memakai `BinanceRestClient`.
            Dipanggil di thread terpisah supaya tidak menahan event loop.
        stale_seconds: Tanpa pesan selama ini (detik) = koneksi dianggap mati.
        max_connection_seconds: Umur koneksi (detik) sebelum diputar.
        max_retries: Batas gagal sambung berturut-turut sebelum menyerah. Kosong = coba terus.
        max_backfill_pages: Batas halaman REST per penambalan; sisanya dilaporkan sebagai `TradeGap`.
        on_status: Dipanggil saat tersambung, sambung ulang, menambal, atau memutar koneksi.
        now, sleep, rng: Jam (detik epoch), penunda, dan pengacak; diganti di tes.
    """

    def __init__(
        self,
        symbol: str,
        *,
        market: str | BinanceMarket = "futures",
        last_trade_id: int | None = None,
        connect: Connect | None = None,
        fetch_trades: FetchTrades | None = None,
        stale_seconds: float = STALE_SECONDS,
        max_connection_seconds: float = MAX_CONNECTION_SECONDS,
        max_retries: int | None = None,
        max_backfill_pages: int = MAX_BACKFILL_PAGES,
        on_status: StatusHook | None = None,
        now: Callable[[], float] = time.time,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        rng: Callable[[], float] = random.random,
    ) -> None:
        if stale_seconds <= 0 or max_connection_seconds <= 0:
            raise ValueError("stale_seconds dan max_connection_seconds harus lebih dari 0")
        if max_backfill_pages < 0:
            raise ValueError("max_backfill_pages tidak boleh negatif")
        self.symbol = symbol.upper()
        self.url = stream_url(market, [agg_trade_stream(symbol)])
        self.connected = False  # True selama koneksi terbuka (untuk layar)
        # True setelah transaksi pertama sebuah koneksi selesai diperiksa (dan ditambal bila perlu). Selama False,
        # transaksi lama masih bisa menyusul lewat REST, jadi pemakai belum boleh menutup menit lewat jam.
        self.settled = False
        self.last_message_at: float | None = None  # jam (detik) pesan terakhir diterima
        self.last_trade_id = last_trade_id
        self.last_trade_time: int | None = None  # waktu transaksi terakhir yang diteruskan (ms epoch UTC)
        self.stale_seconds = stale_seconds
        self.max_connection_seconds = max_connection_seconds
        self.max_retries = max_retries
        self.max_backfill_pages = max_backfill_pages
        self.reconnects = 0
        self.backfilled = 0
        self.duplicates = 0
        self.ignored_messages = 0
        self.gaps = 0
        self._connect = connect or websockets_connect
        self._fetch = fetch_trades or rest_trade_fetcher(self.symbol, BinanceRestClient(market))
        self._on_status = on_status
        self._now = now
        self._sleep = sleep
        self._rng = rng
        self._stopped = False

    def stop(self) -> None:
        """Minta stream berhenti. `events()` selesai setelah pesan berikutnya atau saat koneksi ditutup."""
        self._stopped = True

    def _emit(self, kind: str, **fields: Any) -> None:
        if self._on_status is not None:
            self._on_status(kind, fields)

    def backoff(self, attempt: int) -> float:
        """Jeda (detik) sebelum percobaan sambung ke-`attempt` (mulai 1): 1, 2, 4, ... maks 60, plus acak."""
        base = min(BACKOFF_MAX, BACKOFF_BASE * 2 ** (attempt - 1))
        return base * (1.0 + 0.25 * self._rng())

    # ------------------------------------------------------------------ pesan
    def _parse(self, raw: str | bytes) -> AggTradeEvent | None:
        """Baca satu pesan. Pesan yang bukan aggTrade untuk simbol ini diabaikan dan dihitung."""
        try:
            message = json.loads(raw)
            if not isinstance(message, dict):
                raise ValueError("bukan objek")
            event = parse_agg_trade(message)
        except (ValueError, KeyError, TypeError):
            self.ignored_messages += 1
            return None
        if event.symbol.upper() != self.symbol:
            self.ignored_messages += 1
            return None
        return event

    def _take(self, trade: AggTradeEvent) -> AggTradeEvent:
        self.last_trade_id = trade.agg_trade_id
        self.last_trade_time = trade.trade_time
        return trade

    async def _backfill(self, last: int, first: AggTradeEvent) -> list[AggTradeEvent | TradeGap]:
        """Tambal transaksi dengan id di antara `last` dan `first` lewat REST. Tidak pernah melempar exception
        kecuali pembatalan; yang tidak didapat menjadi satu `TradeGap` sebelum `first`."""
        target = first.agg_trade_id
        cursor = last + 1
        patched: list[AggTradeEvent] = []
        reached = False
        error = ""
        pages = 0
        while pages < self.max_backfill_pages:
            try:
                page = await asyncio.to_thread(self._fetch, cursor)
            except Exception as exc:  # REST gagal: dilaporkan sebagai lubang, stream jalan terus
                error = f"{type(exc).__name__}: {exc}"
                break
            pages += 1
            start = cursor
            for trade in sorted(page, key=lambda item: item.agg_trade_id):
                if trade.agg_trade_id < cursor:
                    continue
                if trade.agg_trade_id >= target:
                    reached = True
                    break
                patched.append(trade)
                cursor = trade.agg_trade_id + 1
            if reached or cursor == start:  # sampai, atau halaman kosong / tidak maju
                break
        out: list[AggTradeEvent | TradeGap] = [self._take(trade) for trade in patched]
        self.backfilled += len(patched)
        if not reached:
            gap = TradeGap(
                after_id=self.last_trade_id,
                before_id=target,
                start_ms=self.last_trade_time,
                end_ms=first.trade_time,
            )
            self.gaps += 1
            out.append(gap)
        self._emit(STATUS_BACKFILL, count=len(patched), reason="gap", complete=reached, pages=pages, error=error)
        return out

    async def _accept(self, trade: AggTradeEvent, *, first: bool) -> list[AggTradeEvent | TradeGap]:
        """Transaksi dari WebSocket: buang yang ganda; pada transaksi pertama sebuah koneksi, tambal bila perlu."""
        last = self.last_trade_id
        if last is not None and trade.agg_trade_id <= last:
            self.duplicates += 1
            return []
        out: list[AggTradeEvent | TradeGap] = []
        if first and last is not None and trade.agg_trade_id > last + 1:
            out = await self._backfill(last, trade)
        out.append(self._take(trade))
        return out

    # ------------------------------------------------------------------ putaran utama
    async def events(self) -> AsyncIterator[AggTradeEvent | TradeGap]:
        """Transaksi (dan penanda lubang) satu per satu sampai `stop()` dipanggil atau terjadi error fatal.

        Error fatal hanya `StreamBlockedError` (HTTP 403/418/451 saat jabat tangan) dan `StreamError` bila
        `max_retries` terlewati. Lubang data tidak pernah melempar exception.
        """
        failures = 0
        while not self._stopped:
            self.settled = False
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
            first = True  # transaksi pertama koneksi ini belum datang: di situ lubang diperiksa
            try:
                while not self._stopped:
                    remaining = self.max_connection_seconds - (self._now() - started)
                    if remaining <= 0:
                        reason = STATUS_ROTATE
                        self.settled = False  # sebelum menutup koneksi: penutupan bisa makan waktu
                        break
                    raw = await asyncio.wait_for(connection.recv(), timeout=min(self.stale_seconds, remaining))
                    failures = 0
                    self.last_message_at = self._now()
                    trade = self._parse(raw)
                    if trade is None:
                        continue
                    # Transaksi ganda (nomor yang sudah dimiliki) tidak membuktikan sambungan ini bersambung
                    # dengan data lama, jadi pemeriksaan lubang ditahan sampai transaksi BARU pertama datang.
                    items = await self._accept(trade, first=first)
                    if not items:
                        continue
                    first = False
                    for item in items:
                        yield item
                    self.settled = True
            except TimeoutError:
                self.settled = False
                elapsed = self._now() - started
                reason = STATUS_ROTATE if elapsed >= self.max_connection_seconds else "tidak ada pesan"
            except Exception as exc:  # koneksi putus dan sejenisnya: sambung ulang
                self.settled = False
                reason = f"koneksi bermasalah: {type(exc).__name__}: {exc}"
            finally:
                self.connected = False
                try:
                    await connection.close()
                except Exception:  # noqa: S110 - menutup koneksi yang sudah mati boleh gagal
                    pass
            # Tidak dijalankan saat tugas dibatalkan (sesi berhenti), supaya pemakai masih bisa membaca apakah
            # stream sedang utuh tepat sebelum berhenti.
            self.settled = False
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
    "MAX_BACKFILL_PAGES",
    "FetchTrades",
    "TradeGap",
    "TradeStream",
    "rest_trade_fetcher",
]
