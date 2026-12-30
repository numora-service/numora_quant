"""Tiga batas untuk menilai sinyal: untung, rugi, atau waktu habis.

Setiap baris mewakili satu sinyal saat candle t tutup. Arah (side) adalah 1 untuk LONG dan -1 untuk SHORT.
Posisi candle masuk dan keluar (entry_pos, end_pos) dihitung dari nol. Harganya ada di entry_price dan
exit_price. Label 1 berarti target tercapai, -1 berarti stop tersentuh, 0 berarti waktu habis.
Kolom ret adalah imbal hasil searah sinyal sebelum biaya, dalam pecahan (0,01 berarti 1%).
Jika resolved bernilai False, hasilnya belum diketahui. Sinyal dinilai sendiri-sendiri, tanpa simulasi modal.

Peringatan: label memakai data masa depan. Gunakan hanya untuk melatih dan menilai model, bukan sebagai
fitur. Fitur untuk kejadian di t hanya boleh memakai data sampai t. Bagi data latih dan uji dengan
purged_kfold karena rentang label yang tumpang tindih membocorkan jawaban.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def triple_barrier(
    bars: pd.DataFrame,
    events: pd.Series,
    *,
    width: pd.Series,
    profit_mult: float,
    stop_mult: float,
    max_bars: int,
) -> pd.DataFrame:
    """Ukur hasil sejak buka t+1 hingga tutup t+max_bars, memakai lebar dalam satuan harga saat t.

    Masukkan candle berurutan. Nilai events nol berarti tidak ada sinyal. Jumlah sinyal yang dibuang
    karena lebar tidak positif atau tidak berhingga tercatat di hasil.attrs["dropped_width"].
    Stop didahulukan bila kedua batas tersentuh. Seperti mesin backtest, jika harga buka melompati
    stop, kerugian dihitung dari harga buka. Jika melewati target, keuntungan tetap dibatasi di target.
    Bila data terpotong, entry_pos tetap t+1, end_pos = -1 dan hasil kosong sampai ada cukup data.
    """
    for value in (profit_mult, stop_mult):
        if not np.isfinite(value) or value <= 0:
            raise ValueError("Pengali batas harus positif dan berhingga.")
    if isinstance(max_bars, bool) or not isinstance(max_bars, (int, np.integer)) or max_bars < 1:
        raise ValueError("max_bars harus bilangan bulat minimal satu.")
    if not bars.index.equals(events.index) or not bars.index.equals(width.index):
        raise ValueError("Indeks events dan width harus sama dengan indeks bars.")
    if not events.isin([-1, 0, 1]).all():
        raise ValueError("Arah sinyal harus -1, 0 atau 1.")
    columns = ["open", "high", "low", "close"]
    if not set(columns).issubset(bars.columns):
        raise ValueError("Candle harus memuat open, high, low, close.")
    prices = bars[columns].to_numpy(dtype=float, na_value=np.nan)
    if not np.isfinite(prices).all() or (prices <= 0).any():
        raise ValueError("Harga candle harus positif dan berhingga.")
    opens, highs, lows, closes = prices.T
    directions = events.to_numpy(dtype=np.int8)
    widths = width.to_numpy(dtype=float, na_value=np.nan)
    positions = np.flatnonzero((directions != 0) & np.isfinite(widths) & (widths > 0))
    sides = directions[positions]
    entries = positions + 1
    n = len(entries)
    ends = np.full(n, -1, dtype=np.int64)
    entry_prices = np.full(n, np.nan)
    exit_prices = np.full(n, np.nan)
    labels = np.full(n, np.nan)

    for i, entry in enumerate(entries):
        if entry == len(bars):
            break
        price = entry_prices[i] = opens[entry]
        side = sides[i]
        distance = side * widths[entry - 1]
        target = price + distance * profit_mult
        stop = price - distance * stop_mult
        favorable, adverse = (highs, lows) if side == 1 else (lows, highs)
        deadline = int(entry) + int(max_bars) - 1
        for j in range(entry, min(deadline + 1, len(bars))):
            if side * adverse[j] <= side * stop:
                labels[i] = -1
                exit_prices[i] = opens[j] if side * opens[j] <= side * stop else stop
            elif side * favorable[j] >= side * target:
                labels[i] = 1
                exit_prices[i] = target
            elif j == deadline:
                labels[i] = 0
                exit_prices[i] = closes[j]
            else:
                continue
            ends[i] = j
            break

    result = pd.DataFrame(
        {
            "side": sides,
            "entry_pos": entries,
            "end_pos": ends,
            "entry_price": entry_prices,
            "exit_price": exit_prices,
            "label": labels,
            "ret": sides * (exit_prices / entry_prices - 1),
            "resolved": ends >= 0,
        },
        index=bars.index.take(positions),
    )
    result.attrs["dropped_width"] = int(np.count_nonzero(directions)) - n
    return result


def meta_labels(labels: pd.DataFrame) -> pd.Series:
    """Sinyal utama ini sebaiknya diambil (1, target tercapai) atau dilewati (0), bukan prediksi arah.

    Abaikan hasil yang belum diketahui. Waktu habis tetap bernilai 0 walaupun imbal hasil positif.
    """
    return labels.loc[labels["resolved"], "label"].eq(1).astype("int8").rename("meta_label")


def label_spans(labels: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Ambil posisi candle sinyal dan akhir label yang sudah diketahui, seurut meta_labels untuk purged_kfold."""
    known = labels.loc[labels["resolved"]]
    return known["entry_pos"].to_numpy(dtype=np.int64) - 1, known["end_pos"].to_numpy(dtype=np.int64)
