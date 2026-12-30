"""Penyaring sinyal: apakah transaksi ini berpeluang untung setelah biaya, bukan ke mana harga bergerak?

Sepuluh fitur saat candle sinyal tutup:
- Arah sinyal, return 24 candle searah sinyal, dan posisi tutup dalam rentang searah sinyal: kekuatan gerak.
- ATR/harga, rentang/harga, dan volume relatif: aktivitas dibanding rata-rata sebelumnya pada nama hari
  UTC yang sama. Jarak stop dalam ATR: ruang untuk harga bergerak sebelum terkena stop.
- Sinus dan kosinus jam UTC serta penanda akhir pekan: waktu aktivitas, tanpa lompatan di tengah malam.

Regresi logistik L2 membatasi besarnya koefisien agar tidak terlalu mengikuti sampel kecil yang bising.
Skala fitur dipelajari hanya dari baris latih. Koefisien positif berarti kenaikan satu simpangan baku
fitur menaikkan taksiran peluang, bila fitur lain tetap. Bukan bukti sebab akibat atau jaminan keuntungan.
Ambang awal 0,5 memilih sinyal yang lebih mungkin untung daripada rugi, tanpa menimbang besar hasil.
Label memakai masa depan, tidak pernah menjadi fitur. Penilaian riil tetap melalui mesin backtest.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from .._common import batch_atr
from ..risk import RiskConfig, stop_fraction

META_DEFAULTS = {"threshold": 0.5, "min_labels": 100, "retrain_bars": 720, "max_label_bars": 168}


@dataclass
class MetaDiagnostics:
    """Hitungan sinyal, jumlah pelatihan, dan koefisien model terakhir pada skala baku."""

    primary: int
    passthrough: int = 0
    accepted: int = 0
    rejected: int = 0
    retrains: int = 0
    last_train_size: int = 0
    coefficients: dict[str, float] = field(default_factory=dict)


def _relative(values: pd.Series, day: pd.Series) -> pd.Series:
    """Bagi dengan rata-rata nama hari yang sama sebelum t. Gunakan nilai netral 1 bila belum ada acuan."""
    total = values.fillna(0).groupby(day).cumsum() - values.fillna(0)
    count = values.notna().groupby(day).cumsum() - values.notna().astype(int)
    return (values * count / total.where(total > 0)).fillna(1.0)


def _features(bars: pd.DataFrame, signals: pd.DataFrame) -> pd.DataFrame:
    """Hitung fitur sampai candle t, termasuk candle itu. Angka kosong saat pemanasan dibuat netral."""
    time = pd.to_datetime(bars["open_time"], unit="ms", utc=True)
    day = time.dt.day_of_week
    angle = 2 * np.pi * (time.dt.hour + time.dt.minute / 60) / 24
    side = signals["side"]
    close = bars["close"]
    span = bars["high"] - bars["low"]
    atr = batch_atr(bars, 14)
    return pd.DataFrame(
        {
            "side": side,
            "momentum": side * close.pct_change(24, fill_method=None),
            "close_position": side * (2 * (close - bars["low"]) / span.where(span > 0) - 1),
            "atr_relative": _relative(atr / close, day),
            "range_relative": _relative(span / close, day),
            "volume_relative": _relative(bars["volume"], day),
            "stop_atr": (close - signals["stop"]).abs() / atr.where(atr > 0),
            "hour_sin": np.sin(angle),
            "hour_cos": np.cos(angle),
            "weekend": day >= 5,
        }
    ).fillna(0.0)


def _positive_int(value: Any, name: str) -> int:
    """Tolak pecahan dan nol agar jadwal pelatihan dan waktu keluar tidak bergeser diam-diam."""
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)) or value < 1:
        raise ValueError(f"{name} harus bilangan bulat positif")
    return int(value)


def trade_labels(bars: pd.DataFrame, primary_signals: pd.DataFrame, max_label_bars: int) -> pd.DataFrame:
    """Nilai setiap sinyal TSMOM atau Donchian sendiri-sendiri, termasuk yang nantinya disaring.

    Masuk di buka t+1. Sinyal keluar berlaku pada buka berikutnya; batas waktu di buka t+1+max_label_bars.
    Stop diperiksa sejak candle masuk. Gap melewati stop setelah masuk memakai harga buka. Saat masuk,
    stop di sisi salah atau lebih dekat dari min_stop_fraction bawaan RiskConfig ditolak mesin risiko.
    Abaikan sinyal tersebut seperti hasil yang belum selesai.

    t1 = posisi candle hasil diketahui (-1 jika tidak ada), net = hasil per unit dalam mata uang kuotasi,
    label = 1 hanya jika net positif. Berbeda dari triple_barrier.meta_labels: kedua strategi ini tidak
    punya target harga, dan biaya serta slippage bawaan per sisi ikut dihitung. Tanpa funding, pembatasan
    modal, atau pembulatan ukuran. Batas waktu ini hanya untuk latihan, bukan perintah tutup posisi.
    """
    horizon = _positive_int(max_label_bars, "max_label_bars")
    if not bars.index.equals(primary_signals.index):
        raise ValueError("Indeks sinyal harus sama dengan indeks candle")
    cost = RiskConfig()
    opens, highs, lows = bars[["open", "high", "low"]].to_numpy(dtype=float).T
    sides = primary_signals["side"].to_numpy(dtype=int)
    stops = primary_signals["stop"].to_numpy(dtype=float)
    exits_long = primary_signals["exit_long"].to_numpy(dtype=bool)
    exits_short = primary_signals["exit_short"].to_numpy(dtype=bool)
    events = np.flatnonzero(sides)
    ends = np.full(len(events), -1, dtype=np.int64)
    net = np.full(len(events), np.nan)
    for i, t in enumerate(events):
        entry = int(t) + 1
        side, stop = sides[t], stops[t]
        if entry == len(bars) or side * (opens[entry] - stop) <= 0:
            continue
        # Toleransi batas sama dengan RiskEngine._evaluate_entry.
        if stop_fraction(opens[entry], stop) < cost.min_stop_fraction - 1e-12:
            continue
        exits, adverse = (exits_long, lows) if side == 1 else (exits_short, highs)
        deadline = entry + horizon
        for j in range(entry, min(deadline + 1, len(bars))):
            if j > entry and (exits[j - 1] or j == deadline):
                price = opens[j]
            elif side * (adverse[j] - stop) <= 0:
                price = opens[j] if side * (opens[j] - stop) <= 0 else stop
            else:
                continue
            entry_fill = opens[entry] * (1 + side * cost.slippage_rate)
            exit_fill = price * (1 - side * cost.slippage_rate)
            net[i] = side * (exit_fill - entry_fill) - cost.fee_rate * (entry_fill + exit_fill)
            ends[i] = j
            break
    return pd.DataFrame(
        {"t1": ends, "net": net, "label": np.where(ends >= 0, net > 0, np.nan)}, index=bars.index.take(events)
    )


def meta_filter(
    bars: pd.DataFrame, primary_signals: pd.DataFrame, params: Mapping[str, Any]
) -> tuple[pd.DataFrame, MetaDiagnostics]:
    """Saring hanya arah masuk. Setiap blok berawal di kelipatan retrain_bars dari candle pertama.

    Latih dari semua sinyal dasar dengan t1 sebelum blok, bukan hanya sinyal yang pernah diloloskan.
    Teruskan sinyal tanpa model sampai ada min_labels hasil dan kedua kelas terwakili. Karena latihan
    terus bertambah, riwayat tidak boleh dipotong dari depan. Diagnostik menghitung sinyal, bukan trade.
    """
    settings = {**META_DEFAULTS, **params}
    threshold = float(settings["threshold"])
    if not 0 <= threshold <= 1:
        raise ValueError("threshold harus antara 0 dan 1")
    minimum = _positive_int(settings["min_labels"], "min_labels")
    step = _positive_int(settings["retrain_bars"], "retrain_bars")
    labels = trade_labels(bars, primary_signals, settings["max_label_bars"])
    signals = primary_signals.copy()
    diag = MetaDiagnostics(primary=len(labels))
    if len(labels) < minimum:
        diag.passthrough = len(labels)
        return signals, diag
    sides = signals["side"].to_numpy(copy=True)
    events = np.flatnonzero(sides)
    features = _features(bars, signals).iloc[events]
    x = features.to_numpy(dtype=float)
    y = labels["label"].to_numpy()
    ends = labels["t1"].to_numpy()
    for t in range(0, len(bars), step):
        train = (ends >= 0) & (ends < t)
        block = (events >= t) & (events < t + step)
        if train.sum() < minimum or np.unique(y[train]).size < 2:
            diag.passthrough += int(block.sum())
            continue
        scaler = StandardScaler()
        model = LogisticRegression(solver="lbfgs", random_state=7)
        model.fit(scaler.fit_transform(x[train]), y[train])
        diag.retrains += 1
        diag.last_train_size = int(train.sum())
        diag.coefficients = dict(zip(features.columns, model.coef_[0].tolist(), strict=True))
        if block.any():
            keep = model.predict_proba(scaler.transform(x[block]))[:, 1] >= threshold
            sides[events[block][~keep]] = 0
            diag.accepted += int(keep.sum())
            diag.rejected += int((~keep).sum())
    signals["side"] = sides
    return signals, diag
