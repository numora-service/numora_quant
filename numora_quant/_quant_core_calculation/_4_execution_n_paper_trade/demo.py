"""Sumber candle BUATAN untuk sesi demo: jalan acak berbiji tetap, dikirim seperti pesan kline WebSocket.

Kegunaan: melihat halaman Execution dan chart live bekerja tanpa tersambung ke Binance (mis. di environment
pengembangan), dan menguji jalur paper dari ujung ke ujung dengan candle yang "bergerak" di tengah menit.

Ini BUKAN data pasar. Harga dibuat pengacak, jadi hasil strategi di atasnya tidak berarti apa pun dan tidak
dicatat sebagai pengujian.

Cara kerjanya: `SyntheticFeed` punya jam sendiri (jam pasar buatan) yang berjalan `speed` kali lebih cepat dari
jam nyata. Tiap candle dasar dikirim dalam beberapa pesan: pesan antara (candle belum tutup) lalu pesan penutup.
`fetch` menjawab permintaan candle lama seperti REST, dan `connect` membuka koneksi tiruan untuk `KlineStream`.

Transaksi buatan (untuk Footprint): bila `connect_trades` dibuka, tiap pesan kline disertai beberapa pesan
`aggTrade` buatan di sepanjang jalur harga candle itu. Jumlahnya dibuat cocok dengan candle: total volume transaksi
sama dengan volume candle, dan volume beli agresifnya sama dengan `taker_buy_base`. Candle lama (pemanasan) tidak
punya transaksi, sama seperti sesi sungguhan yang footprint-nya baru ada sejak sesi dijalankan.
"""

from __future__ import annotations

import asyncio
import json
import math
import time
from collections import deque
from collections.abc import Awaitable, Callable

import numpy as np

from .._1_data_n_research.features.incremental.bar import Bar
from .._1_data_n_research.io.binance_endpoints import INTERVAL_MS
from .._1_data_n_research.io.binance_ws import AggTradeEvent
from .replay import ReplayFinished

CLOSE_MARGIN_MS = 2_000  # sama dengan batas "candle REST sudah tutup" di stream.py
TRADES_PER_UPDATE = 12  # transaksi buatan per pesan kline (separuh beli agresif, separuh jual agresif)
TRADE_TICK = 0.1  # kelipatan harga transaksi buatan
_TRADE_QUEUE_MAX = 10_000


class DemoFinished(ReplayFinished):
    """Jatah candle buatan (`max_live_bars`) sudah habis."""


