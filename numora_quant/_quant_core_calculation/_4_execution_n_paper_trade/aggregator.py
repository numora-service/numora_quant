"""Penggabung candle untuk live engine: candle dasar (mis. 1 menit) menjadi candle timeframe bebas dalam menit.

Aturannya sama dengan `resample_minutes` di backtest (`_3_backtest_n_optimizing/bars.py`): batas candle dihitung
dari epoch UTC, dan candle gabungan yang tidak lengkap dibuang. Bedanya, di sini candle datang satu per satu.
"""

from __future__ import annotations

import math
from typing import Any

from .._1_data_n_research.features.incremental.bar import Bar

MINUTE_MS = 60_000
STATE_VERSION = 1


class BarAggregator:
    """Menerima candle dasar yang sudah tutup dan mengeluarkan candle `minutes` menit saat lengkap.

    Args:
        minutes: Timeframe tujuan dalam menit (angka bebas, kelipatan `base_minutes`).
        base_minutes: Panjang candle sumber dalam menit.

    Attributes:
        dropped: Jumlah candle gabungan yang dibuang karena tidak lengkap (termasuk potongan di awal).
    """

    def __init__(self, minutes: int, base_minutes: int = 1) -> None:
        for name, value in (("minutes", minutes), ("base_minutes", base_minutes)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} harus bilangan bulat menit minimal 1, dapat {value!r}")
        if minutes % base_minutes != 0:
            raise ValueError(f"Timeframe {minutes} menit bukan kelipatan candle sumber {base_minutes} menit.")
        self.minutes = minutes
        self.base_minutes = base_minutes
        self.need = minutes // base_minutes
        self.bar_ms = minutes * MINUTE_MS
        self.base_ms = base_minutes * MINUTE_MS
        self.dropped = 0
        self._bucket: int | None = None
        self._count = 0
        self._open = self._high = self._low = self._close = math.nan
        self._volume = 0.0
        self._taker = 0.0

    @property
    def pending_count(self) -> int:
        """Jumlah candle dasar yang sudah terkumpul di candle gabungan yang sedang berjalan."""
        return self._count

    def bucket_start(self, open_time: int) -> int:
        """Waktu buka candle gabungan yang memuat candle dasar ber-`open_time` (milidetik UTC)."""
        return open_time // self.bar_ms * self.bar_ms

    def push(self, bar: Bar) -> Bar | None:
        """Masukkan satu candle dasar. Mengembalikan candle gabungan bila candle ini melengkapinya.

        Candle dasar diandaikan datang urut. Candle gabungan yang kehilangan satu saja candle dasar dibuang,
        karena high, low, dan volumenya tidak bisa dipercaya.
        """
        bucket = bar.open_time // self.bar_ms
        if bucket != self._bucket:
            if self._count:
                self.dropped += 1
            self._bucket = bucket
            self._count = 0
            self._open, self._high, self._low = bar.open, bar.high, bar.low
            self._volume = 0.0
            self._taker = 0.0
        self._count += 1
        self._high = max(self._high, bar.high)
        self._low = min(self._low, bar.low)
        self._close = bar.close
        self._volume += bar.volume
        self._taker += bar.taker_buy_base
        last_slot = bar.open_time == bucket * self.bar_ms + (self.need - 1) * self.base_ms
        if not last_slot:
            return None
        complete = self._count == self.need
        out = Bar(bucket * self.bar_ms, self._open, self._high, self._low, self._close, self._volume, self._taker)
        self._count = 0
        self._bucket = None
        if not complete:
            self.dropped += 1
            return None
        return out

    def preview(self, forming: Bar | None = None) -> Bar | None:
        """Candle gabungan yang SEDANG berjalan, hanya untuk ditampilkan di chart.

        Menggabung candle dasar yang sudah terkumpul dengan `forming` (candle dasar yang belum tutup, dari
        stream). Tidak mengubah keadaan penggabung dan tidak boleh dipakai mengambil keputusan: isinya masih
        bisa berubah sampai candle tutup. Mengembalikan None bila belum ada apa pun untuk digambar.
        """
        held: Bar | None = None
        if self._count and self._bucket is not None:
            held = Bar(
                self._bucket * self.bar_ms, self._open, self._high, self._low, self._close, self._volume, self._taker
            )
        if forming is None:
            return held
        bucket = forming.open_time // self.bar_ms
        if held is None or bucket > held.open_time // self.bar_ms:
            return Bar(
                bucket * self.bar_ms,
                forming.open,
                forming.high,
                forming.low,
                forming.close,
                forming.volume,
                forming.taker_buy_base,
            )
        if bucket < held.open_time // self.bar_ms:
            return held  # `forming` sudah basi (lebih tua dari candle yang terkumpul)
        return Bar(
            held.open_time,
            held.open,
            max(held.high, forming.high),
            min(held.low, forming.low),
            forming.close,
            held.volume + forming.volume,
            held.taker_buy_base + forming.taker_buy_base,  # NaN bila salah satunya tidak punya angka ini
        )

    def state_dict(self) -> dict[str, Any]:
        """Keadaan penggabung, bisa disimpan sebagai JSON."""
        return {
            "version": STATE_VERSION,
            "minutes": self.minutes,
            "base_minutes": self.base_minutes,
            "dropped": self.dropped,
            "bucket": self._bucket,
            "count": self._count,
            "ohlc": [self._open, self._high, self._low, self._close] if self._count else None,
            "volume": self._volume,
            "taker": None if math.isnan(self._taker) else self._taker,
        }

    def load_state_dict(self, payload: dict[str, Any]) -> None:
        """Pulihkan keadaan dari `state_dict`. Timeframe yang berbeda ditolak."""
        if payload.get("version") != STATE_VERSION:
            raise ValueError(f"Versi keadaan penggabung {payload.get('version')} tidak didukung.")
        if payload.get("minutes") != self.minutes or payload.get("base_minutes") != self.base_minutes:
            raise ValueError("Keadaan penggabung tersimpan dibuat untuk timeframe yang berbeda.")
        self.dropped = int(payload["dropped"])
        self._bucket = payload["bucket"]
        self._count = int(payload["count"])
        ohlc = payload.get("ohlc")
        if ohlc is not None:
            self._open, self._high, self._low, self._close = (float(v) for v in ohlc)
        self._volume = float(payload["volume"])
        self._taker = math.nan if payload.get("taker") is None else float(payload["taker"])


__all__ = ["MINUTE_MS", "BarAggregator"]
