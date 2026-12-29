"""Uji paritas: mode batch dan mode inkremental harus memberi angka yang sama.

Kalau keduanya berbeda, hasil backtest (batch) tidak mewakili apa yang dilihat live engine (inkremental).
Karena mode inkremental secara konstruksi tidak bisa melihat candle berikutnya, paritas juga menjadi bukti
bahwa mode batch tidak memakai masa depan.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from .bar import bars_from_frame
from .base import DEFAULT_ATOL, DEFAULT_RTOL, get_incremental, make_indicator


@dataclass
class ColumnParity:
    """Selisih satu kolom antara batch dan inkremental."""

    column: str
    max_abs_diff: float = 0.0
    max_rel_diff: float = 0.0
    nan_mismatch: int = 0
    mismatches: int = 0
    first_mismatch: int | None = None

    @property
    def ok(self) -> bool:
        return self.nan_mismatch == 0 and self.mismatches == 0


@dataclass
class ParityReport:
    """Hasil satu uji paritas."""

    name: str
    rows: int
    params: dict[str, Any] = field(default_factory=dict)
    columns: list[ColumnParity] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(column.ok for column in self.columns)

    @property
    def max_rel_diff(self) -> float:
        return max((column.max_rel_diff for column in self.columns), default=0.0)

    def summary(self) -> str:
        if self.ok:
            return f"{self.name}: sama pada {self.rows} baris (selisih relatif terbesar {self.max_rel_diff:.2e})"
        bad = [c for c in self.columns if not c.ok]
        detail = "; ".join(
            f"{c.column}: {c.mismatches} beda nilai, {c.nan_mismatch} beda kosong, mulai baris {c.first_mismatch}"
            for c in bad
        )
        return f"{self.name}: TIDAK sama pada {self.rows} baris ({detail})"


def to_numeric(series: pd.Series) -> np.ndarray:
    """Samakan tipe kolom untuk dibandingkan: boolean jadi 0/1, pd.NA dan None jadi NaN."""
    if series.dtype == bool:
        return series.to_numpy(dtype="float64")
    return pd.to_numeric(series.astype(object).where(series.notna(), np.nan), errors="coerce").to_numpy(dtype="float64")


def compare_column(
    column: str, expected: pd.Series, actual: pd.Series, *, rtol: float = DEFAULT_RTOL, atol: float = DEFAULT_ATOL
) -> ColumnParity:
    """Bandingkan dua kolom. Dua nilai dianggap sama bila selisihnya <= atol + rtol * nilai terbesar."""
    a, b = to_numeric(expected), to_numeric(actual)
    result = ColumnParity(column)
    if len(a) != len(b):
        result.mismatches = abs(len(a) - len(b))
        result.first_mismatch = min(len(a), len(b))
        return result
    nan_a, nan_b = np.isnan(a), np.isnan(b)
    nan_diff = nan_a != nan_b
    both = ~nan_a & ~nan_b
    diff = np.zeros(len(a))
    diff[both] = np.abs(a[both] - b[both])
    scale = np.zeros(len(a))
    scale[both] = np.maximum(np.abs(a[both]), np.abs(b[both]))
    bad = both & (diff > atol + rtol * scale)
    result.nan_mismatch = int(nan_diff.sum())
    result.mismatches = int(bad.sum())
    if both.any():
        result.max_abs_diff = float(diff[both].max())
        relative = np.divide(diff, scale, out=np.zeros(len(a)), where=scale > 0)
        result.max_rel_diff = float(relative[both].max())
    wrong = np.flatnonzero(nan_diff | bad)
    result.first_mismatch = int(wrong[0]) if len(wrong) else None
    return result


def batch_frame(name: str, df: pd.DataFrame, params: dict[str, Any] | None = None) -> pd.DataFrame:
    """Jalankan mode batch satu indikator dan kembalikan kolom keluarannya saja."""
    spec = get_incremental(name)
    columns = list(spec.factory(**(params or {})).columns)
    return spec.batch(df, **(params or {}))[columns]


def incremental_frame(
    name: str, df: pd.DataFrame, params: dict[str, Any] | None = None, *, resume_at: int | None = None
) -> pd.DataFrame:
    """Jalankan mode inkremental candle demi candle.

    `resume_at`: pada baris itu keadaan disimpan sebagai JSON, lalu dipulihkan ke indikator baru yang
    meneruskan sisanya. Dipakai untuk menguji simpan dan pulih keadaan.
    """
    indicator = make_indicator(name, **(params or {}))
    columns = list(indicator.columns)
    rows: dict[str, list[Any]] = {column: [] for column in columns}
    for position, bar in enumerate(bars_from_frame(df)):
        if resume_at is not None and position == resume_at:
            saved = json.loads(json.dumps(indicator.state_dict()))
            indicator = make_indicator(name, **(params or {}))
            indicator.load_state_dict(saved)
        values = indicator.update(bar)
        for column in columns:
            rows[column].append(values[column])
    return pd.DataFrame(rows, index=df.index, columns=columns)


def _compare(
    name: str, params: dict[str, Any] | None, expected: pd.DataFrame, actual: pd.DataFrame, **tol: float
) -> ParityReport:
    report = ParityReport(name, len(expected), dict(params or {}))
    for column in expected.columns:
        report.columns.append(compare_column(column, expected[column], actual[column], **tol))
    return report


def _tolerance(name: str, rtol: float | None, atol: float | None) -> dict[str, float]:
    spec = get_incremental(name)
    return {"rtol": spec.rtol if rtol is None else rtol, "atol": spec.atol if atol is None else atol}


def check_parity(
    name: str,
    df: pd.DataFrame,
    params: dict[str, Any] | None = None,
    *,
    rtol: float | None = None,
    atol: float | None = None,
) -> ParityReport:
    """Bandingkan mode batch dan mode inkremental satu indikator pada data yang sama.

    Batas selisih bawaan diambil dari pendaftaran indikatornya (`register_incremental(rtol=, atol=)`).
    """
    expected, actual = batch_frame(name, df, params), incremental_frame(name, df, params)
    return _compare(name, params, expected, actual, **_tolerance(name, rtol, atol))


def check_resume(
    name: str,
    df: pd.DataFrame,
    resume_at: int,
    params: dict[str, Any] | None = None,
    *,
    rtol: float = 0.0,
    atol: float = 0.0,
) -> ParityReport:
    """Jalan terputus (simpan keadaan, pulihkan, lanjut) harus sama persis dengan jalan tanpa putus."""
    straight = incremental_frame(name, df, params)
    resumed = incremental_frame(name, df, params, resume_at=resume_at)
    return _compare(name, params, straight, resumed, rtol=rtol, atol=atol)


def check_causality(
    name: str,
    df: pd.DataFrame,
    cut: int,
    params: dict[str, Any] | None = None,
    *,
    rtol: float | None = None,
    atol: float | None = None,
) -> ParityReport:
    """Mode batch pada `cut` baris pertama harus sama dengan `cut` baris pertama dari batch seluruh data.

    Bila berbeda, nilai pada suatu baris ikut ditentukan oleh baris sesudahnya (melihat masa depan).
    """
    full = batch_frame(name, df, params).iloc[:cut]
    head = batch_frame(name, df.iloc[:cut], params)
    return _compare(name, params, full, head, **_tolerance(name, rtol, atol))


__all__ = [
    "DEFAULT_ATOL",
    "DEFAULT_RTOL",
    "ColumnParity",
    "ParityReport",
    "batch_frame",
    "check_causality",
    "check_parity",
    "check_resume",
    "compare_column",
    "incremental_frame",
]