class SyntheticFeed:
    """Pembuat candle buatan beserta jam, pengambil candle lama, dan koneksi tiruannya.

    Args:
        symbol: Nama simbol yang ditulis di pesan.
        interval: Interval candle dasar (mis. "1m").
        history_bars: Jumlah candle dasar lama yang tersedia untuk pemanasan.
        speed: Detik pasar buatan per detik nyata (30 = candle 1 menit tutup tiap 2 detik nyata).
        updates_per_bar: Jumlah pesan per candle; pesan terakhir adalah penutup.
        seed: Biji pengacak. Biji dan waktu mulai yang sama memberi candle yang sama.
        start_price: Harga awal.
        volatility: Simpangan baku imbal hasil log per candle dasar.
        anchor_ms: Waktu buka candle buatan pertama yang "live" (milidetik UTC). Kosong = menit sekarang.
        max_live_bars: Berhenti (memicu `DemoFinished`) setelah sekian candle live tutup. Kosong = tanpa batas.
        sleep: Penunda; diganti di tes supaya tidak menunggu.
    """

    def __init__(
        self,
        *,
        symbol: str = "BTCUSDT",
        interval: str = "1m",
        history_bars: int = 600,
        speed: float = 30.0,
        updates_per_bar: int = 4,
        seed: int = 7,
        start_price: float = 90_000.0,
        volatility: float = 0.0008,
        anchor_ms: int | None = None,
        max_live_bars: int | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if interval not in INTERVAL_MS:
            raise ValueError(f"Interval '{interval}' tidak didukung.")
        if history_bars < 1 or updates_per_bar < 1:
            raise ValueError("history_bars dan updates_per_bar minimal 1")
        if not speed > 0 or not start_price > 0 or not volatility > 0:
            raise ValueError("speed, start_price, dan volatility harus lebih dari 0")
        self.symbol = symbol.upper()
        self.interval = interval
        self.step = INTERVAL_MS[interval]
        self.speed = float(speed)
        self.updates_per_bar = int(updates_per_bar)
        self.volatility = float(volatility)
        self.max_live_bars = max_live_bars
        self.live_closed = 0  # candle live yang sudah tutup
        self._sleep = sleep
        self._rng = np.random.default_rng(seed)
        anchor = int(time.time() * 1000) if anchor_ms is None else int(anchor_ms)
        self.anchor_ms = anchor // self.step * self.step
        self._bars: list[Bar] = []
        self._ways: list[tuple[float, float, float, float]] = []
        self._price = float(start_price)
        first = self.anchor_ms - history_bars * self.step
        for index in range(history_bars):
            self._make(first + index * self.step)
        # Jam mulai tepat setelah candle lama terakhir dianggap tutup oleh pembaca REST.
        self._now_ms = float(self.anchor_ms + CLOSE_MARGIN_MS + 1)
        self._tick = 0  # pesan yang sudah dikirim untuk candle live yang sedang berjalan
        self.sent = 0
        # Transaksi buatan. Pengacaknya terpisah supaya urutan candle tidak berubah saat Footprint dinyalakan.
        self._trade_rng = np.random.default_rng(seed + 1)
        self._trades: deque[str] = deque(maxlen=_TRADE_QUEUE_MAX)
        self._trade_ready: asyncio.Event | None = None
        self._trade_listening = False
        self._trade_id = 0
        self.trades_sent = 0

    # ------------------------------------------------------------------ pembuat candle
    def _make(self, open_time: int) -> Bar:
        """Buat satu candle berikutnya (harga buka = harga tutup sebelumnya)."""
        rng = self._rng
        open_ = self._price
        close = open_ * math.exp(float(rng.normal(0.0, self.volatility)))
        spread = abs(float(rng.normal(0.0, self.volatility))) * open_
        high = max(open_, close) + spread * float(rng.uniform(0.1, 1.0))
        low = min(open_, close) - spread * float(rng.uniform(0.1, 1.0))
        volume = float(rng.uniform(5.0, 60.0))
        up_first = bool(rng.random() < 0.5)
        bar = Bar(open_time, open_, high, low, close, volume, volume * float(rng.uniform(0.3, 0.7)))
        self._bars.append(bar)
        # Jalur harga di dalam candle: buka, ujung pertama, ujung kedua, tutup.
        self._ways.append((open_, high if up_first else low, low if up_first else high, close))
        self._price = close
        return bar

    def _partial(self, index: int, tick: int) -> Bar:
        """Candle ke-`index` setelah `tick` dari `updates_per_bar` pesan (belum tutup bila tick < total)."""
        full = self._bars[index]
        total = self.updates_per_bar
        if tick >= total:
            return full
        ways = self._ways[index]
        seen = [ways[0]]
        for step in range(1, tick + 1):
            position = step / total * 3.0  # tiga ruas: buka-ujung1, ujung1-ujung2, ujung2-tutup
            ruas = min(int(position), 2)
            frac = position - ruas
            seen.append(ways[ruas] + (ways[ruas + 1] - ways[ruas]) * frac)
            for passed in range(1, ruas + 1):
                seen.append(ways[passed])
        share = tick / total
        return Bar(
            full.open_time,
            full.open,
            max(seen),
            min(seen),
            seen[tick],
            full.volume * share,
            full.taker_buy_base * share,
        )

    # ------------------------------------------------------------------ transaksi buatan
    def _price_at(self, index: int, position: float) -> float:
        """Harga di jalur candle ke-`index`; `position` 0 sampai 3 (buka, ujung pertama, ujung kedua, tutup)."""
        ways = self._ways[index]
        ruas = min(int(position), 2)
        return ways[ruas] + (ways[ruas + 1] - ways[ruas]) * (position - ruas)

    def _trade_messages(self, index: int, tick: int) -> list[str]:
        """Pesan aggTrade buatan untuk pesan kline ke-`tick` candle ke-`index`.

        Volume candle yang bertambah pada pesan ini dibagi ke `TRADES_PER_UPDATE` transaksi di sepanjang jalur
        harga yang ditempuh: bagian beli agresif ke transaksi beli, sisanya ke transaksi jual.
        """
        full = self._bars[index]
        total = self.updates_per_bar
        count = TRADES_PER_UPDATE
        buy_share = self._trade_rng.dirichlet(np.ones(count // 2)) * (full.taker_buy_base / total)
        sell_share = self._trade_rng.dirichlet(np.ones(count - count // 2)) * (
            (full.volume - full.taker_buy_base) / total
        )
        messages = []
        for number in range(count):
            part = (tick - 1 + (number + 0.5) / count) / total  # bagian candle yang sudah dilalui, 0 sampai 1
            seller = number % 2 == 1
            quantity = float(sell_share[number // 2] if seller else buy_share[number // 2])
            if quantity <= 0:
                continue
            self._trade_id += 1
            messages.append(
                json.dumps(
                    {
                        "e": "aggTrade",
                        "E": int(full.open_time + self.step * part),
                        "s": self.symbol,
                        "a": self._trade_id,
                        "p": repr(round(self._price_at(index, part * 3.0) / TRADE_TICK) * TRADE_TICK),
                        "q": repr(quantity),
                        "f": self._trade_id,
                        "l": self._trade_id,
                        "T": int(full.open_time + self.step * part),
                        "m": seller,  # pembeli maker = penjual yang agresif
                    }
                )
            )
        return messages

    def fetch_trades(self, from_id: int) -> list[AggTradeEvent]:
        """Jawaban REST tiruan untuk tambalan transaksi: selalu kosong (demo tidak pernah putus)."""
        return []

    def pending_trades(self) -> int:
        """Jumlah pesan aggTrade buatan yang sudah dibuat tetapi belum dibaca."""
        return len(self._trades)

    async def next_trade(self) -> str:
        """Pesan aggTrade buatan berikutnya; menunggu sampai pesan kline berikutnya membuatnya."""
        if self._trade_ready is None:
            self._trade_ready = asyncio.Event()
        while not self._trades:
            self._trade_ready.clear()
            await self._trade_ready.wait()
        self.trades_sent += 1
        return self._trades.popleft()

    async def connect_trades(self, url: str) -> SyntheticTradeConnection:
        """Pembuka koneksi untuk `TradeStream` (alamat diabaikan). Transaksi dibuat sejak koneksi ini dibuka."""
        self._trade_listening = True
        return SyntheticTradeConnection(self)

    # ------------------------------------------------------------------ jam, REST tiruan, koneksi tiruan
    def now(self) -> float:
        """Jam pasar buatan dalam detik sejak epoch."""
        return self._now_ms / 1000.0

    def fetch(self, start_ms: int, end_ms: int) -> list[Bar]:
        """Candle yang sudah tutup dengan waktu buka di [start_ms, end_ms], seperti jawaban REST."""
        closed_before = self._now_ms
        return [
            bar
            for bar in self._bars
            if start_ms <= bar.open_time <= end_ms and bar.open_time + self.step <= closed_before
        ]

    def message(self, bar: Bar, *, closed: bool) -> str:
        """Teks pesan kline WebSocket untuk `bar`."""
        return json.dumps(
            {
                "e": "kline",
                "E": int(self._now_ms),
                "s": self.symbol,
                "k": {
                    "t": bar.open_time,
                    "T": bar.open_time + self.step - 1,
                    "s": self.symbol,
                    "i": self.interval,
                    "o": repr(bar.open),
                    "c": repr(bar.close),
                    "h": repr(bar.high),
                    "l": repr(bar.low),
                    "v": repr(bar.volume),
                    "n": 1,
                    "x": closed,
                    "q": repr(bar.volume * bar.close),
                    "V": repr(bar.taker_buy_base),
                    "Q": repr(bar.taker_buy_base * bar.close),
                },
            }
        )

    async def next_message(self) -> str:
        """Tunggu sebentar (jam nyata), majukan jam buatan, lalu kembalikan pesan berikutnya."""
        total = self.updates_per_bar
        if self.max_live_bars is not None and self.live_closed >= self.max_live_bars:
            raise DemoFinished("Candle demo sudah habis.")
        await self._sleep(self.step / 1000.0 / self.speed / total)
        last = self._bars[-1]
        if last.open_time < self.anchor_ms or self._tick >= total:
            self._make(last.open_time + self.step)  # candle live baru
            self._tick = 0
        index = len(self._bars) - 1
        self._tick += 1
        bar = self._partial(index, self._tick)
        closed = self._tick >= total
        self.live_closed += int(closed)
        self._now_ms = float(bar.open_time + self.step * self._tick / total + (CLOSE_MARGIN_MS + 1 if closed else 0))
        self.sent += 1
        if self._trade_listening:
            self._trades.extend(self._trade_messages(index, self._tick))
            if self._trade_ready is not None:
                self._trade_ready.set()
        return self.message(bar, closed=closed)

    async def connect(self, url: str) -> SyntheticConnection:
        """Pembuka koneksi untuk `KlineStream` (alamat diabaikan)."""
        return SyntheticConnection(self)


class SyntheticConnection:
    """Koneksi tiruan: setiap `recv` mengembalikan pesan kline buatan berikutnya."""

    def __init__(self, feed: SyntheticFeed) -> None:
        self._feed = feed
        self.closed = False

    async def recv(self) -> str | bytes:
        return await self._feed.next_message()

    async def close(self) -> None:
        self.closed = True


class SyntheticTradeConnection:
    """Koneksi tiruan: setiap `recv` mengembalikan pesan aggTrade buatan berikutnya."""

    def __init__(self, feed: SyntheticFeed) -> None:
        self._feed = feed
        self.closed = False

    async def recv(self) -> str | bytes:
        return await self._feed.next_trade()

    async def close(self) -> None:
        self.closed = True


__all__ = ["DemoFinished", "SyntheticConnection", "SyntheticFeed", "SyntheticTradeConnection"]
