"""Tipe hari dengan Gaussian Mixture: fitur per sesi (08.00 WITA), model, dan elips.

Profil TPO / Volume Profile memakai aturan yang sama dengan ``Ultra_TPO`` (jalur OHLCV),
tetapi hanya hasil akhirnya, tanpa garis developing, agar ribuan hari tetap cepat.
Kesamaannya dijaga oleh ``tests/test_day_types.py``.
"""
from __future__ import annotations

from collections import defaultdict

import numpy as np
import pandas as pd

from numora_quant._quant_core_calculation._1_data_n_research.features._tpo_compute import (
    Generate_Value_Area,
    get_row_size,
)

GROUPS: dict[str, list[str]] = {
    "Bentuk candle": ["body", "upper_wick", "lower_wick"],
    "Range": ["log_range"],
    "Volume": ["rel_volume"],
    "Delta": ["delta_ratio", "cvd_close"],
    "TPO": ["tpo_poc_pos", "tpo_va_width", "ib_ratio"],
    "Volume Profile": ["vp_poc_pos", "vp_va_width"],
    "Candle kemarin": ["prev_pos"],
}
LABELS = {
    "body": "Body / range", "upper_wick": "Wick atas", "lower_wick": "Wick bawah",
    "log_range": "Range (log)", "rel_volume": "Volume relatif (log)",
    "delta_ratio": "Delta / volume", "cvd_close": "Posisi CVD akhir",
    "tpo_poc_pos": "Posisi TPO POC", "tpo_va_width": "Lebar VA TPO", "ib_ratio": "Initial balance",
    "vp_poc_pos": "Posisi VPOC", "vp_va_width": "Lebar VA volume",
    "prev_pos": "Close vs candle kemarin",
}
# panduan baca tabel rata-rata; harus sejalan dengan rumus di day_features
GUIDE = {
    "body": "(close - open) / range, dari -1 sampai 1. Positif = hijau, negatif = merah, dekat 0 = doji.",
    "upper_wick": "Porsi sumbu atas dari range (0 sampai 1). Besar = harga ditolak dari atas.",
    "lower_wick": "Porsi sumbu bawah dari range (0 sampai 1). Besar = harga ditolak dari bawah.",
    "log_range": "ln(range / open). Makin dekat 0 makin lebar: -3,0 sekitar 5%, -3,5 sekitar 3%.",
    "rel_volume": "ln(volume / median 20 hari sebelumnya). 0 = normal, +0,7 sekitar 2x, -0,7 sekitar separuh.",
    "delta_ratio": "(taker beli - taker jual) / volume. 0,03 = beli agresif lebih banyak 3% dari volume.",
    "cvd_close": "Letak CVD penutupan di rentang CVD hari itu. 1 = ditutup di puncak, 0 = di dasar.",
    "tpo_poc_pos": "Letak TPO POC di range harga. 0 = di low, 0,5 = tengah, 1 = di high.",
    "tpo_va_width": "Lebar value area TPO 70% dibanding range. Kecil = waktu menumpuk di area sempit.",
    "ib_ratio": "Range 1 jam pertama (08.00-09.00 WITA) / range hari. Kecil = ekstensi jauh dari IB.",
    "vp_poc_pos": "Letak harga bervolume terbesar di range. 0 = di low, 1 = di high.",
    "vp_va_width": "Lebar value area volume 70% dibanding range. Kecil = volume menumpuk.",
    "prev_pos": "Letak close terhadap candle kemarin. Di atas 1 = di atas high kemarin, 0 sampai 1 = dalam range, "
                "di bawah 0 = di bawah low kemarin. Dibatasi -1 sampai 2.",
}
VOLUME_WINDOW = 20      # hari sebelumnya untuk volume relatif
MIN_BARS = 1400         # hari dengan data 1m kurang dari ini dilewati
Z_CLIP = 5.0            # hari ekstrem tidak boleh membentuk kelompok sendirian


