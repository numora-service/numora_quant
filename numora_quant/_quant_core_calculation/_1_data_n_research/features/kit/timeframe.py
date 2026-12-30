"""Waktu dan timeframe untuk indikator, meniru `timeframe.*` di Pine Script.

Timeframe boleh ditulis sebagai angka menit (`60`, `240`, `45`) atau teks: `"15"` (menit), `"15m"`, `"4h"`,
`"D"` (1 hari), `"3D"`, `"W"` (1 minggu), `"M"` (1 bulan). Hari dimulai 00.00 UTC = 08.00 WITA, sama dengan
bagian lain aplikasi; minggu dimulai Senin; bulan mengikuti kalender.
"""

from __future__ import annotations

import re
from typing import Any

import numpy as np
import pandas as pd

from ._time import DAY_MS, HOUR_MS, MINUTE_MS, open_times_ms

WITA = "Asia/Makassar"
_MINUTES, _WEEK, _MONTH = "minutes", "week", "month"
_TEXT = re.compile(r"^(\d*)\s*([a-zA-Z]*)$")
_UNITS = {"": 1, "m": 1, "min": 1, "h": 60, "d": 1440}


class TimeframeError(ValueError):
    """Timeframe atau tabel candle tidak bisa dibaca. Pesannya menyebut bentuk yang diterima."""


def _parse(tf: Any) -> tuple[str, int]:
    """Bentuk baku timeframe: (`"minutes"`, jumlah menit), (`"week"`, 1), atau (`"month"`, 1)."""
    if isinstance(tf, bool):
        raise TimeframeError(f"Timeframe {tf!r} tidak dikenal.")
    if isinstance(tf, (int, np.integer)):
        if tf < 1:
            raise TimeframeError(f"Timeframe dalam menit minimal 1, dapat {tf}.")
        return _MINUTES, int(tf)
    if not isinstance(tf, str) or not tf.strip():
        raise TimeframeError(f"Timeframe {tf!r} tidak dikenal. Contoh yang diterima: 60, '15', '4h', 'D', 'W', 'M'.")
    match = _TEXT.match(tf.strip())
    if match is None:
        raise TimeframeError(f"Timeframe '{tf}' tidak dikenal. Contoh yang diterima: 60, '15', '4h', 'D', 'W', 'M'.")
    digits, unit = match.group(1), match.group(2)
    count = int(digits) if digits else 1
    if count < 1:
        raise TimeframeError(f"Timeframe '{tf}' tidak dikenal: angkanya minimal 1.")
    if unit == "M" or unit.lower() in ("mo", "month"):  # "M" besar = bulan, "m" kecil = menit
        if count != 1:
            raise TimeframeError("Timeframe bulan hanya menerima 'M' (1 bulan).")
        return _MONTH, 1
    if unit.lower() in ("w", "week"):
        if count != 1:
            raise TimeframeError("Timeframe minggu hanya menerima 'W' (1 minggu).")
        return _WEEK, 1
    if unit.lower() not in _UNITS:
        raise TimeframeError(f"Timeframe '{tf}' tidak dikenal. Contoh yang diterima: 60, '15', '4h', 'D', 'W', 'M'.")
    if not digits and unit.lower() in ("", "m", "min"):
        raise TimeframeError(f"Timeframe '{tf}' tidak dikenal: tulis angkanya, mis. '15' atau '15m'.")
    return _MINUTES, count * _UNITS[unit.lower()]


def _start_hour(start_utc_hour: Any) -> int:
    if isinstance(start_utc_hour, bool) or not isinstance(start_utc_hour, (int, np.integer)):
        raise TimeframeError(f"start_utc_hour diisi bilangan bulat 0 sampai 23, dapat {start_utc_hour!r}.")
    if not 0 <= start_utc_hour <= 23:
        raise TimeframeError(f"start_utc_hour diisi 0 sampai 23, dapat {start_utc_hour}.")
    return int(start_utc_hour)


def _times(df: pd.DataFrame) -> pd.Series:
    if not isinstance(df, pd.DataFrame):
        raise TimeframeError("Masukan pertama harus tabel candle (DataFrame), mis. df atau s.bars.")
    try:
        return open_times_ms(df)
    except KeyError as exc:
        raise TimeframeError(str(exc.args[0])) from None


