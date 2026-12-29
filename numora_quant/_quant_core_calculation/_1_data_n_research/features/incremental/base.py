"""Kerangka indikator inkremental: dihitung candle demi candle, hasilnya sama dengan mode batch.

Mode batch menghitung satu DataFrame sekaligus (dipakai riset dan backtest). Mode inkremental menerima
satu candle tutup lalu memperbarui nilainya (dipakai live engine). Keduanya wajib memberi angka yang sama;
itu dijaga oleh uji paritas di `parity.py`.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from .bar import Bar

Value = float | bool
BatchFn = Callable[..., pd.DataFrame]

# Batas selisih uji paritas: dua nilai dianggap sama bila |a - b| <= atol + rtol * max(|a|, |b|).
DEFAULT_RTOL = 1e-9
DEFAULT_ATOL = 1e-9


class Window:
    """Jendela geser berisi N nilai terakhir. NaN ikut disimpan tetapi tidak ikut dihitung (seperti pandas)."""

    def __init__(self, size: int) -> None:
        if size < 1:
            raise ValueError("Ukuran jendela minimal 1.")
        self.size = size
        self.values: deque[float] = deque(maxlen=size)

    def push(self, value: float) -> None:
        self.values.append(float(value))

    def valid(self) -> np.ndarray:
        """Nilai di jendela yang bukan NaN."""
        data = np.fromiter(self.values, dtype="float64", count=len(self.values))
        return data[~np.isnan(data)]

    def dump(self) -> list[float]:
        return list(self.values)

    def load(self, values: list[float]) -> None:
        self.values = deque((float(v) for v in values), maxlen=self.size)


def mean_std(data: np.ndarray, min_periods: int) -> tuple[float, float]:
    """Rata-rata dan simpangan baku sampel (ddof=1) dari isi jendela.

    Mengembalikan NaN bila jumlah nilai kurang dari `min_periods`. Nilai yang semuanya sama memberi
    simpangan baku tepat 0, supaya pembagian sesudahnya tidak memakai angka pembulatan.
    """
    count = len(data)
    if count < min_periods or count == 0:
        return math.nan, math.nan
    low, high = float(data.min()), float(data.max())
    if low == high:
        return low, (0.0 if count > 1 else math.nan)
    mean = math.fsum(data) / count
    if count < 2:
        return mean, math.nan
    variance = math.fsum((data - mean) ** 2) / (count - 1)
    return mean, math.sqrt(variance)


class IncrementalIndicator(ABC):
    """Satu indikator yang diperbarui per candle tutup.

    Turunan mengisi `name`, `STATE` (nama atribut yang menyimpan keadaan), `columns`, dan `update`.
    Keadaan hanya boleh berupa angka, `None`, list, atau `Window`, supaya bisa disimpan sebagai JSON.
    """

    name: ClassVar[str] = ""
    STATE: ClassVar[tuple[str, ...]] = ()

    def __init__(self, **params: Any) -> None:
        self.params: dict[str, Any] = params

    @property
    @abstractmethod
    def columns(self) -> tuple[str, ...]:
        """Nama kolom keluaran, sama dengan nama kolom mode batch."""

    @property
    def warmup(self) -> int:
        """Jumlah candle pemanasan sebelum keluaran layak dipakai (lihat docstring tiap indikator)."""
        return 0

    @abstractmethod
    def update(self, bar: Bar) -> dict[str, Value]:
        """Terima satu candle tutup, perbarui keadaan, dan kembalikan nilai tiap kolom untuk candle itu."""

    def state_dict(self) -> dict[str, Any]:
        """Keadaan saat ini dalam bentuk yang bisa disimpan sebagai JSON."""
        state: dict[str, Any] = {}
        for field in self.STATE:
            value = getattr(self, field)
            state[field] = value.dump() if isinstance(value, Window) else value
        return {"name": self.name, "params": _plain(self.params), "state": state}

    def load_state_dict(self, payload: dict[str, Any]) -> None:
        """Pulihkan keadaan dari `state_dict`. Menolak keadaan milik indikator atau parameter lain."""
        if payload.get("name") != self.name:
            raise ValueError(f"Keadaan ini milik '{payload.get('name')}', bukan '{self.name}'.")
        if _plain(payload.get("params")) != _plain(self.params):
            raise ValueError(f"Parameter '{self.name}' berbeda dengan parameter saat keadaan disimpan.")
        saved = payload["state"]
        for field in self.STATE:
            current = getattr(self, field)
            if isinstance(current, Window):
                current.load(saved[field])
            else:
                setattr(self, field, saved[field])


def _plain(value: Any) -> Any:
    """Samakan bentuk parameter sebelum dan sesudah lewat JSON (tuple menjadi list)."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


