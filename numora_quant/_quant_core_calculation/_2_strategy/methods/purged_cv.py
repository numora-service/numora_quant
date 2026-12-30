"""Pisahkan data latih dan uji tanpa berbagi candle yang menentukan jawaban.

Label memakai data masa depan, hanya untuk melatih dan menilai model. Jangan jadikan label sebagai fitur.
Fitur untuk kejadian di t hanya boleh memakai data sampai t. Gunakan purged_kfold untuk membagi latih-uji
karena label yang rentangnya tumpang tindih membocorkan jawaban.

Ambil start (posisi candle sinyal) dan end (saat hasil diketahui) dari label_spans. Tiap pasangan hasil
berisi nomor baris latih lalu uji, bukan posisi candle. Data latih bisa kosong atau mencakup masa sesudah
periode uji. Cara ini bukan simulasi perdagangan yang hanya melatih model pada masa lalu.
"""

from __future__ import annotations

import numpy as np


def _spans(start: np.ndarray, end: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Periksa posisi candle sebelum menghitung irisan rentang tertutup."""
    start, end = np.asarray(start), np.asarray(end)
    for values in (start, end):
        if values.ndim != 1 or values.dtype.kind not in "iu" or np.any(values < 0):
            raise ValueError("Posisi candle harus berupa deret bilangan bulat nonnegatif.")
    if len(start) != len(end) or np.any(end < start):
        raise ValueError("Setiap awal kejadian harus punya akhir pada candle yang sama atau sesudahnya.")
    return start, end


def purged_kfold(
    start: np.ndarray, end: np.ndarray, *, n_splits: int = 5, embargo: int = 0
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Bagi kejadian menurut waktu, kembalikan indeks baris asli untuk setiap pasangan latih dan uji.

    Buang dari latih semua rentang yang menyentuh periode uji, termasuk kedua ujungnya.
    Embargo menambah jeda sesudah akhir periode uji dalam satuan candle, bukan jumlah sinyal.
    """
    start, end = _spans(start, end)
    for value in (n_splits, embargo):
        if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
            raise ValueError("n_splits dan embargo harus bilangan bulat.")
    if not 2 <= n_splits <= len(start) or embargo < 0:
        raise ValueError("Jumlah lipatan harus 2 sampai jumlah kejadian, dan embargo tidak boleh negatif.")
    order = np.argsort(start, kind="stable")
    folds = []
    for test in np.array_split(order, int(n_splits)):
        left = start[test].min()
        right = int(end[test].max()) + int(embargo)
        keep = (end < left) | (start > right)
        folds.append((order[keep[order]], test))
    return folds


def overlap_count(train: np.ndarray, test: np.ndarray, start: np.ndarray, end: np.ndarray) -> int:
    """Hitung baris latih yang menyentuh periode uji, tanpa jeda tambahan. Hasil yang diharapkan nol."""
    start, end = _spans(start, end)
    if not len(test) or not len(train):
        return 0
    return int(np.count_nonzero((start[train] <= end[test].max()) & (end[train] >= start[test].min())))
