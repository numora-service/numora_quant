"""Rangkaian indikator inkremental untuk satu deret candle (satu simbol, satu timeframe).

Dipakai live engine (M6): setiap candle tutup masuk lewat `update`, lalu strategi membaca nilainya.
Rangkaian menolak candle yang datang mundur atau dobel, dan berhenti bila ada candle yang terlewat, karena
indikator berjendela mengandaikan candle berurutan tanpa lubang.
"""

from __future__ import annotations

import copy
from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd

from ...io.binance_endpoints import INTERVAL_MS
from .bar import Bar, bars_from_frame
from .base import IncrementalIndicator, Value, make_indicator

STATE_VERSION = 1
GAP_MODES = ("raise", "allow")


class BarOrderError(ValueError):
    """Candle datang dengan waktu buka yang sama atau lebih awal dari candle terakhir."""


class BarGapError(ValueError):
    """Ada candle yang terlewat di antara candle terakhir dan candle ini."""

    def __init__(self, last_open_time: int, open_time: int, interval_ms: int) -> None:
        self.last_open_time = last_open_time
        self.open_time = open_time
        self.missing = (open_time - last_open_time) // interval_ms - 1
        super().__init__(
            f"{self.missing} candle terlewat antara {_utc(last_open_time)} dan {_utc(open_time)}. "
            "Isi dulu candle yang hilang (mis. lewat REST), lalu lanjutkan."
        )


def _utc(open_time: int) -> str:
    return f"{pd.Timestamp(open_time, unit='ms', tz='UTC'):%Y-%m-%d %H:%M} UTC"


