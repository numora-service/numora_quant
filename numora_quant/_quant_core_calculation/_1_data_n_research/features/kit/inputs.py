"""Angka yang bisa diubah pemilik di panel setting indikator, meniru `input.*` di Pine Script.

Di sini namanya `inputs` (jamak) karena `input` sudah dipakai Python. Tiap isian punya `key`; nilainya dibaca di
dalam skrip dengan `s.inputs["key"]`.
"""

from __future__ import annotations

import builtins
import math
from dataclasses import dataclass
from typing import Any

INT, FLOAT, BOOL = "int", "float", "bool"
MAX_LENGTH = 5000  # periode di atas ini butuh riwayat yang terlalu panjang untuk satu layar


class InputError(ValueError):
    """Isian setting tidak bisa dipakai. Pesannya ditampilkan apa adanya di layar."""


@dataclass(frozen=True)
class Input:
    """Satu isian di panel setting indikator."""

    key: str
    default: Any
    title: str
    kind: str
    minval: float = 1
    maxval: float = MAX_LENGTH
    tooltip: str = ""

    def parse(self, raw: Any) -> Any:
        """Ubah isi kotak isian (teks atau angka) menjadi nilai yang sah; di luar batas ditolak dengan pesan."""
        if self.kind == BOOL:
            if isinstance(raw, builtins.bool):
                return raw
            if isinstance(raw, str) and raw.strip().lower() in ("1", "true", "ya", "0", "false", "tidak", ""):
                return raw.strip().lower() in ("1", "true", "ya")
            raise InputError(f"{self.title}: pilih nyala atau mati.")
        if isinstance(raw, builtins.bool):
            raise InputError(f"{self.title}: isi dengan angka.")
        try:
            number = builtins.float(raw.strip().replace(",", ".")) if isinstance(raw, str) else builtins.float(raw)
        except (TypeError, ValueError, AttributeError):
            raise InputError(f"{self.title}: isi dengan angka.") from None
        if not math.isfinite(number):
            raise InputError(f"{self.title}: isi dengan angka.")
        if self.kind == INT and number != builtins.int(number):
            raise InputError(f"{self.title}: isi dengan bilangan bulat.")
        if not self.minval <= number <= self.maxval:
            raise InputError(f"{self.title}: isi antara {self.minval:g} dan {self.maxval:g}.")
        return builtins.int(number) if self.kind == INT else number


def _key(key: Any) -> str:
    if not isinstance(key, str) or not key.isidentifier():
        raise InputError(f"key isian harus teks tanpa spasi (mis. 'period'), dapat {key!r}.")
    return key


def _bounds(default: Any, minval: Any, maxval: Any, title: str) -> None:
    for name, value in (("defval", default), ("minval", minval), ("maxval", maxval)):
        if isinstance(value, builtins.bool) or not isinstance(value, (builtins.int, builtins.float)):
            raise InputError(f"{title}: {name} harus angka, dapat {value!r}.")
    if not minval <= default <= maxval:
        raise InputError(f"{title}: defval {default:g} di luar batas {minval:g} sampai {maxval:g}.")


def int(  # noqa: A001  (nama mengikuti Pine: input.int)
    key: str,
    defval: builtins.int,
    title: str = "",
    *,
    minval: builtins.int = 1,
    maxval: builtins.int = MAX_LENGTH,
    tooltip: str = "",
) -> Input:
    """Isian bilangan bulat, mis. periode.

    Pine: `input.int(defval, title, minval, maxval, tooltip)`

    Args:
        key: Nama untuk membaca nilainya di skrip: `s.inputs["key"]`.
        defval: Nilai bawaan.
        title: Nama di panel setting. Kosong = sama dengan `key`.
        minval: Batas bawah (termasuk), bawaan 1.
        maxval: Batas atas (termasuk), bawaan 5000.
        tooltip: Satu kalimat: apa arti angka ini dan apa akibat mengubahnya.

    Returns:
        Satu `Input` untuk dimasukkan ke `inputs=(...)` pada `@indicator`.

    Contoh:
        periode = inputs.int("period", 20, "Periode", minval=2, tooltip="Jumlah candle yang dihitung.")

    Catatan:
        - Isian di luar batas ditolak dengan pesan di layar, tidak dibulatkan diam-diam.
    """
    label = title or _key(key)
    _bounds(defval, minval, maxval, label)
    if any(not isinstance(value, builtins.int) for value in (defval, minval, maxval)):
        raise InputError(f"{label}: inputs.int hanya menerima bilangan bulat. Untuk desimal pakai inputs.float.")
    return Input(_key(key), defval, label, INT, minval, maxval, tooltip)


def float(  # noqa: A001  (nama mengikuti Pine: input.float)
    key: str,
    defval: builtins.float,
    title: str = "",
    *,
    minval: builtins.float = 0.0,
    maxval: builtins.float = 1_000_000.0,
    tooltip: str = "",
) -> Input:
    """Isian angka desimal, mis. pengali simpangan baku.

    Pine: `input.float(defval, title, minval, maxval, tooltip)`

    Args:
        key: Nama untuk membaca nilainya di skrip: `s.inputs["key"]`.
        defval: Nilai bawaan.
        title: Nama di panel setting. Kosong = sama dengan `key`.
        minval: Batas bawah (termasuk), bawaan 0.
        maxval: Batas atas (termasuk), bawaan 1.000.000.
        tooltip: Satu kalimat penjelasan.

    Returns:
        Satu `Input` untuk dimasukkan ke `inputs=(...)` pada `@indicator`.

    Contoh:
        pengali = inputs.float("mult", 2.0, "Pengali", minval=0.1, maxval=10)

    Catatan:
        - Di kotak isian, koma desimal (2,5) dan titik desimal (2.5) sama-sama diterima.
    """
    label = title or _key(key)
    _bounds(defval, minval, maxval, label)
    return Input(_key(key), builtins.float(defval), label, FLOAT, minval, maxval, tooltip)


def bool(key: str, defval: builtins.bool, title: str = "", *, tooltip: str = "") -> Input:  # noqa: A001
    """Saklar nyala atau mati.

    Pine: `input.bool(defval, title, tooltip)`

    Args:
        key: Nama untuk membaca nilainya di skrip: `s.inputs["key"]`.
        defval: True (nyala) atau False (mati).
        title: Nama di panel setting. Kosong = sama dengan `key`.
        tooltip: Satu kalimat penjelasan.

    Returns:
        Satu `Input` untuk dimasukkan ke `inputs=(...)` pada `@indicator`.

    Contoh:
        tampil_label = inputs.bool("labels", True, "Tampilkan label")
    """
    label = title or _key(key)
    if not isinstance(defval, builtins.bool):
        raise InputError(f"{label}: defval saklar harus True atau False, dapat {defval!r}.")
    return Input(_key(key), defval, label, BOOL, 0, 1, tooltip)


__all__ = ["BOOL", "FLOAT", "INT", "MAX_LENGTH", "Input", "InputError", "bool", "float", "int"]
