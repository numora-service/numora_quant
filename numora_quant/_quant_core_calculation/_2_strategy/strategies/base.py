"""Kontrak strategi: strategi adalah fungsi murni dari candle ke tabel sinyal.

Tabel sinyal punya satu baris per candle, dengan indeks yang sama dengan tabel candle. Baris t berisi keputusan
yang diambil saat candle t TUTUP, memakai data sampai candle t saja. Backtest (M4) dan live engine (M6)
mengeksekusinya paling cepat di harga buka candle t+1.

Kolom:

- `side`: 1 = buka LONG, -1 = buka SHORT, 0 = tidak ada sinyal masuk.
- `stop`: harga stop loss untuk sinyal masuk itu. Wajib ada saat `side` bukan 0.
- `take_profit`: harga ambil untung; boleh kosong (NaN).
- `exit_long`, `exit_short`: True = tutup posisi LONG atau SHORT yang sedang terbuka.

Strategi tidak menentukan ukuran posisi. Ukuran ditentukan `RiskEngine` (M3).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

SIGNAL_COLUMNS = ("side", "stop", "take_profit", "exit_long", "exit_short")
BAR_COLUMNS = ("open_time", "open", "high", "low", "close", "volume")

SignalFunction = Callable[[pd.DataFrame, Mapping[str, Any]], pd.DataFrame]
HistoryFunction = Callable[[Mapping[str, Any]], int]
PlotFunction = Callable[[pd.DataFrame, Mapping[str, Any]], Mapping[str, pd.Series]]


class SignalError(ValueError):
    """Tabel sinyal tidak mengikuti kontrak."""


def empty_signals(index: pd.Index) -> pd.DataFrame:
    """Tabel sinyal kosong (tidak ada sinyal sama sekali) untuk indeks candle `index`."""
    return pd.DataFrame(
        {
            "side": np.zeros(len(index), dtype="int8"),
            "stop": np.full(len(index), np.nan),
            "take_profit": np.full(len(index), np.nan),
            "exit_long": np.zeros(len(index), dtype=bool),
            "exit_short": np.zeros(len(index), dtype=bool),
        },
        index=index,
    )


def validate_signals(signals: pd.DataFrame, bars: pd.DataFrame) -> pd.DataFrame:
    """Periksa tabel sinyal terhadap kontrak, lalu kembalikan salinan dengan tipe kolom yang seragam.

    Kolom `take_profit`, `exit_long`, dan `exit_short` boleh tidak ada (dianggap kosong). Sinyal masuk tanpa
    stop yang sah ditolak di sini, sebelum sampai ke backtest.
    """
    if len(signals) != len(bars):
        raise SignalError(f"Jumlah baris sinyal ({len(signals)}) berbeda dari jumlah candle ({len(bars)}).")
    if not signals.index.equals(bars.index):
        raise SignalError("Indeks tabel sinyal harus sama dengan indeks tabel candle.")
    for column in ("side", "stop"):
        if column not in signals.columns:
            raise SignalError(f"Kolom wajib '{column}' tidak ada di tabel sinyal.")
    out = empty_signals(bars.index)
    side = pd.to_numeric(signals["side"], errors="coerce")
    if side.isna().any() or not side.isin([-1, 0, 1]).all():
        raise SignalError("Kolom 'side' hanya boleh berisi -1, 0, atau 1.")
    out["side"] = side.astype("int8")
    out["stop"] = pd.to_numeric(signals["stop"], errors="coerce").astype(float)
    if "take_profit" in signals.columns:
        out["take_profit"] = pd.to_numeric(signals["take_profit"], errors="coerce").astype(float)
    for column in ("exit_long", "exit_short"):
        if column in signals.columns:
            out[column] = signals[column].fillna(False).astype(bool)
    entries = out["side"] != 0
    stops = out.loc[entries, "stop"]
    if (~np.isfinite(stops) | (stops <= 0)).any():
        raise SignalError("Setiap sinyal masuk wajib punya 'stop' berupa harga positif.")
    return out


@dataclass(frozen=True)
class StrategySpec:
    """Satu strategi terdaftar.

    Args:
        name: Nama unik.
        function: Fungsi `(bars, params) -> tabel sinyal`.
        defaults: Parameter bawaan.
        description: Penjelasan singkat untuk pemilik: apa idenya.
        note: Batasan atau peringatan.
        min_history: Fungsi `(params) -> jumlah candle` paling sedikit yang harus dilihat strategi supaya
            sinyal baris terakhir sama dengan sinyal pada riwayat penuh. Kosong = tidak ada syarat. Dipakai
            engine live, yang hanya menyimpan sejumlah candle terakhir.
        plots: Fungsi `(bars, params) -> {nama garis: deret harga}` untuk chart simulasi (sub-tab Simulasi di
            halaman Strategy): garis yang dibandingkan strategi dengan harga, mis. batas channel. Hanya untuk
            ditampilkan; backtest dan engine live tidak pernah memanggilnya. Kosong = strategi tidak punya
            garis di panel harga.
    """

    name: str
    function: SignalFunction
    defaults: Mapping[str, Any] = field(default_factory=dict)
    description: str = ""
    note: str = ""
    min_history: HistoryFunction | None = None
    plots: PlotFunction | None = None

    def chart_lines(self, bars: pd.DataFrame, overrides: Mapping[str, Any] | None = None) -> dict[str, pd.Series]:
        """Garis strategi untuk chart simulasi. Kosong bila strategi tidak mendaftarkan `plots`.

        Tiap deret harus sepanjang `bars` dengan indeks yang sama, supaya garis jatuh di candle yang benar.
        """
        if self.plots is None:
            return {}
        lines = {str(name): series for name, series in self.plots(bars, self.params(overrides)).items()}
        for name, series in lines.items():
            if len(series) != len(bars) or not series.index.equals(bars.index):
                raise SignalError(f"Garis '{name}' strategi '{self.name}' tidak sepanjang tabel candle.")
        return lines

    def history_needed(self, overrides: Mapping[str, Any] | None = None) -> int:
        """Jumlah candle paling sedikit yang dibutuhkan strategi dengan parameter ini. 0 = tidak ada syarat."""
        if self.min_history is None:
            return 0
        return int(self.min_history(self.params(overrides)))

    def params(self, overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Parameter bawaan ditimpa `overrides`. Nama yang tidak dikenal ditolak (menangkap salah ketik)."""
        merged = dict(self.defaults)
        for key, value in (overrides or {}).items():
            if key not in merged:
                known = ", ".join(sorted(merged)) or "(tidak ada)"
                raise KeyError(f"Parameter '{key}' tidak dikenal strategi '{self.name}'. Yang dikenal: {known}")
            merged[key] = value
        return merged

    def signals(self, bars: pd.DataFrame, overrides: Mapping[str, Any] | None = None) -> pd.DataFrame:
        """Hitung tabel sinyal yang sudah divalidasi."""
        return validate_signals(self.function(bars, self.params(overrides)), bars)


STRATEGY_REGISTRY: dict[str, StrategySpec] = {}


def register_strategy(spec: StrategySpec) -> StrategySpec:
    """Daftarkan strategi. Nama ganda ditolak."""
    if spec.name in STRATEGY_REGISTRY:
        raise ValueError(f"Strategi '{spec.name}' sudah terdaftar.")
    STRATEGY_REGISTRY[spec.name] = spec
    return spec


def get_strategy(name: str) -> StrategySpec:
    """Ambil strategi terdaftar berdasarkan nama."""
    if name not in STRATEGY_REGISTRY:
        known = ", ".join(sorted(STRATEGY_REGISTRY)) or "(belum ada)"
        raise KeyError(f"Strategi '{name}' tidak terdaftar. Yang ada: {known}")
    return STRATEGY_REGISTRY[name]
