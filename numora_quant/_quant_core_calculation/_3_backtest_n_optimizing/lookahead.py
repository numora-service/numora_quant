"""Uji "tidak memakai masa depan" untuk strategi.

Caranya: tabel sinyal dihitung dua kali, sekali dari seluruh candle dan sekali dari candle yang dipotong di
titik k. Bila strategi jujur, sinyal sampai titik k harus sama persis di keduanya, karena candle sesudah k
belum ada saat keputusan diambil. Bila berbeda, strategi itu mengintip masa depan.

Uji ini bisa menangkap pengintipan, tetapi lulus uji bukan bukti mutlak: hanya titik potong yang dicoba yang
terperiksa.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .._2_strategy.strategies.base import SIGNAL_COLUMNS, SignalFunction, validate_signals


@dataclass(frozen=True)
class LookaheadReport:
    """Hasil uji.

    Attributes:
        ok: True = tidak ditemukan perbedaan.
        cuts: Titik potong yang dicoba (jumlah candle yang dipertahankan).
        first_mismatch: Penjelasan perbedaan pertama; kosong bila `ok`.
    """

    ok: bool
    cuts: tuple[int, ...]
    first_mismatch: str = ""


def _differs(full: pd.Series, part: pd.Series, rtol: float) -> np.ndarray:
    a, b = full.to_numpy(), part.to_numpy()
    if a.dtype == bool or b.dtype == bool:
        return np.asarray(a != b)
    x, y = a.astype(float), b.astype(float)
    both_nan = np.isnan(x) & np.isnan(y)
    return np.asarray(~(np.isclose(x, y, rtol=rtol, atol=0.0) | both_nan))


def check_no_lookahead(
    function: SignalFunction,
    bars: pd.DataFrame,
    params: dict,
    *,
    n_cuts: int = 6,
    seed: int = 0,
    rtol: float = 1e-9,
) -> LookaheadReport:
    """Bandingkan sinyal dari data penuh dengan sinyal dari data terpotong di beberapa titik acak.

    Titik potong diambil dari paruh kedua data supaya indikator sudah terisi. `seed` membuat ujinya berulang.
    """
    n = len(bars)
    if n < 4:
        return LookaheadReport(ok=True, cuts=())
    full = validate_signals(function(bars, params), bars)
    rng = np.random.default_rng(seed)
    low = max(2, n // 2)
    picks = sorted({int(v) for v in rng.integers(low, n, size=n_cuts)} | {n - 1})
    for cut in picks:
        head = bars.iloc[:cut]
        part = validate_signals(function(head, params), head)
        for column in SIGNAL_COLUMNS:
            diff = _differs(full[column].iloc[:cut], part[column], rtol)
            if diff.any():
                row = int(np.argmax(diff))
                detail = (
                    f"Kolom '{column}' di candle ke-{row} berubah saat data dipotong di {cut} candle: "
                    f"{part[column].iloc[row]!r} (terpotong) vs {full[column].iloc[row]!r} (penuh)."
                )
                return LookaheadReport(ok=False, cuts=tuple(picks), first_mismatch=detail)
    return LookaheadReport(ok=True, cuts=tuple(picks))