def in_minutes(tf: Any) -> int:
    """Panjang satu timeframe dalam menit.

    Pine: `timeframe.in_seconds(timeframe)` (di sini satuannya menit)

    Args:
        tf: Timeframe, mis. `60`, `"15"`, `"4h"`, `"D"`, `"W"`.

    Returns:
        Jumlah menit. `"D"` = 1440, `"W"` = 10080.

    Contoh:
        timeframe.in_minutes("4h")   # 240

    Catatan:
        - `"M"` (bulan) ditolak karena panjang bulan tidak tetap.
    """
    kind, count = _parse(tf)
    if kind == _MONTH:
        raise TimeframeError("Panjang 1 bulan tidak tetap, jadi tidak bisa dinyatakan dalam menit.")
    return 7 * 1440 if kind == _WEEK else count


def of(df: pd.DataFrame) -> int:
    """Timeframe tabel candle itu sendiri dalam menit, dibaca dari jarak antar candle.

    Pine: `timeframe.period` (di sini hasilnya angka menit)

    Args:
        df: Tabel candle dengan kolom `open_time` (milidetik) atau `datetime`.

    Returns:
        Jarak antar candle yang paling sering muncul, dalam menit.

    Contoh:
        menit = timeframe.of(df)   # 60 untuk candle 1 jam

    Catatan:
        - Butuh paling sedikit dua candle. Lubang di data tidak mengganggu selama sebagian besar candle
          berjarak normal.
    """
    times = _times(df).to_numpy(dtype="int64")
    if len(times) < 2:
        raise TimeframeError("Timeframe tabel baru bisa dibaca bila ada paling sedikit dua candle.")
    steps = np.diff(times)
    steps = steps[steps > 0]
    if len(steps) == 0:
        raise TimeframeError("Waktu buka candle tidak naik; timeframe tabel tidak bisa dibaca.")
    values, counts = np.unique(steps, return_counts=True)
    step = int(values[np.argmax(counts)])
    if step % MINUTE_MS != 0:
        raise TimeframeError("Jarak antar candle bukan kelipatan 1 menit.")
    return step // MINUTE_MS


def period_id(df: pd.DataFrame, tf: Any, *, start_utc_hour: int = 0) -> pd.Series:
    """Nomor periode `tf` tempat tiap candle berada. Candle dalam periode yang sama bernomor sama.

    Pine: tidak ada padanan langsung (setara `time(timeframe)`)

    Args:
        df: Tabel candle dengan kolom `open_time` (milidetik) atau `datetime`.
        tf: Timeframe periode, mis. `"D"`, `240`, `"W"`, `"M"`.
        start_utc_hour: Jam UTC awal hari, bawaan 0 (= 08.00 WITA).

    Returns:
        Deret bilangan bulat yang naik seiring waktu. Cocok dipakai di `groupby`.

    Contoh:
        hari = timeframe.period_id(df, "D")
        high_hari_berjalan = df["high"].groupby(hari).cummax()   # tertinggi hari itu SAMPAI candle ini

    Catatan:
        - `cummax`, `cummin`, `cumsum`, dan `cumcount` per periode aman. `transform("max")` TIDAK aman: ia
          menaruh nilai akhir periode di semua candle periode itu, termasuk yang lebih awal (melihat ke depan).
        - Untuk `"D"`, hasilnya sama dengan `batch.session_ids`.
        - Timeframe menit yang tidak membagi habis 1440 (mis. 45) dihitung dari epoch UTC, sama dengan cara
          aplikasi menggabung candle, jadi tidak selalu mulai tepat di awal hari.
    """
    return _ids(_times(df), tf, start_utc_hour)


def _ids(times: pd.Series, tf: Any, start_utc_hour: int) -> pd.Series:
    hour = _start_hour(start_utc_hour)
    kind, count = _parse(tf)
    shifted = times - hour * HOUR_MS
    if kind == _MINUTES:
        if count % 1440 == 0 or 1440 % count == 0:
            return shifted // (count * MINUTE_MS)
        return times // (count * MINUTE_MS)
    day = shifted // DAY_MS
    if kind == _WEEK:
        return (day + 3) // 7  # 1 Januari 1970 hari Kamis; +3 membuat minggu mulai hari Senin
    stamp = pd.to_datetime(shifted.to_numpy(dtype="int64"), unit="ms")
    return pd.Series(stamp.year * 12 + (stamp.month - 1), index=times.index, dtype="int64")


