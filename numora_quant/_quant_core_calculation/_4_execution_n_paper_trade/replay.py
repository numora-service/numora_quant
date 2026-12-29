"""Replay: memutar ulang data yang sudah terekam lewat kode yang sama dengan yang nanti dipakai live.

Dua tingkat:

- `replay_bars`: candle tersimpan (parquet store) dimasukkan ke `LiveEngine` satu per satu. Ini menguji logika
  strategi dan order tanpa jaringan.
- `RecordingConnection` dan `ReplayConnection`: pesan WebSocket mentah direkam ke file JSON Lines lalu bisa
  diputar ulang lewat `KlineStream`. Ini menguji pembacaan pesan, sambung ulang, dan penambalan lubang.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

import pandas as pd

from .._1_data_n_research.features.incremental.bar import Bar
from .._3_backtest_n_optimizing.engine import BacktestResult
from .._3_backtest_n_optimizing.holdout import PROJECT_HOLDOUT, HoldoutPolicy, check_range
from .engine import LiveEngine
from .stream import Connection, StreamError

EventHook = Callable[[list[dict[str, Any]]], None]


class ReplayFinished(StreamError):
    """Rekaman pesan sudah habis diputar."""


def frame_bars(bars: pd.DataFrame) -> Iterable[Bar]:
    """Jalan baris demi baris di tabel candle backtest (kolom `open_time`, OHLC, `volume`)."""
    times = bars["open_time"].to_numpy(dtype="int64")
    columns = [bars[name].to_numpy(dtype=float) for name in ("open", "high", "low", "close", "volume")]
    taker = bars["taker_buy_base"].to_numpy(dtype=float) if "taker_buy_base" in bars.columns else None
    for i in range(len(bars)):
        yield Bar(
            int(times[i]),
            float(columns[0][i]),
            float(columns[1][i]),
            float(columns[2][i]),
            float(columns[3][i]),
            float(columns[4][i]),
            float("nan") if taker is None else float(taker[i]),
        )


def replay_bars(
    engine: LiveEngine,
    bars: pd.DataFrame,
    *,
    final: bool = True,
    on_events: EventHook | None = None,
    holdout: HoldoutPolicy | None = PROJECT_HOLDOUT,
) -> BacktestResult:
    """Masukkan candle dasar `bars` ke `engine` satu per satu, lalu kembalikan hasilnya.

    Args:
        final: True = candle terakhir menutup posisi yang masih terbuka (seperti akhir backtest).
        on_events: Dipanggil dengan daftar kejadian tiap candle yang menghasilkan kejadian.
        holdout: Rentang holdout yang dijaga. Replay tidak punya jalur izin: candle yang menyentuh holdout
            ditolak dengan `HoldoutError` sebelum satu candle pun diproses. Evaluasi final di holdout dilakukan
            lewat backtest (`TestTracker.open_holdout`), bukan lewat replay.
    """
    if len(bars):
        times = bars["open_time"].to_numpy(dtype="int64")
        check_range(int(times.min()), int(times.max()) + engine.config.base_ms, holdout, None)
    last = len(bars) - 1
    for index, bar in enumerate(frame_bars(bars)):
        events = engine.on_bar(bar, final=final and index == last)
        if events and on_events is not None:
            on_events(events)
    return engine.result()


class RecordingConnection:
    """Pembungkus koneksi yang menyalin setiap pesan mentah ke file JSON Lines (satu pesan per baris)."""

    def __init__(self, inner: Connection, path: str | Path) -> None:
        self._inner = inner
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    async def recv(self) -> str | bytes:
        raw = await self._inner.recv()
        text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"raw": text}, ensure_ascii=False) + "\n")
        return raw

    async def close(self) -> None:
        await self._inner.close()


class ReplayConnection:
    """Koneksi tiruan yang memutar ulang pesan dari daftar atau dari file hasil `RecordingConnection`.

    Setelah pesan habis, `recv` memicu `ReplayFinished` sehingga `KlineStream.bars()` berhenti.
    """

    def __init__(self, messages: Iterable[str | Mapping[str, Any]]) -> None:
        self._messages = [m if isinstance(m, str) else json.dumps(m) for m in messages]
        self._index = 0
        self.closed = False

    @classmethod
    def from_file(cls, path: str | Path) -> ReplayConnection:
        """Baca rekaman JSON Lines."""
        lines = Path(path).read_text(encoding="utf-8").splitlines()
        return cls([json.loads(line)["raw"] for line in lines if line.strip()])

    async def recv(self) -> str | bytes:
        if self._index >= len(self._messages):
            raise ReplayFinished("Rekaman pesan sudah habis.")
        message = self._messages[self._index]
        self._index += 1
        return message

    async def close(self) -> None:
        self.closed = True


__all__ = ["RecordingConnection", "ReplayConnection", "ReplayFinished", "frame_bars", "replay_bars"]
