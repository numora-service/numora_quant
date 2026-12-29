"""Indikator inkremental. Setiap class punya pasangan batch dan wajib lulus uji paritas.

Pasangan batch EMA, Bollinger, VWAP, dan Aggression z-score adalah kode lama yang tidak diubah
(`features/_examples`, `features/registry.py`). Pasangan batch sisanya ada di `batch.py`.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any

from .._examples.ema import ema as ema_batch
from .._examples.vwap import vwap as vwap_batch
from . import batch
from .bar import Bar
from .base import (
    IncrementalIndicator,
    Value,
    Window,
    mean_std,
    register_incremental,
)

NAN = math.nan


@register_incremental(
    "ema",
    batch=ema_batch,
    description="Exponential Moving Average dari close, beberapa periode sekaligus.",
    purpose="Arah rata-rata harga yang lebih cepat mengikuti harga terbaru daripada rata-rata biasa.",
)
class EmaIncremental(IncrementalIndicator):
    """EMA (`ewm(span=p, adjust=False)`): nilai pertama = close pertama.

    Pemanasan: 5 x periode terbesar. Sesudah itu sisa pengaruh titik mulai di bawah 0,005%.
    """

    STATE = ("values",)

    def __init__(self, *, periods: Iterable[int] = (9, 21, 50)) -> None:
        self.periods = tuple(int(p) for p in periods)
        if not self.periods or min(self.periods) < 1:
            raise ValueError("periods harus berisi bilangan bulat positif.")
        super().__init__(periods=list(self.periods))
        self.values: list[float | None] = [None] * len(self.periods)

    @property
    def columns(self) -> tuple[str, ...]:
        return tuple(f"ema_{p}" for p in self.periods)

    @property
    def warmup(self) -> int:
        return 5 * max(self.periods)

    def update(self, bar: Bar) -> dict[str, Value]:
        out: dict[str, Value] = {}
        for i, period in enumerate(self.periods):
            alpha = 2.0 / (period + 1.0)
            previous = self.values[i]
            value = bar.close if previous is None else (1.0 - alpha) * previous + alpha * bar.close
            self.values[i] = value
            out[f"ema_{period}"] = value
        return out


@register_incremental(
    "bollinger",
    batch=batch.bollinger,
    description="Bollinger Bands: rata-rata close dan pita atas bawah sejauh k simpangan baku.",
    purpose="Melihat apakah harga sedang jauh dari rata-ratanya dan seberapa lebar gerak belakangan ini.",
)
class BollingerIncremental(IncrementalIndicator):
    """Bollinger Bands. Mulai keluar sejak `max(2, period // 4)` candle, penuh sejak `period` candle."""

    STATE = ("window",)

    def __init__(self, *, period: int = 20, num_dev: float = 2.0) -> None:
        if period < 2:
            raise ValueError("period minimal 2.")
        super().__init__(period=int(period), num_dev=float(num_dev))
        self.period, self.num_dev = int(period), float(num_dev)
        self.min_periods = max(2, self.period // 4)
        self.window = Window(self.period)

    @property
    def columns(self) -> tuple[str, ...]:
        return ("bb_mid", "bb_upper", "bb_lower", "bb_width")

    @property
    def warmup(self) -> int:
        return self.period

    def update(self, bar: Bar) -> dict[str, Value]:
        self.window.push(bar.close)
        mid, std = mean_std(self.window.valid(), self.min_periods)
        upper, lower = mid + self.num_dev * std, mid - self.num_dev * std
        width = (upper - lower) / mid if mid != 0.0 else NAN
        return {"bb_mid": mid, "bb_upper": upper, "bb_lower": lower, "bb_width": width}


_VWAP_BUCKET_MS = {"day": batch.DAY_MS, "session": 8 * batch.HOUR_MS}


@register_incremental(
    "vwap",
    batch=vwap_batch,
    description="VWAP: harga rata-rata tertimbang volume sejak awal hari, beserta pita atas dan bawah.",
    purpose="Harga wajar hari itu menurut volume; dipakai sebagai acuan mahal atau murah dalam satu hari.",
)
class VwapIncremental(IncrementalIndicator):
    """VWAP dengan reset per hari UTC ("day"), per 8 jam ("session"), atau tanpa reset ("none").

    "day" mulai 00.00 UTC, yaitu 08.00 WITA, jadi sama dengan satu session pemilik.
    """

    STATE = ("bucket", "cum_pv", "cum_volume", "cum_diff")

    def __init__(self, *, anchor: str = "day", num_dev: float = 1.0) -> None:
        if anchor not in ("day", "session", "none"):
            raise ValueError("anchor harus 'day', 'session', atau 'none'.")
        super().__init__(anchor=anchor, num_dev=float(num_dev))
        self.anchor, self.num_dev = anchor, float(num_dev)
        self.bucket: int | None = None
        self.cum_pv = 0.0
        self.cum_volume = 0.0
        self.cum_diff = 0.0

    @property
    def columns(self) -> tuple[str, ...]:
        return ("vwap", "vwap_upper", "vwap_lower")

    def update(self, bar: Bar) -> dict[str, Value]:
        size = _VWAP_BUCKET_MS.get(self.anchor)
        bucket = bar.open_time // size if size else 0
        if bucket != self.bucket:
            self.bucket, self.cum_pv, self.cum_volume, self.cum_diff = bucket, 0.0, 0.0, 0.0
        typical = (bar.high + bar.low + bar.close) / 3.0
        self.cum_pv += typical * bar.volume
        self.cum_volume += bar.volume
        if self.cum_volume == 0.0:
            return {"vwap": NAN, "vwap_upper": NAN, "vwap_lower": NAN}
        value = self.cum_pv / self.cum_volume
        self.cum_diff += (typical - value) ** 2 * bar.volume
        std = math.sqrt(self.cum_diff / self.cum_volume)
        return {"vwap": value, "vwap_upper": value + self.num_dev * std, "vwap_lower": value - self.num_dev * std}


@register_incremental(
    "aggression_zscore",
    batch=batch.aggression_zscore,
    description="Z-score delta (beli agresif dikurangi jual agresif) terhadap jendela candle terakhir.",
    purpose="Menandai candle dengan dorongan beli atau jual agresif yang jauh di atas kebiasaan belakangan ini.",
)
class AggressionZscoreIncremental(IncrementalIndicator):
    """Versi tanpa melihat masa depan dari Aggression: pembandingnya hanya `lookback` candle terakhir.

    Aggression di chart (rata-rata dan simpangan baku seluruh data yang tampil) tidak diubah.
    """

    STATE = ("window",)

    def __init__(self, *, lookback: int = 100, spike_threshold: float = 3.0) -> None:
        super().__init__(lookback=int(lookback), spike_threshold=float(spike_threshold))
        self.lookback, self.spike_threshold = int(lookback), float(spike_threshold)
        self.min_periods = max(10, self.lookback // 4)
        self.window = Window(self.lookback)

    @property
    def columns(self) -> tuple[str, ...]:
        return ("delta_zscore", "is_buy_spike", "is_sell_spike")

    @property
    def warmup(self) -> int:
        return self.lookback

    def update(self, bar: Bar) -> dict[str, Value]:
        taker_sell = bar.volume - bar.taker_buy_base
        delta = bar.taker_buy_base - taker_sell
        self.window.push(delta)
        mean, std = mean_std(self.window.valid(), self.min_periods)
        zscore = (delta - mean) / std if std != 0.0 else NAN
        return {
            "delta_zscore": zscore,
            "is_buy_spike": bool(zscore >= self.spike_threshold),
            "is_sell_spike": bool(zscore <= -self.spike_threshold),
        }


class _Wilder:
    """Perataan Wilder untuk satu deret: rata-rata `period` nilai pertama, lalu `(lama * (n-1) + baru) / n`."""

    def __init__(self, period: int) -> None:
        self.period = period

    def step(self, state: list[float], value: float) -> float:
        """`state` = [jumlah nilai yang sudah masuk, nilai berjalan]. Mengembalikan nilai rata, atau NaN."""
        count = int(state[0]) + 1
        state[0] = count
        if count < self.period:
            state[1] += value
            return NAN
        if count == self.period:
            state[1] = (state[1] + value) / self.period
        else:
            alpha = 1.0 / self.period
            state[1] = (1.0 - alpha) * state[1] + alpha * value
        return state[1]


@register_incremental(
    "atr",
    batch=batch.atr,
    description="Average True Range (Wilder): rata-rata jarak gerak per candle, termasuk gap dari close sebelumnya.",
    purpose="Ukuran gerak wajar per candle dalam satuan harga; dasar jarak stop dan ukuran posisi.",
)
class AtrIncremental(IncrementalIndicator):
    """ATR Wilder. Kosong sampai `period` candle. Pemanasan 10 x period (sisa pengaruh awal di bawah 0,005%)."""

    STATE = ("prev_close", "smooth")

    def __init__(self, *, period: int = 14) -> None:
        if period < 1:
            raise ValueError("period minimal 1.")
        super().__init__(period=int(period))
        self.period = int(period)
        self._wilder = _Wilder(self.period)
        self.prev_close: float | None = None
        self.smooth: list[float] = [0, 0.0]

    @property
    def columns(self) -> tuple[str, ...]:
        return ("tr", "atr")

    @property
    def warmup(self) -> int:
        return 10 * self.period

    def update(self, bar: Bar) -> dict[str, Value]:
        true_range = bar.high - bar.low
        if self.prev_close is not None:
            true_range = max(true_range, abs(bar.high - self.prev_close), abs(bar.low - self.prev_close))
        self.prev_close = bar.close
        return {"tr": true_range, "atr": self._wilder.step(self.smooth, true_range)}


@register_incremental(
    "rsi",
    batch=batch.rsi,
    description="Relative Strength Index (Wilder), skala 0 sampai 100.",
    purpose="Perbandingan besar kenaikan dan penurunan belakangan ini; mendekati 100 berarti hampir selalu naik.",
)
class RsiIncremental(IncrementalIndicator):
    """RSI Wilder. Kosong sampai ada `period` perubahan harga. Pemanasan 10 x period."""

    STATE = ("prev_close", "gain", "loss")

    def __init__(self, *, period: int = 14) -> None:
        if period < 1:
            raise ValueError("period minimal 1.")
        super().__init__(period=int(period))
        self.period = int(period)
        self._wilder = _Wilder(self.period)
        self.prev_close: float | None = None
        self.gain: list[float] = [0, 0.0]
        self.loss: list[float] = [0, 0.0]

    @property
    def columns(self) -> tuple[str, ...]:
        return ("rsi",)

    @property
    def warmup(self) -> int:
        return 10 * self.period

    def update(self, bar: Bar) -> dict[str, Value]:
        previous, self.prev_close = self.prev_close, bar.close
        if previous is None:
            return {"rsi": NAN}
        change = bar.close - previous
        gain = self._wilder.step(self.gain, max(change, 0.0))
        loss = self._wilder.step(self.loss, max(-change, 0.0))
        if math.isnan(gain):
            return {"rsi": NAN}
        total = gain + loss
        return {"rsi": 50.0 if total == 0.0 else 100.0 * gain / total}


@register_incremental(
    "realized_vol",
    batch=batch.realized_vol,
    description="Simpangan baku log return per candle pada jendela candle terakhir.",
    purpose="Seberapa besar harga bergoyang belakangan ini; bahan prediksi volatilitas dan filter rezim.",
)
class RealizedVolIncremental(IncrementalIndicator):
    """Realized volatility, satuan log per candle. Kosong sampai ada `window` log return."""

    STATE = ("prev_close", "returns")

    def __init__(self, *, window: int = 60) -> None:
        if window < 2:
            raise ValueError("window minimal 2.")
        super().__init__(window=int(window))
        self.size = int(window)
        self.prev_close: float | None = None
        self.returns = Window(self.size)

    @property
    def columns(self) -> tuple[str, ...]:
        return ("log_return", "realized_vol")

    @property
    def warmup(self) -> int:
        return self.size + 1

    def update(self, bar: Bar) -> dict[str, Value]:
        previous, self.prev_close = self.prev_close, bar.close
        log_return = NAN if previous is None else math.log(bar.close / previous)
        self.returns.push(log_return)
        _, std = mean_std(self.returns.valid(), self.size)
        return {"log_return": log_return, "realized_vol": std}


@register_incremental(
    "donchian",
    batch=batch.donchian,
    description="Donchian channel: high tertinggi dan low terendah pada jendela candle terakhir.",
    purpose="Batas atas dan bawah gerak belakangan ini; dasar sinyal breakout.",
)
class DonchianIncremental(IncrementalIndicator):
    """Donchian channel termasuk candle ini. Kosong sampai `period` candle."""

    STATE = ("highs", "lows")

    def __init__(self, *, period: int = 20) -> None:
        super().__init__(period=int(period))
        self.period = int(period)
        self.highs, self.lows = Window(self.period), Window(self.period)

    @property
    def columns(self) -> tuple[str, ...]:
        return ("dc_upper", "dc_lower", "dc_mid")

    @property
    def warmup(self) -> int:
        return self.period

    def update(self, bar: Bar) -> dict[str, Value]:
        self.highs.push(bar.high)
        self.lows.push(bar.low)
        if len(self.highs.values) < self.period:
            return {"dc_upper": NAN, "dc_lower": NAN, "dc_mid": NAN}
        upper, lower = max(self.highs.values), min(self.lows.values)
        return {"dc_upper": upper, "dc_lower": lower, "dc_mid": (upper + lower) / 2.0}


@register_incremental(
    "session_stats",
    batch=batch.session_stats,
    description="Open, High, Low, dan Median session berjalan, serta High, Low, Close, Median session sebelumnya.",
    purpose="Level acuan per session (08.00 WITA sampai 08.00 WITA esok hari) untuk aturan masuk dan keluar.",
)
class SessionStatsIncremental(IncrementalIndicator):
    """Level session. Median = (High - Low) / 2 + Low. Session bawaan mulai 00.00 UTC = 08.00 WITA."""

    STATE = ("session", "current", "previous_session", "previous")

    def __init__(self, *, start_utc_hour: int = 0) -> None:
        if not 0 <= int(start_utc_hour) <= 23:
            raise ValueError("start_utc_hour harus 0 sampai 23.")
        super().__init__(start_utc_hour=int(start_utc_hour))
        self.offset_ms = int(start_utc_hour) * batch.HOUR_MS
        self.session: int | None = None
        self.current: list[float] = [NAN, NAN, NAN, NAN]  # open, high, low, close
        self.previous_session: int | None = None
        self.previous: list[float] = [NAN, NAN, NAN, NAN]

    @property
    def columns(self) -> tuple[str, ...]:
        return (
            "session_open",
            "session_high",
            "session_low",
            "session_median",
            "prev_session_high",
            "prev_session_low",
            "prev_session_close",
            "prev_session_median",
        )

    def update(self, bar: Bar) -> dict[str, Value]:
        session = (bar.open_time - self.offset_ms) // batch.DAY_MS
        if session != self.session:
            if self.session is not None:
                self.previous_session, self.previous = self.session, list(self.current)
            self.session = session
            self.current = [bar.open, bar.high, bar.low, bar.close]
        else:
            self.current[1] = max(self.current[1], bar.high)
            self.current[2] = min(self.current[2], bar.low)
            self.current[3] = bar.close
        _, high, low, _ = self.current
        if self.previous_session == session - 1:
            _, prev_high, prev_low, prev_close = self.previous
            prev_median = (prev_high - prev_low) / 2.0 + prev_low
        else:
            prev_high = prev_low = prev_close = prev_median = NAN
        return {
            "session_open": self.current[0],
            "session_high": high,
            "session_low": low,
            "session_median": (high - low) / 2.0 + low,
            "prev_session_high": prev_high,
            "prev_session_low": prev_low,
            "prev_session_close": prev_close,
            "prev_session_median": prev_median,
        }


def default_indicators(**overrides: dict[str, Any]) -> list[IncrementalIndicator]:
    """Semua indikator terdaftar dengan parameter bawaan. `overrides`: {"atr": {"period": 20}}."""
    from .base import INCREMENTAL_REGISTRY

    return [spec.factory(**overrides.get(name, {})) for name, spec in sorted(INCREMENTAL_REGISTRY.items())]


__all__ = [
    "AggressionZscoreIncremental",
    "AtrIncremental",
    "BollingerIncremental",
    "DonchianIncremental",
    "EmaIncremental",
    "RealizedVolIncremental",
    "RsiIncremental",
    "SessionStatsIncremental",
    "VwapIncremental",
    "default_indicators",
]
