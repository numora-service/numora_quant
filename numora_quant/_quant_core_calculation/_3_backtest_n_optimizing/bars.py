"""Menyiapkan candle untuk backtest: dari file store 1 menit ke timeframe bebas dalam menit."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .._1_data_n_research.features.incremental.bar import open_times_ms
from .._1_data_n_research.io.kline_store import read_klines
from .holdout import PROJECT_HOLDOUT, HoldoutPermit, HoldoutPolicy, check_range

MINUTE_MS = 60_000
DAY_MS = 86_400_000
PRICE_COLUMNS = ("open", "high", "low", "close")
DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "_1_data_n_research" / "_offline_data"


class BarError(ValueError):
    """Tabel candle tidak bisa dipakai backtest."""


def normalize_bars(df: pd.DataFrame) -> pd.DataFrame:
    """Rapikan tabel candle: kolom `open_time` (milidetik UTC), OHLCV bertipe angka, urut, tanpa waktu ganda.

    Menerima format file store (kolom `datetime`) maupun tabel yang sudah punya `open_time`. Candle dengan
    harga kosong, nol, atau tidak konsisten (high di bawah low, dan sejenisnya) ditolak, bukan diperbaiki.
    """
    for column in (*PRICE_COLUMNS, "volume"):
        if column not in df.columns:
            raise BarError(f"Kolom '{column}' tidak ada di tabel candle.")
    out = pd.DataFrame({"open_time": open_times_ms(df).to_numpy(dtype="int64")})
    for column in (*PRICE_COLUMNS, "volume"):
        out[column] = pd.to_numeric(df[column], errors="coerce").to_numpy(dtype=float)
    if "taker_buy_base" in df.columns:
        out["taker_buy_base"] = pd.to_numeric(df["taker_buy_base"], errors="coerce").to_numpy(dtype=float)
    out = out.drop_duplicates(subset="open_time", keep="last").sort_values("open_time").reset_index(drop=True)
    prices = out[list(PRICE_COLUMNS)].to_numpy()
    if out.empty:
        return out
    if not np.isfinite(prices).all() or (prices <= 0).any():
        raise BarError("Ada harga kosong, nol, atau negatif di tabel candle.")
    high, low = out["high"].to_numpy(), out["low"].to_numpy()
    body_high = np.maximum(out["open"].to_numpy(), out["close"].to_numpy())
    body_low = np.minimum(out["open"].to_numpy(), out["close"].to_numpy())
    if (high < body_high).any() or (low > body_low).any():
        raise BarError("Ada candle yang high-nya di bawah open/close atau low-nya di atas open/close.")
    return out


def infer_bar_ms(bars: pd.DataFrame) -> int:
    """Panjang satu candle dalam milidetik: selisih waktu buka terkecil. Butuh minimal 2 candle."""
    if len(bars) < 2:
        raise BarError("Butuh minimal 2 candle untuk menebak panjang candle; isi bar_ms secara eksplisit.")
    step = int(np.diff(bars["open_time"].to_numpy(dtype="int64")).min())
    if step <= 0:
        raise BarError("Waktu buka candle harus naik dan tidak boleh ganda.")
    return step


def resample_minutes(bars: pd.DataFrame, minutes: int, *, base_minutes: int = 1) -> tuple[pd.DataFrame, int]:
    """Gabungkan candle `base_minutes` menjadi candle `minutes` menit (angka bebas).

    Batas candle dihitung dari epoch UTC. Timeframe yang membagi habis 1440 menit (mis. 15, 30, 60, 240)
    selalu mulai tepat di 00.00 UTC = 08.00 WITA; timeframe lain (mis. 45) tidak sejajar dengan awal hari.
    Candle gabungan yang tidak lengkap (ada menit yang hilang) DIBUANG, karena high, low, dan volumenya tidak
    bisa dipercaya. Mengembalikan tabel candle dan jumlah candle yang dibuang.
    """
    if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes < 1:
        raise BarError(f"Timeframe harus bilangan bulat menit minimal 1, dapat {minutes!r}")
    if minutes % base_minutes != 0:
        raise BarError(f"Timeframe {minutes} menit bukan kelipatan candle sumber {base_minutes} menit.")
    if minutes == base_minutes or bars.empty:
        return bars.reset_index(drop=True), 0
    need = minutes // base_minutes
    bucket = bars["open_time"].to_numpy(dtype="int64") // (minutes * MINUTE_MS)
    groups = bars.groupby(bucket, sort=True)
    agg: dict[str, Any] = {
        "open": ("open", "first"),
        "high": ("high", "max"),
        "low": ("low", "min"),
        "close": ("close", "last"),
        "volume": ("volume", "sum"),
        "count": ("open", "size"),
    }
    if "taker_buy_base" in bars.columns:
        agg["taker_buy_base"] = ("taker_buy_base", "sum")
    out = groups.agg(**agg)
    out.insert(0, "open_time", out.index.to_numpy(dtype="int64") * minutes * MINUTE_MS)
    complete = out["count"] == need
    dropped = int((~complete).sum())
    out = out.loc[complete].drop(columns="count").reset_index(drop=True)
    return out, dropped


def load_bars(
    symbol: str,
    minutes: int,
    start: Any,
    end: Any,
    *,
    market: str = "futures",
    data_dir: Path | str | None = None,
    holdout: HoldoutPolicy | None = PROJECT_HOLDOUT,
    permit: HoldoutPermit | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Baca candle 1 menit dari store lalu bentuk timeframe `minutes` menit.

    `start` dan `end` adalah tanggal UTC, keduanya termasuk (hari `end` dibaca penuh). Rentang yang menyentuh
    holdout ditolak sebelum satu file pun dibaca, kecuali ada `permit`. Mengembalikan tabel candle dan catatan
    (jumlah candle sumber, candle gabungan yang dibuang, lubang data).
    """
    lo = pd.Timestamp(start, tz="UTC") if pd.Timestamp(start).tzinfo is None else pd.Timestamp(start).tz_convert("UTC")
    hi_day = pd.Timestamp(end, tz="UTC") if pd.Timestamp(end).tzinfo is None else pd.Timestamp(end).tz_convert("UTC")
    hi = hi_day.normalize() + pd.Timedelta(days=1) - pd.Timedelta(milliseconds=1)
    if hi < lo:
        raise BarError("Tanggal akhir lebih awal dari tanggal awal.")
    lo_ms, hi_ms = int(lo.timestamp() * 1000), int(hi.timestamp() * 1000) + 1
    touches = check_range(lo_ms, hi_ms, holdout, permit)
    raw = read_klines(data_dir or DEFAULT_DATA_DIR, symbol, "1m", lo, hi, derivative=market)
    if raw.empty:
        raise BarError(f"Tidak ada candle 1m {symbol} ({market}) pada {lo.date()} sampai {hi.date()} di store.")
    source = normalize_bars(raw)
    gaps = int((np.diff(source["open_time"].to_numpy(dtype="int64")) != MINUTE_MS).sum())
    bars, dropped = resample_minutes(source, minutes)
    if bars.empty:
        raise BarError("Tidak ada candle lengkap pada rentang itu setelah digabung.")
    info = {
        "symbol": symbol,
        "market": market,
        "minutes": minutes,
        "source_rows": len(source),
        "source_gaps": gaps,
        "bars": len(bars),
        "incomplete_dropped": dropped,
        "start_ms": int(bars["open_time"].iloc[0]),
        "end_ms": int(bars["open_time"].iloc[-1]) + minutes * MINUTE_MS,
        "touches_holdout": touches,
    }
    return bars, info