# ------------------------------------------------------------------- registry
@dataclass(frozen=True)
class IncrementalSpec:
    """Pasangan satu indikator: class inkremental dan fungsi batch pembandingnya."""

    name: str
    factory: type[IncrementalIndicator]
    batch: BatchFn
    description: str
    purpose: str
    rtol: float = DEFAULT_RTOL
    atol: float = DEFAULT_ATOL


INCREMENTAL_REGISTRY: dict[str, IncrementalSpec] = {}


def register_incremental(
    name: str,
    *,
    batch: BatchFn,
    description: str,
    purpose: str,
    rtol: float = DEFAULT_RTOL,
    atol: float = DEFAULT_ATOL,
) -> Callable[[type[IncrementalIndicator]], type[IncrementalIndicator]]:
    """Daftarkan class indikator inkremental bersama fungsi batch pembandingnya.

    Args:
        batch: `f(df, **params) -> df` yang menulis kolom bernama sama. Dipakai uji paritas.
        description: Apa yang dihitung.
        purpose: Kegunaannya, dalam bahasa sehari-hari.
        rtol, atol: Batas selisih uji paritas. Longgarkan hanya dengan alasan yang ditulis di samping angkanya.
    """

    def decorator(cls: type[IncrementalIndicator]) -> type[IncrementalIndicator]:
        if name in INCREMENTAL_REGISTRY:
            raise ValueError(f"Indikator inkremental '{name}' sudah terdaftar.")
        cls.name = name
        INCREMENTAL_REGISTRY[name] = IncrementalSpec(name, cls, batch, description, purpose, rtol, atol)
        return cls

    return decorator


def get_incremental(name: str) -> IncrementalSpec:
    try:
        return INCREMENTAL_REGISTRY[name]
    except KeyError:
        known = ", ".join(sorted(INCREMENTAL_REGISTRY))
        raise KeyError(f"Indikator inkremental '{name}' tidak dikenal. Yang ada: {known}.") from None


def make_indicator(name: str, **params: Any) -> IncrementalIndicator:
    """Buat indikator inkremental dari namanya, mis. `make_indicator("atr", period=14)`."""
    return get_incremental(name).factory(**params)


def incremental_catalog() -> list[dict[str, Any]]:
    """Daftar indikator inkremental beserta kolom bawaan, pemanasan, dan kegunaannya."""
    rows = []
    for spec in sorted(INCREMENTAL_REGISTRY.values(), key=lambda s: s.name):
        indicator = spec.factory()
        rows.append(
            {
                "name": spec.name,
                "columns": list(indicator.columns),
                "params": _plain(indicator.params),
                "warmup": indicator.warmup,
                "description": spec.description,
                "purpose": spec.purpose,
                "parity_rtol": spec.rtol,
                "parity_atol": spec.atol,
            }
        )
    return rows


__all__ = [
    "DEFAULT_ATOL",
    "DEFAULT_RTOL",
    "INCREMENTAL_REGISTRY",
    "BatchFn",
    "IncrementalIndicator",
    "IncrementalSpec",
    "Value",
    "Window",
    "get_incremental",
    "incremental_catalog",
    "make_indicator",
    "mean_std",
    "register_incremental",
]
