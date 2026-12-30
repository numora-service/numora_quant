"""Time series momentum (TSMOM): ikut arah return aset itu sendiri selama `lookback` candle terakhir.

Gagasan (Moskowitz, Ooi, Pedersen 2012): aset yang naik selama beberapa waktu terakhir cenderung masih naik
sebentar lagi, dan sebaliknya. Yang dilihat hanya return aset itu sendiri, bukan perbandingan dengan aset lain.

Aturan di sini, saat candle t tutup:

- Momentum t = close t dibagi close `lookback` candle sebelumnya, dikurangi 1.
- LONG saat momentum berubah menjadi positif. SHORT saat momentum berubah menjadi negatif.
- Posisi LONG ditutup saat momentum tidak lagi positif; SHORT ditutup saat momentum tidak lagi negatif.
- Stop = close t dikurangi (LONG) atau ditambah (SHORT) `atr_mult` x ATR t.

Bedanya dengan makalah aslinya, dan alasannya:

- Makalah memegang posisi terus dan menyeimbangkan ulang tiap bulan tanpa stop. Kontrak strategi proyek ini
  mewajibkan stop, jadi posisi bisa keluar lebih dulu. Setelah terkena stop, strategi TIDAK masuk lagi sampai
  momentum berbalik lalu kembali; masuk ulang di candle berikutnya hanya akan mengulang trade yang baru gagal.
- Makalah menskalakan ukuran posisi dengan volatilitas. Di sini ukuran ditentukan `RiskEngine` dari jarak
  stop: stop berbasis ATR membuat risiko per trade sama besar saat pasar tenang maupun ramai, yang berperan
  sama.

Riwayat yang dibutuhkan: sinyal candle t memakai tanda momentum t dan t-1, jadi strategi harus melihat paling
sedikit `lookback + 2` candle. Dengan riwayat lebih pendek, tanda sebelumnya selalu "belum ada" dan strategi
akan masuk lagi di tiap candle. Engine live menolak `max_history` yang kurang dari `history_needed`.

Batasan: momentum yang berkisar di sekitar nol menghasilkan banyak sinyal bolak-balik, dan tiap sinyal membayar
biaya. Strategi ini tidak diklaim menguntungkan; hasil ujinya ada di test tracker.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd

from .._common import batch_atr
from .base import StrategySpec, empty_signals, register_strategy


def momentum(close: pd.Series, lookback: int) -> pd.Series:
    """Return `lookback` candle terakhir: close t / close t-lookback - 1. Kosong sampai data cukup.

    Harga yang nol, negatif, kosong, atau tak terhingga ditolak: pembagian dengannya menghasilkan momentum
    palsu (tak terhingga atau bertanda terbalik) yang akan terbaca sebagai sinyal.
    """
    if lookback < 1:
        raise ValueError("lookback minimal 1 candle")
    values = close.astype(float)
    if not bool((np.isfinite(values) & (values > 0)).all()):
        raise ValueError("close harus angka positif dan terhingga di semua candle")
    return values / values.shift(lookback) - 1.0


def history_needed(params: Mapping[str, Any]) -> int:
    """Candle paling sedikit supaya sinyal baris terakhir benar: tanda momentum t-1 dan ATR t harus ada."""
    return max(int(params["lookback"]) + 2, int(params["atr_period"]) + 1)


def tsmom(bars: pd.DataFrame, params: Mapping[str, Any]) -> pd.DataFrame:
    """Sinyal TSMOM. Baris t hanya memakai close sampai t dan ATR sampai t."""
    lookback = int(params["lookback"])
    atr_period = int(params["atr_period"])
    atr_mult = float(params["atr_mult"])
    if atr_period < 1:
        raise ValueError("atr_period minimal 1 candle")
    if not math.isfinite(atr_mult) or atr_mult <= 0:
        raise ValueError("atr_mult harus lebih besar dari nol dan terhingga")
    close = bars["close"].astype(float)
    atr = batch_atr(bars, atr_period)
    # Tanda momentum: 1 naik, -1 turun, 0 datar atau belum ada data.
    sign = np.sign(momentum(close, lookback)).fillna(0.0).to_numpy()
    before = np.concatenate(([0.0], sign[:-1]))
    ready = (np.isfinite(atr) & (atr > 0)).to_numpy()
    go_long = ready & (sign == 1) & (before != 1)
    go_short = ready & (sign == -1) & (before != -1) & bool(params["allow_short"])
    side = np.where(go_long, 1, np.where(go_short, -1, 0))
    stop = np.where(side == 1, close - atr_mult * atr, np.where(side == -1, close + atr_mult * atr, np.nan))
    # Stop yang nol, negatif, atau tak terhingga tidak bisa dipakai: sinyalnya dibuang.
    bad = (side != 0) & ~(np.isfinite(stop) & (stop > 0))
    out = empty_signals(bars.index)
    out["side"] = np.where(bad, 0, side).astype("int8")
    out["stop"] = np.where(bad, np.nan, stop)
    out["exit_long"] = sign != 1
    out["exit_short"] = sign != -1
    return out


def tsmom_plots(bars: pd.DataFrame, params: Mapping[str, Any]) -> dict[str, pd.Series]:
    """Garis pembanding TSMOM: close `lookback` candle sebelumnya.

    Momentum positif persis saat close candle ini di atas garis, negatif saat di bawahnya. Harga yang memotong
    garis ke atas = sinyal LONG, ke bawah = sinyal SHORT (bila ATR sudah ada).
    """
    lookback = int(params["lookback"])
    return {f"Close {lookback} candle lalu": bars["close"].astype(float).shift(lookback)}


TSMOM = register_strategy(
    StrategySpec(
        name="tsmom",
        function=tsmom,
        defaults={"lookback": 84, "atr_period": 14, "atr_mult": 3.0, "allow_short": True},
        description="Ikut arah return aset itu sendiri selama N candle terakhir (time series momentum).",
        note="Metode tier 1 Method Library. Setelah terkena stop, tidak masuk lagi sampai momentum berbalik.",
        min_history=history_needed,
        plots=tsmom_plots,
    )
)
