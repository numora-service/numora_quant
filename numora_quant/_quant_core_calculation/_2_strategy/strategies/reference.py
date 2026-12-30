"""Strategi acuan untuk menguji mesin backtest. Bukan rekomendasi dan tidak diklaim menguntungkan.

- `donchian_breakout`: masuk saat harga tutup menembus channel tertinggi atau terendah N candle sebelumnya.
- `random_entry`: masuk acak. Dipakai sebagai pembanding: hasil bersihnya harus mendekati minus biaya.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd

from .._common import batch_atr, batch_donchian
from .base import StrategySpec, empty_signals, register_strategy


def donchian_breakout(bars: pd.DataFrame, params: Mapping[str, Any]) -> pd.DataFrame:
    """Breakout Donchian dengan stop berbasis ATR.

    Saat candle t tutup:

    - LONG bila close t di atas high tertinggi `entry_period` candle SEBELUM t. SHORT sebaliknya.
    - Stop = close t dikurangi (LONG) atau ditambah (SHORT) `atr_mult` x ATR t.
    - Posisi LONG ditutup bila close t di bawah low terendah `exit_period` candle sebelum t. SHORT sebaliknya.
    """
    entry_period = int(params["entry_period"])
    exit_period = int(params["exit_period"])
    atr_mult = float(params["atr_mult"])
    close = bars["close"].astype(float)
    entry = batch_donchian(bars, entry_period)
    leave = batch_donchian(bars, exit_period)
    upper_prev = entry["dc_upper"].shift(1)
    lower_prev = entry["dc_lower"].shift(1)
    exit_upper_prev = leave["dc_upper"].shift(1)
    exit_lower_prev = leave["dc_lower"].shift(1)
    atr = batch_atr(bars, int(params["atr_period"]))

    out = empty_signals(bars.index)
    ready = atr.notna() & (atr > 0)
    go_long = ready & (close > upper_prev)
    go_short = ready & (close < lower_prev) & bool(params["allow_short"])
    side = np.where(go_long, 1, np.where(go_short, -1, 0))
    out["side"] = side.astype("int8")
    stop = np.where(side == 1, close - atr_mult * atr, np.where(side == -1, close + atr_mult * atr, np.nan))
    # Stop LONG yang jatuh ke nol atau negatif tidak bisa dipakai: sinyalnya dibuang.
    bad = (side != 0) & ~(stop > 0)
    out.loc[bad, "side"] = 0
    out["stop"] = np.where(bad, np.nan, stop)
    out["exit_long"] = (close < exit_lower_prev).fillna(False).to_numpy()
    out["exit_short"] = (close > exit_upper_prev).fillna(False).to_numpy()
    return out


def donchian_plots(bars: pd.DataFrame, params: Mapping[str, Any]) -> dict[str, pd.Series]:
    """Garis yang dibandingkan `donchian_breakout` dengan close candle t: channel candle SEBELUM t.

    Nilai di candle t sudah digeser satu candle, sama persis dengan yang dipakai sinyal, jadi close yang tutup
    di luar garis masuk = sinyal masuk di candle itu (bila ATR sudah ada).
    """
    entry_period = int(params["entry_period"])
    exit_period = int(params["exit_period"])
    entry = batch_donchian(bars, entry_period)
    leave = batch_donchian(bars, exit_period)
    return {
        f"Masuk LONG: high {entry_period} candle": entry["dc_upper"].shift(1),
        f"Masuk SHORT: low {entry_period} candle": entry["dc_lower"].shift(1),
        f"Keluar LONG: low {exit_period} candle": leave["dc_lower"].shift(1),
        f"Keluar SHORT: high {exit_period} candle": leave["dc_upper"].shift(1),
    }


def random_entry(bars: pd.DataFrame, params: Mapping[str, Any]) -> pd.DataFrame:
    """Masuk acak dengan peluang `probability` per candle, arah acak, stop `atr_mult` x ATR.

    Angka acaknya ditentukan `seed` dan urutan candle, jadi hasil pada candle t tidak bergantung pada candle
    sesudah t. Posisi ditutup oleh stop atau oleh batas lama pegang di mesin backtest (`max_hold_bars`).
    """
    rng = np.random.default_rng(int(params["seed"]))
    n = len(bars)
    # Dua angka acak per candle diambil baris demi baris, sehingga angka untuk candle t sama berapa pun
    # panjang datanya. Mengambil dua deret terpisah membuat deret kedua bergeser saat data bertambah.
    numbers = rng.random((n, 2))
    draw = numbers[:, 0]
    direction = np.where(numbers[:, 1] < 0.5, 1, -1)
    close = bars["close"].astype(float)
    atr = batch_atr(bars, int(params["atr_period"]))
    ready = (atr.notna() & (atr > 0)).to_numpy()
    side = np.where(ready & (draw < float(params["probability"])), direction, 0)
    if not bool(params["allow_short"]):
        side = np.where(side == -1, 0, side)
    atr_mult = float(params["atr_mult"])
    stop = np.where(side == 1, close - atr_mult * atr, np.where(side == -1, close + atr_mult * atr, np.nan))
    bad = (side != 0) & ~(stop > 0)
    out = empty_signals(bars.index)
    out["side"] = np.where(bad, 0, side).astype("int8")
    out["stop"] = np.where(bad, np.nan, stop)
    return out


DONCHIAN_BREAKOUT = register_strategy(
    StrategySpec(
        name="donchian_breakout",
        function=donchian_breakout,
        defaults={"entry_period": 20, "exit_period": 10, "atr_period": 14, "atr_mult": 2.0, "allow_short": True},
        description="Masuk searah saat harga tutup menembus level tertinggi atau terendah N candle terakhir.",
        note="Strategi acuan untuk menguji mesin backtest. Belum terbukti menutup biaya.",
        plots=donchian_plots,
    )
)

RANDOM_ENTRY = register_strategy(
    StrategySpec(
        name="random_entry",
        function=random_entry,
        defaults={"probability": 0.02, "seed": 7, "atr_period": 14, "atr_mult": 2.0, "allow_short": True},
        description="Masuk secara acak. Pembanding: tanpa keunggulan, hasil bersih mendekati minus biaya.",
        note="Hanya untuk memeriksa mesin backtest dan hitungan biaya.",
    )
)
