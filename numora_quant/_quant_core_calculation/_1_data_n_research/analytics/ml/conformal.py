"""Kalibrasi conformal untuk batas atas (misalnya area harga 90%).

Kegunaan: model kuantil bilang "90% session tidak akan bergerak lebih jauh dari batas ini". Janji itu bisa
meleset saat pasar berubah. Conformal menggeser batasnya berdasarkan seberapa sering dan seberapa jauh batas
itu meleset belakangan ini, sehingga isi area mendekati angka yang dijanjikan.

Cara kerja: untuk tiap session, kumpulkan selisih (kejadian - batas) dari session-session sebelumnya yang
hasilnya sudah diketahui, ambil kuantilnya, lalu tambahkan ke batas hari itu. Tidak ada data masa depan.

Batasan: jaminannya berlaku rata-rata dan mengandaikan kesalahan yang lalu mirip dengan yang akan datang.
Saat pasar berubah mendadak, batasnya terlambat menyesuaikan.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd


def conformal_upper(
    pred: pd.Series | np.ndarray,
    actual: pd.Series | np.ndarray,
    *,
    level: float,
    window: int | None = 250,
    min_scores: int = 100,
) -> pd.DataFrame:
    """Geser batas atas `pred` supaya kira-kira `level` bagian kejadian jatuh di bawahnya.

    Baris i berisi tebakan untuk session i+1 dan `actual[i]` adalah hasil session i+1, yang baru diketahui
    saat session i+1 tutup. Jadi koreksi untuk baris i hanya memakai baris 0 sampai i-1.

    Args:
        pred: Batas atas dari model (boleh dalam log).
        actual: Kejadian sebenarnya, satuan sama dengan `pred`.
        level: Isi area yang diinginkan, misalnya 0,9.
        window: Hanya `window` selisih terakhir yang dipakai. Kosong = semua yang ada.
        min_scores: Di bawah jumlah ini batas tidak digeser (koreksi 0) dan ditandai belum terkalibrasi.

    Returns:
        Tabel berkolom `bound` (batas terkoreksi), `correction`, `n_scores`, `calibrated`.
    """
    if not 0.0 < level < 1.0:
        raise ValueError("level harus di antara 0 dan 1")
    if window is not None and window < 1:
        raise ValueError("window minimal 1")
    if min_scores < 1:
        raise ValueError("min_scores minimal 1")
    p = np.asarray(pred, dtype=float)
    a = np.asarray(actual, dtype=float)
    if p.shape != a.shape:
        raise ValueError("Panjang pred dan actual harus sama.")
    score = a - p
    n_rows = p.size
    correction = np.zeros(n_rows)
    counts = np.zeros(n_rows, dtype=int)
    calibrated = np.zeros(n_rows, dtype=bool)
    seen: list[float] = []
    for i in range(n_rows):
        # `seen` berisi selisih baris 0..i-1 yang sah.
        recent = seen if window is None else seen[-window:]
        counts[i] = len(recent)
        if len(recent) >= min_scores:
            ordered = np.sort(np.asarray(recent))
            rank = math.ceil((len(recent) + 1) * level)
            correction[i] = ordered[min(rank, len(recent)) - 1]
            calibrated[i] = True
        if np.isfinite(score[i]):
            seen.append(float(score[i]))
    index = pred.index if isinstance(pred, pd.Series) else pd.RangeIndex(n_rows)
    return pd.DataFrame(
        {"bound": p + correction, "correction": correction, "n_scores": counts, "calibrated": calibrated},
        index=index,
    )