def change(df: pd.DataFrame, tf: Any, *, start_utc_hour: int = 0) -> pd.Series:
    """True di candle pertama tiap periode `tf` yang baru.

    Pine: `timeframe.change(timeframe)`

    Args:
        df: Tabel candle dengan kolom `open_time` (milidetik) atau `datetime`.
        tf: Timeframe yang pergantiannya dicari, mis. `"D"` (hari baru), `240`, `"W"`, `"M"`.
        start_utc_hour: Jam UTC awal hari, bawaan 0 (= 08.00 WITA).

    Returns:
        Deret benar/salah. Candle pertama tabel hanya True bila waktunya tepat di awal periode (mis. tepat
        08.00 WITA untuk `"D"`); kalau tabel mulai di tengah periode, candle pertamanya False.

    Contoh:
        hari_baru = timeframe.change(df, "D")
        buka_hari = ta.valuewhen(hari_baru, df["open"])   # harga buka hari berjalan, dibawa sepanjang hari

    Catatan:
        - Hanya memakai waktu candle ini dan candle sebelumnya, jadi tidak melihat ke depan.
        - `tf` sebaiknya lebih besar dari timeframe tabel. Kalau sama atau lebih kecil, hampir semua candle True.
    """
    times = _times(df)
    ids = _ids(times, tf, start_utc_hour)
    changed = ids != ids.shift(1)
    if len(ids):
        # Candle pertama: awal periode hanya bila satu milidetik sebelumnya masih periode yang lain.
        before = _ids(times.iloc[:1] - 1, tf, start_utc_hour)
        changed.iloc[0] = int(before.iloc[0]) != int(ids.iloc[0])
    return changed.astype(bool)


def htf(df: pd.DataFrame, tf: Any, *, start_utc_hour: int = 0) -> pd.DataFrame:
    """Candle timeframe lebih besar, disejajarkan ke tiap candle tabel, TANPA melihat ke depan.

    Pine: `request.security(syminfo.tickerid, timeframe, ...)` dengan `lookahead` mati

    Args:
        df: Tabel candle dengan kolom waktu, `open`, `high`, `low`, `close`, dan `volume`.
        tf: Timeframe besar, mis. `"D"`, `240`, `"W"`.
        start_utc_hour: Jam UTC awal hari, bawaan 0 (= 08.00 WITA).

    Returns:
        Tabel sepanjang `df` dengan dua kelompok kolom. `open`, `high`, `low`, `close`, `volume` = candle besar
        yang SEDANG BERJALAN, dihitung sampai candle ini saja (high dan low masih bisa berubah). `prev_open`,
        `prev_high`, `prev_low`, `prev_close`, `prev_volume` = candle besar terakhir yang SUDAH SELESAI
        (nilainya tetap).

    Contoh:
        harian = timeframe.htf(df, "D")
        di_atas_high_kemarin = df["close"] > harian["prev_high"]
        rentang_hari_ini = harian["high"] - harian["low"]

    Catatan:
        - Untuk keputusan, pakai kolom `prev_*`: nilainya sudah final saat candle ini berjalan.
        - `prev_*` kosong di periode pertama tabel, dan kosong bila periode tepat sebelumnya tidak ada di data.
        - Periode pertama tabel bisa terpotong (tabel mulai di tengah periode); nilainya dihitung dari candle
          yang ada saja.
    """
    ids = period_id(df, tf, start_utc_hour=start_utc_hour)
    keys = ids.to_numpy()
    groups = df.groupby(keys, sort=False)
    out = pd.DataFrame(index=df.index)
    out["open"] = groups["open"].transform("first")
    out["high"] = groups["high"].cummax()
    out["low"] = groups["low"].cummin()
    out["close"] = df["close"]
    out["volume"] = groups["volume"].cumsum()
    done = groups.agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
    )
    order = pd.Series(done.index.to_numpy())
    previous = dict(zip(order.iloc[1:].to_numpy(), order.iloc[:-1].to_numpy(), strict=True))
    kind, _ = _parse(tf)
    lookup = pd.Series(keys, index=df.index)
    for column in ("open", "high", "low", "close", "volume"):
        values = {}
        for key, before in previous.items():
            # Periode sebelumnya harus periode yang tepat bersebelahan; kalau ada lubang, biarkan kosong.
            if kind == _MONTH or key - before == 1:
                values[key] = done.at[before, column]
        out[f"prev_{column}"] = lookup.map(values).astype("float64")
    return out


