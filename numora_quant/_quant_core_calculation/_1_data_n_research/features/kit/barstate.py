"""Keadaan candle untuk indikator, meniru `barstate.*` di Pine Script.

Pine menjalankan skrip candle demi candle, jadi `barstate.islast` di sana adalah satu nilai. Di sini indikator
menghitung satu tabel sekaligus, jadi tiap fungsi mengembalikan deret benar/salah sepanjang tabel: True di
candle yang memenuhi.

Candle di candle store selalu sudah tutup. Hanya chart live yang punya candle berjalan; untuk itu isi `now_ms`.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from . import timeframe as _timeframe
from ._time import MINUTE_MS


def _mask(df: pd.DataFrame, positions: Any) -> pd.Series:
    flags = np.zeros(len(df), dtype=bool)
    flags[positions] = True
    return pd.Series(flags, index=df.index)


def isfirst(df: pd.DataFrame) -> pd.Series:
    """True hanya di candle pertama tabel.

    Pine: `barstate.isfirst`

    Args:
        df: Tabel candle.

    Returns:
        Deret benar/salah.

    Contoh:
        awal = barstate.isfirst(df)

    Catatan:
        - "Candle pertama" adalah candle pertama yang dimuat, bukan candle pertama sejarah pasar. Di chart ia
          bergeser bila jendela digeser.
    """
    return _mask(df, slice(0, 1))


def islast(df: pd.DataFrame) -> pd.Series:
    """True hanya di candle terakhir tabel.

    Pine: `barstate.islast`

    Args:
        df: Tabel candle.

    Returns:
        Deret benar/salah.

    Contoh:
        posisi = int(np.flatnonzero(barstate.islast(df))[0])   # sama dengan len(df) - 1
        s.label(posisi, float(df["close"].iloc[-1]), "harga terakhir")

    Catatan:
        - HANYA untuk gambar (label atau garis di candle terakhir). Jangan dipakai untuk nilai plot atau sinyal:
          candle mana yang "terakhir" baru diketahui setelah data berakhir, jadi itu melihat ke depan. Skrip
          yang plot-nya bergantung pada `islast` ditolak oleh tes.
    """
    return _mask(df, slice(len(df) - 1, len(df)) if len(df) else slice(0, 0))


def isconfirmed(df: pd.DataFrame, *, now_ms: int | None = None, tf: Any = None) -> pd.Series:
    """True di candle yang sudah tutup.

    Pine: `barstate.isconfirmed`

    Args:
        df: Tabel candle dengan kolom `open_time` (milidetik) atau `datetime`.
        now_ms: Waktu sekarang dalam milidetik (UTC). Kosong = semua candle dianggap sudah tutup, yang benar
            untuk candle store, riset, dan chart Simulasi.
        tf: Timeframe tabel. Kosong = dibaca dari jarak antar candle. Hanya dipakai bila `now_ms` diisi.

    Returns:
        Deret benar/salah: waktu tutup candle (buka + satu timeframe) tidak lebih dari `now_ms`.

    Contoh:
        sah = barstate.isconfirmed(df)
        sinyal = ta.crossover(df["close"], ta.sma(df["close"], 20)) & sah

    Catatan:
        - Sinyal sebaiknya hanya dibaca di candle yang sudah tutup. High, low, dan close candle berjalan masih
          berubah.
    """
    if now_ms is None:
        return _mask(df, slice(None))
    if isinstance(now_ms, bool) or not isinstance(now_ms, (int, np.integer)):
        raise _timeframe.TimeframeError(f"now_ms diisi bilangan bulat milidetik, dapat {now_ms!r}.")
    if len(df) == 0:
        return _mask(df, slice(0, 0))
    minutes = _timeframe.in_minutes(tf) if tf is not None else _timeframe.of(df)
    closed = _timeframe.time(df) + minutes * MINUTE_MS <= int(now_ms)
    return closed.astype(bool)


def isrealtime(df: pd.DataFrame, *, now_ms: int | None = None, tf: Any = None) -> pd.Series:
    """True di candle yang masih berjalan (belum tutup).

    Pine: `barstate.isrealtime`

    Args:
        df: Tabel candle.
        now_ms: Waktu sekarang dalam milidetik (UTC). Kosong = tidak ada candle berjalan, semua False.
        tf: Timeframe tabel. Kosong = dibaca dari jarak antar candle.

    Returns:
        Deret benar/salah, kebalikan `isconfirmed`.

    Contoh:
        berjalan = barstate.isrealtime(df, now_ms=1_767_225_600_000, tf=60)
    """
    return ~isconfirmed(df, now_ms=now_ms, tf=tf)


def ishistory(df: pd.DataFrame, *, now_ms: int | None = None, tf: Any = None) -> pd.Series:
    """True di candle riwayat, yaitu candle yang sudah tutup.

    Pine: `barstate.ishistory`

    Args:
        df: Tabel candle.
        now_ms: Waktu sekarang dalam milidetik (UTC). Kosong = semua candle adalah riwayat.
        tf: Timeframe tabel. Kosong = dibaca dari jarak antar candle.

    Returns:
        Deret benar/salah, sama dengan `isconfirmed`.

    Contoh:
        riwayat = barstate.ishistory(df)
    """
    return isconfirmed(df, now_ms=now_ms, tf=tf)


def isnew(df: pd.DataFrame) -> pd.Series:
    """True di semua candle.

    Pine: `barstate.isnew`

    Args:
        df: Tabel candle.

    Returns:
        Deret yang seluruhnya True.

    Contoh:
        baru = barstate.isnew(df)

    Catatan:
        - Di Pine, `isnew` membedakan pembaruan pertama candle berjalan dari pembaruan berikutnya. Di sini tiap
          candle dihitung sekali per perhitungan, jadi semuanya "baru". Fungsi ini ada supaya skrip Pine bisa
          disalin tanpa membuang barisnya.
    """
    return _mask(df, slice(None))


def islastconfirmedhistory(df: pd.DataFrame, *, now_ms: int | None = None, tf: Any = None) -> pd.Series:
    """True hanya di candle tutup yang terakhir.

    Pine: `barstate.islastconfirmedhistory`

    Args:
        df: Tabel candle.
        now_ms: Waktu sekarang dalam milidetik (UTC). Kosong = candle terakhir tabel.
        tf: Timeframe tabel. Kosong = dibaca dari jarak antar candle.

    Returns:
        Deret benar/salah. Semua False bila belum ada candle yang tutup.

    Contoh:
        akhir = barstate.islastconfirmedhistory(df)

    Catatan:
        - Sama dengan `islast`: hanya untuk gambar, bukan untuk nilai plot atau sinyal.
    """
    closed = np.flatnonzero(isconfirmed(df, now_ms=now_ms, tf=tf).to_numpy())
    return _mask(df, closed[-1:] if len(closed) else slice(0, 0))


__all__ = [
    "isconfirmed",
    "isfirst",
    "ishistory",
    "islast",
    "islastconfirmedhistory",
    "isnew",
    "isrealtime",
]
