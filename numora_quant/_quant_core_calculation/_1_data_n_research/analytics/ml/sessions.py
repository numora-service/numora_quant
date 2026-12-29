"""Ringkasan harian (session) dari candle 1 menit, untuk model volatilitas.

Satu session = satu hari UTC = 08.00 WITA sampai 07.59 WITA hari berikutnya, sama dengan satu file di store.
Rumus ringkasannya memakai `volatility.session_row` yang juga dipakai tab Machine Learning, supaya angka di
penilaian ini sama dengan yang tampil di aplikasi.
"""

from __future__ import annotations

import pandas as pd

from .. import volatility as vol
from ..day_types import MIN_BARS

DAY_MS = 86_400_000
_COLUMNS = ("open_time", "open", "high", "low", "close", "volume")


def daily_sessions(bars: pd.DataFrame, *, min_bars: int = MIN_BARS) -> pd.DataFrame:
    """Ubah candle 1 menit menjadi tabel session siap pakai untuk `volatility.features` dan `predict`.

    Args:
        bars: Candle 1 menit berkolom `open_time` (milidetik UTC), `open`, `high`, `low`, `close`, `volume`.
        min_bars: Session dengan candle lebih sedikit dari ini dianggap tidak lengkap dan dibuang.

    Returns:
        Tabel satu baris per tanggal (tanggal yang bolong disisipkan kosong), lengkap dengan kolom log dan
        nama hari dari `volatility.add_columns`.
    """
    missing = [c for c in _COLUMNS if c not in bars.columns]
    if missing:
        raise ValueError(f"Kolom candle tidak lengkap: {missing}")
    if bars.empty:
        raise ValueError("Tidak ada candle.")
    frame = bars.loc[:, list(_COLUMNS)].drop_duplicates("open_time").sort_values("open_time")
    day = frame["open_time"].to_numpy(dtype="int64") // DAY_MS
    rows = []
    for number, group in frame.groupby(day, sort=True):
        if len(group) < min_bars:
            continue
        stamp = pd.Timestamp(int(number) * DAY_MS, unit="ms")
        rows.append({"date": stamp.strftime("%Y-%m-%d"), **vol.session_row(group)})
    if not rows:
        raise ValueError(f"Tidak ada session dengan minimal {min_bars} candle.")
    return vol.add_columns(pd.DataFrame(rows))
