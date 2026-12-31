"""Waktu buka candle dalam milidetik. DIPINDAH dari `features/incremental/bar.py` tanpa mengubah isinya.

`bar.py` mengimpornya lagi, jadi `incremental.epoch_ms` dan `incremental.open_times_ms` tetap ada. Modul ini tidak
mengimpor bagian lain dari aplikasi.
"""

from __future__ import annotations

import pandas as pd

MINUTE_MS = 60_000
HOUR_MS = 3_600_000
DAY_MS = 86_400_000


def epoch_ms(datetimes: pd.Series) -> pd.Series:
    """Ubah kolom waktu menjadi milidetik sejak epoch (UTC), apa pun satuan dan zonanya.

    Kolom tanpa zona dianggap UTC. Fungsi ini ada karena `astype("int64")` pada kolom waktu memberi angka
    dalam satuan kolom itu (ns, us, atau ms), sehingga hitungan yang mengandaikan nanodetik bisa salah diam-diam.
    """
    values = pd.to_datetime(datetimes)
    if values.dt.tz is not None:
        values = values.dt.tz_convert("UTC").dt.tz_localize(None)
    return values.dt.as_unit("ms").astype("int64")


def open_times_ms(df: pd.DataFrame) -> pd.Series:
    """Waktu buka tiap baris dalam milidetik (UTC), dari kolom `datetime` atau `open_time`."""
    if "datetime" in df.columns:
        return epoch_ms(df["datetime"])
    if "open_time" in df.columns:
        return df["open_time"].astype("int64")
    raise KeyError("DataFrame candle harus punya kolom 'datetime' atau 'open_time'.")


__all__ = ["DAY_MS", "HOUR_MS", "MINUTE_MS", "epoch_ms", "open_times_ms"]