def profiles(df: pd.DataFrame, row_size: int, period_min: int, va_percent: int) -> dict:
    """POC / VAH / VAL akhir TPO dan Volume Profile satu sesi."""
    bracket = df["datetime"].dt.floor(f"{int(period_min)}min")
    upper = (np.ceil(df["high"].to_numpy() / row_size) * row_size).astype(np.int64)
    lower = (np.ceil(df["low"].to_numpy() / row_size) * row_size).astype(np.int64)
    volume = df["volume"].to_numpy(dtype=float)

    visited: dict[int, set] = defaultdict(set)
    vp: dict[int, float] = defaultdict(float)
    vp_max, vp_poc = 0.0, 0
    for b, lo, up, vol in zip(bracket.array.asi8.tolist(), lower.tolist(), upper.tolist(), volume.tolist()):
        share = vol / ((up - lo) // row_size + 1)
        for x in range(lo, up + row_size, row_size):
            visited[x].add(b)
            vp[x] += share
            if vp[x] > vp_max:
                vp_max, vp_poc = vp[x], x

    tpo = {x: len(s) for x, s in visited.items()}
    top, mid = max(tpo.values()), (max(tpo) + min(tpo)) / 2
    tpo_poc = min((x for x, n in tpo.items() if n == top), key=lambda x: (abs(x - mid), x))
    tpo_vah, tpo_val = Generate_Value_Area(tpo, row_size, va_percent, tpo_poc)
    vp_vah, vp_val = Generate_Value_Area(dict(vp), row_size, va_percent, vp_poc)
    return dict(tpo_poc=tpo_poc, tpo_vah=tpo_vah, tpo_val=tpo_val,
                vp_poc=vp_poc, vp_vah=vp_vah, vp_val=vp_val)


def day_features(df: pd.DataFrame, symbol: str, ticks_per_row: int, period_min: int, va_percent: int) -> dict:
    """Fitur mentah satu sesi dari candle 1m (``datetime`` sudah WITA, urut)."""
    o, c = float(df["open"].iloc[0]), float(df["close"].iloc[-1])
    high, low = float(df["high"].max()), float(df["low"].min())
    rng = max(high - low, 1e-9)
    volume = float(df["volume"].sum())
    delta = (2 * df["taker_buy_base_asset_volume"] - df["volume"]).to_numpy(dtype=float)
    cvd = np.concatenate([[0.0], np.cumsum(delta)])
    cvd_rng = cvd.max() - cvd.min()
    first_hour = df[df["datetime"] < df["datetime"].iloc[0] + pd.Timedelta(minutes=60)]

    row = int(get_row_size(symbol, ticks_per_row))
    p = profiles(df, row, period_min, va_percent)
    # kotak level p menempati [p - row, p]: pusat POC di p - row/2
    position = lambda price: float(np.clip((price - row / 2 - low) / rng, 0, 1))
    width = lambda vah, val: float(np.clip((vah - val + row) / (rng + row), 0, 1))
    return {
        "open": o, "high": high, "low": low, "close": c, "volume": volume,
        "body": (c - o) / rng,
        "upper_wick": (high - max(o, c)) / rng,
        "lower_wick": (min(o, c) - low) / rng,
        "log_range": float(np.log(rng / o)),
        "delta_ratio": float(delta.sum() / volume) if volume else 0.0,
        "cvd_close": float((cvd[-1] - cvd.min()) / cvd_rng) if cvd_rng else 0.5,
        "tpo_poc_pos": position(p["tpo_poc"]),
        "tpo_va_width": width(p["tpo_vah"], p["tpo_val"]),
        "ib_ratio": float((first_hour["high"].max() - first_hour["low"].min()) / rng),
        "vp_poc_pos": position(p["vp_poc"]),
        "vp_va_width": width(p["vp_vah"], p["vp_val"]),
    }


def add_relative_volume(days: pd.DataFrame) -> pd.DataFrame:
    """Volume dibanding median hari-hari SEBELUMNYA (tidak memakai masa depan)."""
    days = days.sort_values("date").reset_index(drop=True)
    past = days["volume"].shift(1).rolling(VOLUME_WINDOW, min_periods=5).median()
    days["rel_volume"] = np.log(days["volume"] / past)
    return days


PREV_ABOVE, PREV_INSIDE, PREV_BELOW = "Di atas high", "Dalam range", "Di bawah low"
PREV_KINDS = (PREV_ABOVE, PREV_INSIDE, PREV_BELOW)


def add_prev_candle(days: pd.DataFrame) -> pd.DataFrame:
    """Letak close di range candle KEMARIN: 0 = low kemarin, 1 = high kemarin.

    Hari tanpa data tanggal sebelumnya (celah data) dikosongkan.
    """
    days = days.sort_values("date").reset_index(drop=True)
    yesterday = pd.to_datetime(days["date"]).diff().dt.days == 1
    high, low = days["high"].shift(1), days["low"].shift(1)
    rng = (high - low).where(lambda r: r > 0)
    days["prev_pos"] = ((days["close"] - low) / rng).clip(-1, 2).where(yesterday)
    return days


def prev_kind(pos: pd.Series) -> pd.Series:
    """Kategori dari ``prev_pos``; tepat di high / low kemarin dihitung dalam range."""
    kind = np.select([pos > 1, pos < 0, pos.notna()], [PREV_ABOVE, PREV_BELOW, PREV_INSIDE], default="")
    return pd.Series(kind, index=pos.index)


def mark_largest(rows: list[list[str]]) -> list[list[list[str]]]:
    """Tiap sel jadi [teks, "1" bila terbesar di kolomnya]. Kolom pertama (nomor) dilewati.

    Dibandingkan menurut angka yang tampil, jadi nilai kembar ikut ditandai;
    kolom yang semua nilainya sama tidak ditandai.
    """
    out = [[[cell, ""] for cell in row] for row in rows]
    for col in range(1, len(rows[0]) if rows else 0):
        values = {i: float(row[col].rstrip("%")) for i, row in enumerate(rows) if row[col] != "-"}
        if len(set(values.values())) < 2:
            continue
        top = max(values.values())
        for i, v in values.items():
            if v == top:
                out[i][col][1] = "1"
    return out


def fit_day_types(days: pd.DataFrame, features: list[str], year_from: int, year_to: int,
                  n_clusters: int = 0, seed: int = 42) -> dict:
    """Latih GMM pada tahun latih saja, lalu terapkan ke semua hari.

    n_clusters 0 = dipilih otomatis (BIC terendah, 2..10).
    """
    from sklearn.metrics import adjusted_rand_score
    from sklearn.mixture import GaussianMixture

    if len(features) < 2:
        raise ValueError("Pilih minimal 2 fitur.")
    data = days.dropna(subset=features).reset_index(drop=True)
    years = data["date"].str[:4].astype(int)
    train_mask = ((years >= year_from) & (years <= year_to)).to_numpy()
    train = data.loc[train_mask, features].to_numpy(dtype=float)
    if len(train) < max(60, 10 * (n_clusters or 2)):
        raise ValueError(f"Data latih terlalu sedikit: {len(train)} hari.")
    mean, std = train.mean(axis=0), train.std(axis=0)
    std[std == 0] = 1.0
    scale = lambda X: np.clip((X - mean) / std, -Z_CLIP, Z_CLIP)
    z_train, z_all = scale(train), scale(data[features].to_numpy(dtype=float))

    def model(k, s, n_init=5):
        return GaussianMixture(n_components=k, covariance_type="full", reg_covar=1e-4,
                               n_init=n_init, random_state=s).fit(z_train)

    bic = {}
    if n_clusters:
        best = model(n_clusters, seed)
        bic[n_clusters] = float(best.bic(z_train))
    else:
        fits = {k: model(k, seed) for k in range(2, 11) if len(z_train) >= 10 * k}
        bic = {k: float(m.bic(z_train)) for k, m in fits.items()}
        best = fits[min(bic, key=bic.get)]

    order = np.argsort(-best.weights_, kind="stable")          # kelompok 1 = terbesar
    proba = best.predict_proba(z_all)[:, order]
    labels = proba.argmax(axis=1)
    # kestabilan: seberapa sama hasilnya bila titik awal (seed) diganti
    others = [model(len(order), seed + i).predict(z_all) for i in (1, 2, 3)]
    stability = float(np.mean([adjusted_rand_score(labels, other) for other in others]))

    out = data.copy()
    out["cluster"] = labels
    out["prob"] = proba.max(axis=1)
    out["train"] = train_mask
    for i in range(proba.shape[1]):
        out[f"p{i}"] = proba[:, i]

    # PCA dari data latih, untuk menggambar di 2 dimensi
    center = z_train.mean(axis=0)
    _, s, vt = np.linalg.svd(z_train - center, full_matrices=False)
    axes = vt[:2]
    out["pc1"], out["pc2"] = ((z_all - center) @ axes.T).T
    return {
        "days": out, "features": list(features), "k": len(order), "bic": bic, "stability": stability,
        "mean": mean, "std": std, "center": center, "axes": axes,
        "explained": (s[:2] ** 2 / (s ** 2).sum()).tolist(),
        "means": best.means_[order], "covs": best.covariances_[order],
    }


def projected_gaussians(result: dict, x: str = "", y: str = "") -> list[tuple[np.ndarray, np.ndarray]]:
    """(pusat, kovarians 2x2) tiap kelompok pada bidang gambar.

    x & y kosong = bidang PCA; selain itu dua fitur dalam satuan aslinya.
    """
    features = result["features"]
    if x and y:
        A = np.zeros((2, len(features)))
        A[0, features.index(x)] = result["std"][features.index(x)]
        A[1, features.index(y)] = result["std"][features.index(y)]
        offset = np.array([result["mean"][features.index(x)], result["mean"][features.index(y)]])
    else:
        A = result["axes"]
        offset = -A @ result["center"]
    return [(A @ m + offset, A @ c @ A.T) for m, c in zip(result["means"], result["covs"])]


def ellipse(center: np.ndarray, cov: np.ndarray, sigma: float, points: int = 72) -> tuple[list, list]:
    values, vectors = np.linalg.eigh(cov)
    t = np.linspace(0, 2 * np.pi, points)
    circle = np.stack([np.cos(t), np.sin(t)])
    xy = vectors @ np.diag(np.sqrt(np.clip(values, 0, None)) * sigma) @ circle + center[:, None]
    return xy[0].tolist(), xy[1].tolist()