class FeaturePipeline:
    """Beberapa indikator inkremental yang diperbarui bersama per candle tutup.

    Args:
        indicators: Indikator yang dipakai. Nama kolom tidak boleh bertabrakan.
        timeframe: Timeframe Binance (mis. "1m"). Bila diisi, jarak antar candle diperiksa.
        on_gap: "raise" (bawaan) berhenti dengan `BarGapError` tanpa mengubah keadaan; "allow" mencatat
            lubangnya di `gaps` lalu lanjut (untuk data historis yang memang berlubang).
    """

    def __init__(
        self,
        indicators: Sequence[IncrementalIndicator],
        *,
        timeframe: str | None = None,
        on_gap: str = "raise",
    ) -> None:
        if on_gap not in GAP_MODES:
            raise ValueError(f"on_gap harus salah satu dari {GAP_MODES}.")
        if timeframe is not None and timeframe not in INTERVAL_MS:
            raise ValueError(f"Timeframe '{timeframe}' tidak dikenal.")
        seen: dict[str, str] = {}
        for indicator in indicators:
            for column in indicator.columns:
                if column in seen:
                    raise ValueError(f"Kolom '{column}' ditulis oleh '{seen[column]}' dan '{indicator.name}'.")
                seen[column] = indicator.name
        self.indicators = list(indicators)
        self.timeframe = timeframe
        self.interval_ms = INTERVAL_MS[timeframe] if timeframe is not None else None
        self.on_gap = on_gap
        self.last_open_time: int | None = None
        self.bars_seen = 0
        self.gaps = 0
        self.missing_bars = 0

    @classmethod
    def from_names(
        cls, names: Sequence[str], params: dict[str, dict[str, Any]] | None = None, **kwargs: Any
    ) -> FeaturePipeline:
        """Buat dari nama indikator, mis. `from_names(["ema", "atr"], {"atr": {"period": 20}}, timeframe="1m")`."""
        params = params or {}
        return cls([make_indicator(name, **params.get(name, {})) for name in names], **kwargs)

    @property
    def columns(self) -> tuple[str, ...]:
        return tuple(column for indicator in self.indicators for column in indicator.columns)

    @property
    def warmup(self) -> int:
        """Jumlah candle pemanasan terbesar di antara indikatornya."""
        return max((indicator.warmup for indicator in self.indicators), default=0)

    @property
    def is_warm(self) -> bool:
        """True bila candle yang sudah masuk mencapai `warmup`."""
        return self.bars_seen >= self.warmup

    def _check(self, bar: Bar) -> int:
        """Periksa urutan dan jarak candle. Mengembalikan jumlah candle yang terlewat."""
        if self.last_open_time is None:
            return 0
        if bar.open_time <= self.last_open_time:
            raise BarOrderError(
                f"Candle {_utc(bar.open_time)} tidak lebih baru dari candle terakhir {_utc(self.last_open_time)}."
            )
        if self.interval_ms is None:
            return 0
        step = bar.open_time - self.last_open_time
        if step == self.interval_ms:
            return 0
        if self.on_gap == "raise":
            raise BarGapError(self.last_open_time, bar.open_time, self.interval_ms)
        return max(step // self.interval_ms - 1, 1)

    def update(self, bar: Bar) -> dict[str, Value]:
        """Masukkan satu candle tutup dan kembalikan nilai semua kolom untuk candle itu.

        Raises:
            BarOrderError, BarGapError: keadaan tidak berubah bila salah satunya terjadi.
        """
        missing = self._check(bar)
        out: dict[str, Value] = {}
        for indicator in self.indicators:
            out.update(indicator.update(bar))
        if missing:
            self.gaps += 1
            self.missing_bars += missing
        self.last_open_time = bar.open_time
        self.bars_seen += 1
        return out

    def update_from_kline(self, event: Any) -> dict[str, Value] | None:
        """Masukkan pesan kline WebSocket. Candle yang belum tutup diabaikan (mengembalikan None)."""
        if not event.is_closed:
            return None
        return self.update(Bar.from_kline_event(event))

    def peek(self, bar: Bar) -> dict[str, Value]:
        """Nilai kolom seandainya `bar` adalah candle berikutnya, tanpa mengubah keadaan.

        Untuk menampilkan candle yang masih berjalan. Jangan dipakai sebagai sinyal: nilainya masih bisa berubah
        sampai candle tutup.
        """
        self._check(bar)
        out: dict[str, Value] = {}
        for indicator in self.indicators:
            out.update(copy.deepcopy(indicator).update(bar))
        return out

    def run(self, df: pd.DataFrame) -> pd.DataFrame:
        """Putar ulang DataFrame candle lewat rangkaian ini. Mengembalikan kolom indikator, indeks sama dengan `df`.

        Kolom tanda (True/False) dikembalikan bertipe bool, kolom lain float64.
        """
        columns = self.columns
        values = np.full((len(df), len(columns)), np.nan)
        flags: set[str] = set()
        for position, bar in enumerate(bars_from_frame(df)):
            row = self.update(bar)
            if position == 0:
                flags = {column for column in columns if isinstance(row[column], bool)}
            values[position] = [row[column] for column in columns]
        out = pd.DataFrame(values, index=df.index, columns=list(columns))
        return out.astype(dict.fromkeys(flags, bool)) if flags else out

    def state_dict(self) -> dict[str, Any]:
        """Keadaan seluruh rangkaian, bisa disimpan sebagai JSON lalu dipulihkan setelah proses dinyalakan ulang."""
        return {
            "version": STATE_VERSION,
            "timeframe": self.timeframe,
            "last_open_time": self.last_open_time,
            "bars_seen": self.bars_seen,
            "gaps": self.gaps,
            "missing_bars": self.missing_bars,
            "indicators": [indicator.state_dict() for indicator in self.indicators],
        }

    def load_state_dict(self, payload: dict[str, Any]) -> None:
        """Pulihkan keadaan. Susunan indikator dan parameternya harus sama dengan saat disimpan."""
        if payload.get("version") != STATE_VERSION:
            raise ValueError(f"Versi keadaan {payload.get('version')} tidak didukung (yang didukung {STATE_VERSION}).")
        if payload.get("timeframe") != self.timeframe:
            raise ValueError("Timeframe keadaan tersimpan berbeda dengan rangkaian ini.")
        saved = payload["indicators"]
        if len(saved) != len(self.indicators):
            raise ValueError("Jumlah indikator berbeda dengan keadaan tersimpan.")
        fresh = copy.deepcopy(self.indicators)
        for indicator, state in zip(fresh, saved, strict=True):
            indicator.load_state_dict(state)
        self.indicators = fresh
        self.last_open_time = payload["last_open_time"]
        self.bars_seen = int(payload["bars_seen"])
        self.gaps = int(payload["gaps"])
        self.missing_bars = int(payload["missing_bars"])


__all__ = ["GAP_MODES", "STATE_VERSION", "BarGapError", "BarOrderError", "FeaturePipeline"]
