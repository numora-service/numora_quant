"""Warna untuk plot dan gambar, meniru `color.*` di Pine Script.

Warna adalah teks biasa (`"#2962FF"` atau `"rgba(41,98,255,0.5)"`), jadi boleh juga ditulis langsung.
"""

from __future__ import annotations

import re
from typing import Any

import numpy as np
import pandas as pd

aqua = "#00BCD4"
black = "#363A45"
blue = "#2962FF"
fuchsia = "#E040FB"
gray = "#787B86"
green = "#4CAF50"
lime = "#00E676"
maroon = "#880E4F"
navy = "#311B92"
olive = "#808000"
orange = "#FF9800"
purple = "#9C27B0"
red = "#F23645"
silver = "#B2B5BE"
teal = "#089981"
white = "#FFFFFF"
yellow = "#FDD835"

_HEX = re.compile(r"^#([0-9a-fA-F]{6})$")
_RGBA = re.compile(r"^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*(?:,\s*([0-9.]+)\s*)?\)$")


class ColorError(ValueError):
    """Teks warna tidak bisa dibaca. Pesannya menyebut bentuk yang diterima."""


def _channels(value: str) -> tuple[int, int, int]:
    if not isinstance(value, str):
        raise ColorError(f"Warna harus teks seperti '#2962FF' atau color.blue, dapat {value!r}.")
    match = _HEX.match(value.strip())
    if match:
        digits = match.group(1)
        return int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16)
    match = _RGBA.match(value.strip())
    if match:
        red_, green_, blue_ = (int(match.group(index)) for index in (1, 2, 3))
        if max(red_, green_, blue_) <= 255:
            return red_, green_, blue_
    raise ColorError(f"Warna '{value}' tidak dikenal. Pakai '#RRGGBB', 'rgba(r,g,b,a)', atau color.<nama>.")


def rgb(red_: int, green_: int, blue_: int, transp: float = 0) -> str:
    """Warna dari angka merah, hijau, biru (0 sampai 255) dan tingkat tembus pandang.

    Pine: `color.rgb(red, green, blue, transp)`

    Args:
        red_: Merah, 0 sampai 255.
        green_: Hijau, 0 sampai 255.
        blue_: Biru, 0 sampai 255.
        transp: Tembus pandang 0 (pekat) sampai 100 (tidak terlihat), sama dengan Pine.

    Returns:
        Teks warna `"rgba(r,g,b,a)"`.

    Contoh:
        jingga_pudar = color.rgb(255, 152, 0, 70)
    """
    for name, value in (("merah", red_), ("hijau", green_), ("biru", blue_)):
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 255:
            raise ColorError(f"Angka {name} diisi bilangan bulat 0 sampai 255, dapat {value!r}.")
    if isinstance(transp, bool) or not isinstance(transp, (int, float)) or not 0 <= transp <= 100:
        raise ColorError(f"transp diisi 0 (pekat) sampai 100 (tidak terlihat), dapat {transp!r}.")
    return f"rgba({red_},{green_},{blue_},{round(1.0 - transp / 100.0, 3):g})"


def new(color: str, transp: float) -> str:
    """Warna yang sama dengan tingkat tembus pandang baru.

    Pine: `color.new(color, transp)`

    Args:
        color: Warna asal, mis. `color.blue` atau `"#2962FF"`.
        transp: Tembus pandang 0 (pekat) sampai 100 (tidak terlihat), sama dengan Pine.

    Returns:
        Teks warna `"rgba(r,g,b,a)"`.

    Contoh:
        latar = color.new(color.blue, 85)   # biru yang hampir tembus pandang, cocok untuk isi kotak

    Catatan:
        - Untuk isi kotak, `fill`, dan `bgcolor` pakai transp 80 sampai 95 supaya candle di belakangnya tetap
          terbaca.
    """
    return rgb(*_channels(color), transp)


def where(condition: Any, yes: str, no: str | None = None) -> pd.Series:
    """Warna per candle: `yes` di candle yang syaratnya benar, `no` di candle lainnya.

    Pine: `condition ? color1 : color2`

    Args:
        condition: Deret benar/salah sepanjang tabel candle.
        yes: Warna saat syarat benar.
        no: Warna saat syarat salah. Kosong (`None`) = tidak digambar di candle itu, sama dengan `na` di Pine.

    Returns:
        Deret warna per candle. Bisa diisi ke `color=` pada `s.plot`, `s.plotshape`, `s.fill`, dan ke
        `s.bgcolor`.

    Contoh:
        warna = color.where(df["close"] >= df["open"], color.teal, color.red)
        latar = color.where(df["volume"] > 1000, color.new(color.orange, 85))   # hanya candle bervolume besar
    """
    check(yes)
    if no is not None:
        check(no)
    flags = as_flags(condition)
    out = pd.Series([no] * len(flags), index=flags.index, dtype="object")
    out[flags.to_numpy()] = yes
    return out


def as_flags(condition: Any) -> pd.Series:
    """Deret benar/salah dari `condition`. Nilai kosong (NaN) dihitung salah."""
    flags = condition if isinstance(condition, pd.Series) else pd.Series(np.asarray(condition))
    if flags.dtype == bool:
        return flags
    return flags.notna() & flags.astype("object").map(bool).astype(bool)


def check(value: str) -> str:
    """Kembalikan `value` bila bisa dibaca sebagai warna; selain itu `ColorError`."""
    _channels(value)
    return value.strip()


NAMES = (
    "aqua",
    "black",
    "blue",
    "fuchsia",
    "gray",
    "green",
    "lime",
    "maroon",
    "navy",
    "olive",
    "orange",
    "purple",
    "red",
    "silver",
    "teal",
    "white",
    "yellow",
)

__all__ = ["NAMES", "ColorError", "check", "new", "rgb", "where", *NAMES]
