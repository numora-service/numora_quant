"""Hitungan teknikal untuk indikator, meniru `ta.*` di Pine Script.

Semua fungsi menerima deret (`pd.Series`, mis. `df["close"]`) dan mengembalikan deret sepanjang itu. Nilai di
candle t hanya memakai candle sampai t, jadi tidak ada yang melihat ke depan. Rumus perataan Wilder, simpangan
baku, true range, dan RSI adalah rumus yang sama dengan mode batch (`features/incremental/batch.py`).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

from ._numeric import rolling_mean_std, true_range, wilder, wilder_rsi
from .color import as_flags


class TaError(ValueError):
    """Masukan fungsi `ta` tidak bisa dipakai. Pesannya menyebut apa yang salah."""


def _series(source: Any, name: str = "source") -> pd.Series:
    if isinstance(source, pd.DataFrame):
        raise TaError(f"{name} harus satu deret (mis. df['close']), bukan seluruh tabel.")
    if isinstance(source, pd.Series):
        return source.astype("float64")
    try:
        return pd.Series(np.asarray(source, dtype="float64"))
    except (TypeError, ValueError):
        raise TaError(f"{name} harus deret angka (mis. df['close']).") from None


def _length(length: Any, name: str = "length", minimum: int = 1) -> int:
    if isinstance(length, bool) or not isinstance(length, (int, np.integer)) or length < minimum:
        raise TaError(f"{name} diisi bilangan bulat minimal {minimum}, dapat {length!r}.")
    return int(length)


def _other(value: Any, like: pd.Series, name: str) -> pd.Series:
    """Pembanding untuk cross: deret sepanjang `like`, atau satu angka yang diulang."""
    if isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(value, bool):
        return pd.Series(float(value), index=like.index)
    series = _series(value, name)
    if len(series) != len(like):
        raise TaError(f"{name} harus sepanjang deret pertama ({len(like)} baris), dapat {len(series)}.")
    return pd.Series(series.to_numpy(), index=like.index)


def _flags(condition: Any, name: str = "condition") -> pd.Series:
    if isinstance(condition, pd.DataFrame):
        raise TaError(f"{name} harus satu deret benar/salah, bukan seluruh tabel.")
    return as_flags(condition)


def sma(source: Any, length: int) -> pd.Series:
    """Rata-rata sederhana `length` candle terakhir, termasuk candle ini.

    Pine: `ta.sma(source, length)`

    Args:
        source: Deret angka, mis. `df["close"]`.
        length: Jumlah candle yang dirata-rata.

    Returns:
        Deret rata-rata. Kosong (NaN) sampai ada `length` nilai.

    Contoh:
        ma20 = ta.sma(df["close"], 20)

    Catatan:
        - Tiap jendela dihitung sendiri (`rolling_mean_std`), jadi hasilnya tidak bergeser oleh galat pembulatan
          pada data yang sangat panjang.
    """
    series, size = _series(source), _length(length)
    return rolling_mean_std(series, size, size)[0]


def ema(source: Any, length: int) -> pd.Series:
    """Rata-rata eksponensial: candle terbaru berbobot lebih besar. alpha = 2 / (length + 1).

    Pine: `ta.ema(source, length)`

    Args:
        source: Deret angka, mis. `df["close"]`.
        length: Periode. Makin besar, garis makin halus dan makin lambat.

    Returns:
        Deret EMA. Sudah berisi sejak candle pertama (nilai awal = nilai pertama `source`), tetapi baru layak
        dipakai setelah kira-kira 5 x `length` candle.

    Contoh:
        ema50 = ta.ema(df["close"], 50)

    Catatan:
        - Rumus sama dengan EMA chart (`features/_examples/ema.py`): `ewm(span=length, adjust=False)`.
    """
    series, size = _series(source), _length(length)
    return series.ewm(span=size, adjust=False).mean()


def rma(source: Any, length: int) -> pd.Series:
    """Perataan Wilder (dipakai RSI dan ATR). alpha = 1 / length.

    Pine: `ta.rma(source, length)`

    Args:
        source: Deret angka.
        length: Periode.

    Returns:
        Deret hasil perataan. Nilai pertamanya adalah rata-rata sederhana `length` nilai pertama `source`;
        sebelum itu kosong.

    Contoh:
        atr14 = ta.rma(ta.tr(df), 14)   # sama dengan ta.atr(df, 14)
    """
    series, size = _series(source), _length(length)
    valid = np.flatnonzero(series.notna().to_numpy())
    first = int(valid[0]) if len(valid) else 0
    return wilder(series, size, first)


def wma(source: Any, length: int) -> pd.Series:
    """Rata-rata tertimbang linear: candle ini berbobot `length`, candle sebelumnya `length - 1`, dan seterusnya.

    Pine: `ta.wma(source, length)`

    Args:
        source: Deret angka.
        length: Jumlah candle.

    Returns:
        Deret WMA. Kosong sampai ada `length` nilai, dan kosong bila ada nilai kosong di dalam jendela.

    Contoh:
        wma20 = ta.wma(df["close"], 20)
    """
    series, size = _series(source), _length(length)
    out = np.full(len(series), np.nan)
    if len(series) >= size:
        weights = np.arange(1, size + 1, dtype="float64")
        windows = sliding_window_view(series.to_numpy(), size)
        out[size - 1 :] = windows @ weights / weights.sum()
    return pd.Series(out, index=series.index)


def stdev(source: Any, length: int, biased: bool = True) -> pd.Series:
    """Simpangan baku `length` candle terakhir.

    Pine: `ta.stdev(source, length, biased)`

    Args:
        source: Deret angka.
        length: Jumlah candle (minimal 2).
        biased: True (bawaan, sama dengan Pine) = simpangan baku populasi, dibagi N. False = simpangan baku
            sampel, dibagi N - 1.

    Returns:
        Deret simpangan baku. Kosong sampai ada `length` nilai.

    Contoh:
        tengah = ta.sma(df["close"], 20)
        atas = tengah + 2 * ta.stdev(df["close"], 20)

    Catatan:
        - Bollinger Bands bawaan aplikasi ini (`batch.bollinger`) memakai simpangan baku SAMPEL. Untuk angka
          yang sama dengan itu pakai `biased=False`; untuk angka yang sama dengan TradingView pakai bawaan.
    """
    series, size = _series(source), _length(length, minimum=2)
    sample = rolling_mean_std(series, size, size)[1]
    return sample * float(np.sqrt((size - 1) / size)) if biased else sample


def linreg(source: Any, length: int, offset: int = 0) -> pd.Series:
    """Nilai garis regresi linear `length` candle terakhir, dibaca di ujung kanannya (candle ini).

    Pine: `ta.linreg(source, length, offset)`

    Args:
        source: Deret angka, mis. `df["close"]`.
        length: Jumlah candle yang dicocokkan dengan garis lurus (minimal 2).
        offset: Mundur berapa candle dari ujung kanan garis. 0 (bawaan) = nilai garis di candle ini.

    Returns:
        Deret nilai garis. Kosong (NaN) sampai ada `length` nilai.

    Contoh:
        garis = ta.linreg(df["close"], 20)
        miring_naik = garis > ta.linreg(df["close"], 20, 1)

    Catatan:
        - Rumusnya kuadrat terkecil biasa: titik potong + kemiringan x (`length` - 1 - `offset`), sama dengan Pine.
        - Tiap jendela dihitung sendiri, jadi nilai di candle t tidak berubah saat candle baru masuk.
    """
    series, size = _series(source), _length(length, minimum=2)
    if isinstance(offset, bool) or not isinstance(offset, (int, np.integer)) or offset < 0:
        raise TaError(f"offset diisi bilangan bulat minimal 0, dapat {offset!r}.")
    out = np.full(len(series), np.nan)
    if len(series) >= size:
        steps = np.arange(size, dtype="float64")
        centred = steps - steps.mean()
        windows = sliding_window_view(series.to_numpy(), size)
        slope = windows @ centred / float(centred @ centred)
        intercept = windows.mean(axis=1) - slope * steps.mean()
        out[size - 1 :] = intercept + slope * (size - 1 - int(offset))
    return pd.Series(out, index=series.index)


def highest(source: Any, length: int) -> pd.Series:
    """Nilai tertinggi `length` candle terakhir, termasuk candle ini.

    Pine: `ta.highest(source, length)`

    Args:
        source: Deret angka, mis. `df["high"]`.
        length: Jumlah candle.

    Returns:
        Deret nilai tertinggi. Kosong sampai ada `length` nilai.

    Contoh:
        atas = ta.highest(df["high"], 20)
        tembus = df["close"] > atas.shift(1)   # bandingkan dengan channel candle SEBELUMNYA

    Catatan:
        - Hasilnya sudah memuat candle ini sendiri, jadi harga tidak pernah bisa di atasnya. Untuk breakout,
          geser dulu dengan `.shift(1)`.
    """
    series, size = _series(source), _length(length)
    return series.rolling(window=size, min_periods=size).max()


def lowest(source: Any, length: int) -> pd.Series:
    """Nilai terendah `length` candle terakhir, termasuk candle ini.

    Pine: `ta.lowest(source, length)`

    Args:
        source: Deret angka, mis. `df["low"]`.
        length: Jumlah candle.

    Returns:
        Deret nilai terendah. Kosong sampai ada `length` nilai.

    Contoh:
        bawah = ta.lowest(df["low"], 20)
    """
    series, size = _series(source), _length(length)
    return series.rolling(window=size, min_periods=size).min()


def change(source: Any, length: int = 1) -> pd.Series:
    """Selisih nilai candle ini dengan `length` candle sebelumnya.

    Pine: `ta.change(source, length)`

    Args:
        source: Deret angka.
        length: Jarak ke belakang, bawaan 1.

    Returns:
        Deret selisih. `length` baris pertama kosong.

    Contoh:
        naik = ta.change(df["close"]) > 0
    """
    series, size = _series(source), _length(length)
    return series - series.shift(size)


def roc(source: Any, length: int) -> pd.Series:
    """Perubahan dalam persen terhadap `length` candle sebelumnya: 100 x (sekarang - dulu) / dulu.

    Pine: `ta.roc(source, length)`

    Args:
        source: Deret angka.
        length: Jarak ke belakang.

    Returns:
        Deret persen. `length` baris pertama kosong.

    Contoh:
        momentum = ta.roc(df["close"], 168)
    """
    series, size = _series(source), _length(length)
    before = series.shift(size)
    return 100.0 * (series - before) / before.where(before != 0.0)


def tr(df: pd.DataFrame) -> pd.Series:
    """True range tiap candle: terbesar dari high - low, |high - close lalu|, |low - close lalu|.

    Pine: `ta.tr`

    Args:
        df: Tabel candle dengan kolom `high`, `low`, `close`.

    Returns:
        Deret true range. Candle pertama memakai high - low.

    Contoh:
        rentang = ta.tr(df)
    """
    return true_range(_series(df["high"]), _series(df["low"]), _series(df["close"]))


def atr(df: pd.DataFrame, length: int = 14) -> pd.Series:
    """Average True Range (Wilder): rata-rata rentang gerak satu candle, dalam satuan harga.

    Pine: `ta.atr(length)`

    Args:
        df: Tabel candle dengan kolom `high`, `low`, `close`.
        length: Periode, bawaan 14.

    Returns:
        Deret ATR. Kosong sampai ada `length` candle.

    Contoh:
        stop_long = df["close"] - 2 * ta.atr(df, 14)

    Catatan:
        - Sama persis dengan kolom `atr` dari `batch.atr`.
    """
    return wilder(tr(df), _length(length))


def rsi(source: Any, length: int = 14) -> pd.Series:
    """Relative Strength Index (Wilder), skala 0 sampai 100.

    Pine: `ta.rsi(source, length)`

    Args:
        source: Deret angka, biasanya `df["close"]`.
        length: Periode, bawaan 14.

    Returns:
        Deret RSI. Kosong sampai ada `length` perubahan harga. Harga yang diam total memberi 50.

    Contoh:
        rsi14 = ta.rsi(df["close"], 14)
        jenuh_beli = rsi14 > 70

    Catatan:
        - Sama persis dengan kolom `rsi` dari `batch.rsi`.
    """
    return wilder_rsi(_series(source), _length(length))


def crossover(source1: Any, source2: Any) -> pd.Series:
    """True di candle saat `source1` naik memotong `source2`: sekarang di atas, candle sebelumnya di bawah atau sama.

    Pine: `ta.crossover(source1, source2)`

    Args:
        source1: Deret pertama.
        source2: Deret kedua, atau satu angka (mis. 70).

    Returns:
        Deret benar/salah. Baris pertama dan baris yang datanya kosong selalu False.

    Contoh:
        cepat, lambat = ta.ema(df["close"], 20), ta.ema(df["close"], 50)
        golden = ta.crossover(cepat, lambat)
    """
    first = _series(source1, "source1")
    second = _other(source2, first, "source2")
    return ((first > second) & (first.shift(1) <= second.shift(1))).fillna(False)


def crossunder(source1: Any, source2: Any) -> pd.Series:
    """True di candle saat `source1` turun memotong `source2`: sekarang di bawah, candle sebelumnya di atas atau sama.

    Pine: `ta.crossunder(source1, source2)`

    Args:
        source1: Deret pertama.
        source2: Deret kedua, atau satu angka (mis. 30).

    Returns:
        Deret benar/salah. Baris pertama dan baris yang datanya kosong selalu False.

    Contoh:
        keluar_jenuh = ta.crossunder(ta.rsi(df["close"], 14), 70)
    """
    first = _series(source1, "source1")
    second = _other(source2, first, "source2")
    return ((first < second) & (first.shift(1) >= second.shift(1))).fillna(False)


def cross(source1: Any, source2: Any) -> pd.Series:
    """True di candle saat dua deret berpotongan, ke arah mana pun.

    Pine: `ta.cross(source1, source2)`

    Args:
        source1: Deret pertama.
        source2: Deret kedua, atau satu angka.

    Returns:
        Deret benar/salah: `crossover` atau `crossunder`.

    Contoh:
        potong_nol = ta.cross(ta.roc(df["close"], 20), 0)
    """
    return crossover(source1, source2) | crossunder(source1, source2)


def cum(source: Any) -> pd.Series:
    """Jumlah berjalan dari candle pertama sampai candle ini. Nilai kosong dihitung 0.

    Pine: `ta.cum(source)`

    Args:
        source: Deret angka.

    Returns:
        Deret jumlah berjalan.

    Contoh:
        delta = 2 * df["taker_buy_base"] - df["volume"]
        cvd = ta.cum(delta)   # cumulative volume delta

    Catatan:
        - Nilainya bergantung pada candle pertama di tabel. Di chart, itu candle pertama yang dimuat, jadi
          angkanya berubah bila jendela digeser. Yang bermakna adalah bentuk dan selisihnya, bukan angkanya.
    """
    return _series(source).fillna(0.0).cumsum()


def barssince(condition: Any) -> pd.Series:
    """Jumlah candle sejak `condition` terakhir kali True. 0 di candle saat ia True.

    Pine: `ta.barssince(condition)`

    Args:
        condition: Deret benar/salah.

    Returns:
        Deret angka. Kosong sebelum `condition` pernah True.

    Contoh:
        hari_baru = timeframe.change(df, "D")
        candle_ke = ta.barssince(hari_baru)   # 0 di candle pertama hari itu, lalu 1, 2, ...
    """
    flags = _flags(condition)
    position = pd.Series(np.arange(len(flags), dtype="float64"), index=flags.index)
    last = position.where(flags).ffill()
    return position - last


def valuewhen(condition: Any, source: Any, occurrence: int = 0) -> pd.Series:
    """Nilai `source` pada saat `condition` terakhir kali True, dibawa terus sampai True berikutnya.

    Pine: `ta.valuewhen(condition, source, occurrence)`

    Args:
        condition: Deret benar/salah.
        source: Deret angka yang nilainya diambil.
        occurrence: 0 = kejadian terakhir (bawaan), 1 = kejadian sebelum itu, dan seterusnya.

    Returns:
        Deret angka. Kosong sebelum ada cukup kejadian.

    Contoh:
        hari_baru = timeframe.change(df, "D")
        buka_hari_ini = ta.valuewhen(hari_baru, df["open"])        # harga buka hari berjalan
        buka_kemarin = ta.valuewhen(hari_baru, df["open"], 1)      # harga buka hari sebelumnya
    """
    flags = _flags(condition)
    series = _series(source)
    if len(series) != len(flags):
        raise TaError(f"source harus sepanjang condition ({len(flags)} baris), dapat {len(series)}.")
    if isinstance(occurrence, bool) or not isinstance(occurrence, (int, np.integer)) or occurrence < 0:
        raise TaError(f"occurrence diisi bilangan bulat minimal 0, dapat {occurrence!r}.")
    hits = flags.to_numpy()
    values = series.to_numpy()[hits]
    count = np.cumsum(hits)  # jumlah kejadian sampai baris ini
    pick = count - 1 - int(occurrence)
    out = np.full(len(flags), np.nan)
    ok = pick >= 0
    out[ok] = values[pick[ok]]
    return pd.Series(out, index=flags.index)


def _pivot(source: Any, leftbars: int, rightbars: int, sign: float) -> pd.Series:
    series = _series(source) * sign
    left, right = _length(leftbars, "leftbars"), _length(rightbars, "rightbars")
    size = left + right + 1
    out = np.full(len(series), np.nan)
    if len(series) >= size:
        windows = sliding_window_view(series.to_numpy(), size)
        centre = windows[:, left]
        with np.errstate(invalid="ignore"):
            is_pivot = (windows[:, :left] < centre[:, None]).all(axis=1) & (
                windows[:, left + 1 :] <= centre[:, None]
            ).all(axis=1)
        out[size - 1 :] = np.where(is_pivot, centre * sign, np.nan)
    return pd.Series(out, index=series.index)


def pivothigh(source: Any, leftbars: int, rightbars: int) -> pd.Series:
    """Puncak: nilai yang lebih tinggi dari `leftbars` candle sebelumnya dan tidak dikalahkan `rightbars` sesudahnya.

    Pine: `ta.pivothigh(source, leftbars, rightbars)`

    Args:
        source: Deret angka, biasanya `df["high"]`.
        leftbars: Jumlah candle di kiri puncak yang harus lebih rendah.
        rightbars: Jumlah candle di kanan puncak yang harus lebih rendah atau sama.

    Returns:
        Deret yang kosong kecuali di candle KONFIRMASI, yaitu `rightbars` candle SETELAH puncak. Di candle itu
        isinya harga puncak.

    Contoh:
        puncak = ta.pivothigh(df["high"], 5, 5)
        posisi_konfirmasi = np.flatnonzero(puncak.notna())
        posisi_puncak = posisi_konfirmasi - 5      # puncaknya sendiri ada 5 candle sebelum konfirmasi

    Catatan:
        - Puncak baru diketahui setelah `rightbars` candle lewat. Karena itu nilainya ditaruh di candle
          konfirmasi, bukan di candle puncak: menaruhnya di candle puncak berarti melihat masa depan.
        - Puncak datar (beberapa candle sama tinggi): candle pertama yang dihitung.
    """
    return _pivot(source, leftbars, rightbars, 1.0)


def pivotlow(source: Any, leftbars: int, rightbars: int) -> pd.Series:
    """Lembah: nilai yang lebih rendah dari `leftbars` candle sebelumnya dan tidak dikalahkan `rightbars` sesudahnya.

    Pine: `ta.pivotlow(source, leftbars, rightbars)`

    Args:
        source: Deret angka, biasanya `df["low"]`.
        leftbars: Jumlah candle di kiri lembah yang harus lebih tinggi.
        rightbars: Jumlah candle di kanan lembah yang harus lebih tinggi atau sama.

    Returns:
        Deret yang kosong kecuali di candle KONFIRMASI (`rightbars` candle setelah lembah), berisi harga lembah.

    Contoh:
        lembah = ta.pivotlow(df["low"], 5, 5)

    Catatan:
        - Sama dengan `pivothigh`: lembah baru diketahui setelah `rightbars` candle lewat.
    """
    return _pivot(source, leftbars, rightbars, -1.0)


def nz(source: Any, replacement: float = 0.0) -> pd.Series:
    """Ganti nilai kosong (NaN) dengan `replacement`.

    Pine: `nz(source, replacement)`

    Args:
        source: Deret angka.
        replacement: Pengganti nilai kosong, bawaan 0.

    Returns:
        Deret tanpa nilai kosong.

    Contoh:
        volume_beli = ta.nz(df["taker_buy_base"])
    """
    return _series(source).fillna(float(replacement))


def na(source: Any) -> pd.Series:
    """True di baris yang nilainya kosong (NaN).

    Pine: `na(x)`

    Args:
        source: Deret angka.

    Returns:
        Deret benar/salah.

    Contoh:
        belum_siap = ta.na(ta.sma(df["close"], 200))
    """
    return _series(source).isna()


__all__ = [
    "TaError",
    "atr",
    "barssince",
    "change",
    "cross",
    "crossover",
    "crossunder",
    "cum",
    "ema",
    "highest",
    "linreg",
    "lowest",
    "na",
    "nz",
    "pivothigh",
    "pivotlow",
    "rma",
    "roc",
    "rsi",
    "sma",
    "stdev",
    "tr",
    "valuewhen",
    "wma",
]