def time(df: pd.DataFrame) -> pd.Series:
    """Waktu buka tiap candle dalam milidetik sejak epoch (UTC).

    Pine: `time`

    Args:
        df: Tabel candle dengan kolom `open_time` (milidetik) atau `datetime`.

    Returns:
        Deret bilangan bulat milidetik.

    Contoh:
        awal = int(timeframe.time(df).iloc[0])
    """
    return _times(df)


def time_close(df: pd.DataFrame, tf: Any = None) -> pd.Series:
    """Waktu tutup tiap candle dalam milidetik sejak epoch (UTC): waktu buka ditambah satu timeframe.

    Pine: `time_close`

    Args:
        df: Tabel candle dengan kolom `open_time` (milidetik) atau `datetime`.
        tf: Timeframe tabel. Kosong = dibaca dari jarak antar candle (`timeframe.of`).

    Returns:
        Deret bilangan bulat milidetik.

    Contoh:
        tutup = timeframe.time_close(df, 60)
    """
    minutes = of(df) if tf is None else in_minutes(tf)
    return _times(df) + minutes * MINUTE_MS


def hour(df: pd.DataFrame, tz: str = WITA) -> pd.Series:
    """Jam buka tiap candle (0 sampai 23) di zona waktu `tz`.

    Pine: `hour(time, timezone)`

    Args:
        df: Tabel candle dengan kolom `open_time` (milidetik) atau `datetime`.
        tz: Zona waktu, bawaan `"Asia/Makassar"` (WITA). Untuk UTC tulis `"UTC"`.

    Returns:
        Deret bilangan bulat 0 sampai 23.

    Contoh:
        sesi_asia = timeframe.hour(df).between(8, 15)   # 08.00 sampai 15.59 WITA
    """
    stamp = pd.to_datetime(_times(df).to_numpy(dtype="int64"), unit="ms", utc=True).tz_convert(tz)
    return pd.Series(stamp.hour, index=df.index, dtype="int64")


def minute(df: pd.DataFrame) -> pd.Series:
    """Menit buka tiap candle (0 sampai 59).

    Pine: `minute(time)`

    Args:
        df: Tabel candle dengan kolom `open_time` (milidetik) atau `datetime`.

    Returns:
        Deret bilangan bulat 0 sampai 59.

    Contoh:
        tepat_jam = timeframe.minute(df) == 0
    """
    return (_times(df) // MINUTE_MS) % 60


def dayofweek(df: pd.DataFrame, *, start_utc_hour: int = 0) -> pd.Series:
    """Hari tiap candle sebagai angka: Senin = 1 sampai Minggu = 7.

    Pine: `dayofweek` (di Pine Minggu = 1; di sini Senin = 1)

    Args:
        df: Tabel candle dengan kolom `open_time` (milidetik) atau `datetime`.
        start_utc_hour: Jam UTC awal hari, bawaan 0 (= 08.00 WITA).

    Returns:
        Deret bilangan bulat 1 sampai 7.

    Contoh:
        akhir_pekan = timeframe.dayofweek(df) >= 6   # Sabtu dan Minggu

    Catatan:
        - Hari mengikuti hari aplikasi: mulai 08.00 WITA. Candle Senin 07.00 WITA masih dihitung hari Minggu.
    """
    day = (_times(df) - _start_hour(start_utc_hour) * HOUR_MS) // DAY_MS
    return (day + 3) % 7 + 1


__all__ = [
    "WITA",
    "TimeframeError",
    "change",
    "dayofweek",
    "hour",
    "htf",
    "in_minutes",
    "minute",
    "of",
    "period_id",
    "time",
    "time_close",
]
