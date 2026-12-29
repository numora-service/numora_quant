"""Pembantu tes live engine: strategi berskenario, candle berlubang harga, dan koneksi WebSocket tiruan."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import numpy as np
import pandas as pd

from numora_quant._quant_core_calculation._1_data_n_research.features.incremental.bar import Bar
from numora_quant._quant_core_calculation._2_strategy.strategies.base import (
    SIGNAL_COLUMNS,
    StrategySpec,
    empty_signals,
)

T0 = 1_704_067_200_000  # 2024-01-01 00:00 UTC
MINUTE = 60_000
HOUR = 3_600_000


def scripted_spec(table: pd.DataFrame, name: str = "scripted") -> StrategySpec:
    """Strategi yang sinyalnya dibaca dari `table` (indeks = waktu buka candle). Tidak melihat masa depan:
    sinyal sebuah candle hanya bergantung pada waktu buka candle itu sendiri."""

    def function(bars: pd.DataFrame, params: Any) -> pd.DataFrame:
        out = empty_signals(bars.index)
        rows = table.reindex(bars["open_time"].to_numpy())
        known = rows["side"].notna().to_numpy()
        for column in SIGNAL_COLUMNS:
            values = rows[column].to_numpy()
            if column in ("exit_long", "exit_short"):
                out[column] = np.where(known, values, False).astype(bool)
            elif column == "side":
                out[column] = np.where(known, values, 0).astype("int8")
            else:
                out[column] = values.astype(float)
        return out

    return StrategySpec(name, function, {})


def gappy_bars(n: int, *, seed: int, step: int = HOUR, start: int = T0, vol: float = 0.01) -> pd.DataFrame:
    """Jalan acak dengan harga buka yang melompat dari tutup sebelumnya, supaya stop bisa terlewati di buka."""
    rng = np.random.default_rng(seed)
    close = 30_000.0 * np.exp(np.cumsum(rng.normal(0.0, vol, n)))
    open_ = np.r_[close[0], close[:-1]] * (1 + rng.normal(0.0, vol / 2, n))
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0.0, vol / 3, n)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0.0, vol / 3, n)))
    return pd.DataFrame(
        {
            "open_time": start + np.arange(n, dtype="int64") * step,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": rng.uniform(1.0, 5.0, n),
        }
    )


def random_signal_table(bars: pd.DataFrame, *, seed: int, entry_prob: float = 0.2) -> pd.DataFrame:
    """Sinyal acak dengan stop dekat, take profit kadang ada, dan sinyal keluar kadang muncul."""
    rng = np.random.default_rng(seed + 1000)
    n = len(bars)
    close = bars["close"].to_numpy()
    side = rng.choice([-1, 0, 1], size=n, p=[entry_prob / 2, 1 - entry_prob, entry_prob / 2])
    distance = rng.uniform(0.003, 0.03, n)
    stop = np.where(side == 0, np.nan, close * (1 - side * distance))
    target = np.where((side != 0) & (rng.random(n) < 0.6), close * (1 + side * rng.uniform(0.003, 0.03, n)), np.nan)
    return pd.DataFrame(
        {
            "side": side.astype("int8"),
            "stop": stop,
            "take_profit": target,
            "exit_long": rng.random(n) < 0.05,
            "exit_short": rng.random(n) < 0.05,
        },
        index=pd.Index(bars["open_time"].to_numpy(), name="open_time"),
    )


def to_bars(frame: pd.DataFrame) -> list[Bar]:
    """Tabel candle menjadi daftar `Bar`."""
    return [
        Bar(int(r.open_time), float(r.open), float(r.high), float(r.low), float(r.close), float(r.volume))
        for r in frame.itertuples(index=False)
    ]


def flat_bar(open_time: int, price: float = 100.0, *, high: float | None = None, low: float | None = None) -> Bar:
    """Candle datar di `price`, dengan high dan low opsional."""
    return Bar(open_time, price, price if high is None else high, price if low is None else low, price, 1.0)


def kline_message(bar: Bar, *, closed: bool = True, symbol: str = "BTCUSDT", interval: str = "1m") -> str:
    """Pesan kline WebSocket mentah (teks JSON) untuk satu candle."""
    step = {"1m": MINUTE, "5m": 5 * MINUTE, "1h": HOUR}[interval]
    return json.dumps(
        {
            "e": "kline",
            "E": bar.open_time + step,
            "s": symbol,
            "k": {
                "t": bar.open_time,
                "T": bar.open_time + step - 1,
                "s": symbol,
                "i": interval,
                "o": str(bar.open),
                "c": str(bar.close),
                "h": str(bar.high),
                "l": str(bar.low),
                "v": str(bar.volume),
                "n": 10,
                "x": closed,
                "q": "100.0",
                "V": "0.5",
                "Q": "50.0",
            },
        }
    )


class Hang:
    """Penanda di skrip koneksi: `recv` menunggu tanpa akhir (koneksi hidup tapi diam)."""


class FakeConnection:
    """Koneksi tiruan. `script` berisi pesan (teks), `Hang`, atau exception yang dilempar saat gilirannya."""

    def __init__(self, script: list[Any]) -> None:
        self.script = list(script)
        self.closed = False

    async def recv(self) -> str | bytes:
        if not self.script:
            raise ConnectionError("koneksi tiruan ditutup server")
        item = self.script.pop(0)
        if isinstance(item, Hang) or item is Hang:
            await asyncio.Event().wait()
        if isinstance(item, BaseException):
            raise item
        return item

    async def close(self) -> None:
        self.closed = True


class FakeNetwork:
    """Urutan percobaan sambung: tiap elemen adalah `FakeConnection` atau exception (gagal tersambung)."""

    def __init__(self, attempts: list[Any]) -> None:
        self.attempts = list(attempts)
        self.urls: list[str] = []
        self.connections: list[FakeConnection] = []

    async def connect(self, url: str) -> FakeConnection:
        self.urls.append(url)
        if not self.attempts:
            raise AssertionError("tes kehabisan skrip koneksi")
        item = self.attempts.pop(0)
        if isinstance(item, BaseException):
            raise item
        self.connections.append(item)
        return item


class FakeClock:
    """Jam yang hanya maju bila `sleep` dipanggil atau `advance` dipanggil."""

    def __init__(self, start_ms: int) -> None:
        self.t = start_ms / 1000.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.t += seconds
