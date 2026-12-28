"""Prediksi volatilitas session berikutnya: besar range (HAR-X + LightGBM) dan area harga (LightGBM kuantil).

Semua prediksi dihitung maju (walk-forward): tiap awal bulan model dilatih ulang hanya dari session yang
hasil besoknya sudah diketahui. Yang diprediksi adalah BESAR gerakan, bukan arah.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

DAYS = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
USUAL, HARX, LGBM, BLEND = "Tanpa ML", "HAR-X", "LightGBM", "Perkiraan"
MODELS = (USUAL, HARX, LGBM, BLEND)
MIN_TRAIN = 300


# ------------------------------------------------------------------ data harian
def session_row(df: pd.DataFrame) -> dict:
    """Ringkasan satu session dari candle 1 menit (urut waktu, mulai 08.00 WITA)."""
    o, h, l, c = (df[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close"))
    r = np.diff(np.log(c[4::5]))                                  # return 5 menit
    return {
        "open": o[0], "high": h.max(), "low": l.min(), "close": c[-1], "volume": float(df["volume"].sum()),
        "rv": float((r ** 2).sum()), "rv_down": float((r[r < 0] ** 2).sum()),
        "bv": float(np.pi / 2 * np.abs(r[1:] * r[:-1]).sum()),    # variasi tanpa lompatan
    }


def add_columns(days: pd.DataFrame) -> pd.DataFrame:
    """Kolom log dan nama hari. Tanggal yang bolong disisipkan kosong agar "besok" selalu tepat 1 hari."""
    days = days.assign(date=pd.to_datetime(days["date"])).sort_values("date").set_index("date").asfreq("D")
    bad = ~((days["rv"] > 0) & (days["high"] > days["low"]) & (days["volume"] > 0) & (days["bv"] > 0))
    days.loc[bad] = np.nan
    days = days.reset_index()
    days["lr"] = np.log((days["high"] - days["low"]) / days["open"])
    days["lrv"] = 0.5 * np.log(days["rv"])
    days["ret"] = days["close"] / days["open"] - 1
    days["up"], days["down"] = days["high"] / days["open"] - 1, 1 - days["low"] / days["open"]
    reach = days[["up", "down"]].max(axis=1)                      # paling jauh dari harga awal, sisi mana pun
    days["le"] = np.log(reach.where(reach > 0))
    days["wd"] = days["date"].dt.dayofweek
    return days


def features(days: pd.DataFrame) -> pd.DataFrame:
    """Fitur yang sudah diketahui saat close session. ``d_*`` = nama hari session BERIKUTNYA."""
    X = pd.DataFrame(index=days.index)
    for name, s in (("v", days["lrv"]), ("r", days["lr"])):
        X[f"{name}1"] = s
        X[f"{name}7"] = s.rolling(7, min_periods=5).mean()
        X[f"{name}30"] = s.rolling(30, min_periods=20).mean()
    for k in range(1, 7):                                         # Senin = pembanding, 6 dummy sisanya
        X[f"d_{k}"] = ((days["wd"] + 1) % 7 == k).astype(float)
    rng = days["high"] - days["low"]
    past = days["volume"].shift(1).rolling(20, min_periods=5).median()
    X["jump"] = np.log(days["rv"] / days["bv"])
    X["down"] = days["rv_down"] / days["rv"]
    X["ret"], X["aret"] = days["ret"], days["ret"].abs()
    X["vol"] = np.log((days["volume"] / past).clip(lower=1e-3))
    X["edge"] = ((days["close"] - days["low"]) / rng - 0.5).abs()
    X["vov"] = days["lrv"].rolling(20, min_periods=15).std()
    X["wide"] = days["lr"] - days["lr"].rolling(20, min_periods=15).median()
    return X


def weekday_level(s: pd.Series, wd: pd.Series, weeks: int) -> pd.Series:
    """Rata-rata ``weeks`` kejadian SEBELUMNYA pada nama hari yang sama (hari itu sendiri tidak ikut)."""
    return s.groupby(wd).transform(lambda v: v.shift(1).rolling(weeks, min_periods=min(20, weeks)).mean())


def weekday_pattern(s: pd.Series, wd: pd.Series, weeks: int) -> list[float]:
    """Kelipatan tiap nama hari terhadap rata-rata mingguan, dari ``weeks`` minggu terakhir."""
    level = np.array([s[wd == k].dropna().tail(weeks).mean() for k in range(7)])
    return np.exp(level - level.mean()).tolist()


# ------------------------------------------------------------------ prediksi
def _ols(X: np.ndarray, y: np.ndarray, X_new: np.ndarray) -> np.ndarray:
    beta = np.linalg.lstsq(np.c_[np.ones(len(X)), X], y, rcond=None)[0]
    return np.c_[np.ones(len(X_new)), X_new] @ beta


def quantile_engine() -> str:
    try:
        import lightgbm                                            # noqa: F401
        return "LightGBM"
    except (ImportError, OSError):                                 # OSError: libomp belum ada di macOS
        return "scikit-learn"


def _quantile(X, y, X_new, q: float, engine: str) -> np.ndarray:
    """Gradient boosting dengan target kuantil ``q``. Tanpa LightGBM dipakai versi scikit-learn."""
    if engine == "LightGBM":
        from lightgbm import LGBMRegressor
        model = LGBMRegressor(objective="quantile", alpha=q, n_estimators=200, learning_rate=0.03, num_leaves=8,
                              min_child_samples=40, reg_lambda=5, subsample=0.8, subsample_freq=1,
                              colsample_bytree=0.7, verbose=-1, n_jobs=1, random_state=42)
    else:
        from sklearn.ensemble import HistGradientBoostingRegressor
        model = HistGradientBoostingRegressor(loss="quantile", quantile=q, max_iter=200, learning_rate=0.03,
                                              max_leaf_nodes=8, min_samples_leaf=40, l2_regularization=5,
                                              early_stopping=False, random_state=42)
    return model.fit(X, y).predict(X_new)


def month_starts(days: pd.DataFrame, year_from: int) -> list[tuple[int, int]]:
    """(baris pertama, baris sesudah terakhir) tiap bulan mulai ``year_from``."""
    month = days["date"].dt.to_period("M")
    rows = pd.Series(days.index, index=days.index)[days["date"].dt.year >= year_from]
    return [(int(g.iloc[0]), int(g.iloc[-1]) + 1) for _, g in rows.groupby(month[rows.index])]


def usual_range(days: pd.DataFrame, weeks: int) -> pd.Series:
    """Pembanding tanpa ML: rata-rata log range ``weeks`` kejadian terakhir di nama hari session berikutnya."""
    s = pd.concat([days["lr"], pd.Series([np.nan])], ignore_index=True)
    wd = pd.concat([days["wd"], pd.Series([(days["wd"].iloc[-1] + 1) % 7])], ignore_index=True)
    return pd.Series(weekday_level(s, wd, weeks).to_numpy()[1:], index=days.index)


def predict(days: pd.DataFrame, year_from: int, inner: float, outer: float, train_days: int, weeks: int = 52,
            engine: str = "") -> pd.DataFrame:
    """Prediksi session berikutnya, per session mulai ``year_from``. Semua kolom dalam log.

    actual, tiap nama MODELS : range (high - low) / open
    reach, inner, outer      : jarak terjauh dari harga awal; ``inner`` 0,5 = separuh session tidak melewatinya
    Baris terakhir belum punya actual dan reach: itulah prediksi besok.
    """
    X, engine = features(days), engine or quantile_engine()
    harx = ["v1", "v7", "v30"] + [c for c in X if c.startswith("d_")]
    target, reach = days["lr"].shift(-1).to_numpy(), days["le"].shift(-1).to_numpy()
    usable = X.notna().all(axis=1).to_numpy()
    known = usable & ~np.isnan(target) & ~np.isnan(reach)
    out = pd.DataFrame(np.nan, index=days.index, columns=["actual", *MODELS, "reach", "inner", "outer"])
    out["actual"], out["reach"], out[USUAL] = target, reach, usual_range(days, weeks)
    for first, end in month_starts(days, year_from):
        # target baris ``first - 1`` baru diketahui saat close session pertama bulan itu: tidak dipakai
        past = np.flatnonzero(known[:max(first - 1, 0)])
        rows = np.arange(first, end)[usable[first:end]]
        if len(past) < MIN_TRAIN or not len(rows):
            continue
        recent = past[past >= first - train_days]
        if len(recent) < MIN_TRAIN:
            recent = past[-MIN_TRAIN:]
        out.loc[rows, HARX] = _ols(X[harx].to_numpy()[recent], target[recent], X[harx].to_numpy()[rows])
        out.loc[rows, LGBM] = _quantile(X.iloc[past], target[past], X.iloc[rows], 0.5, engine)
        area = np.sort([_quantile(X.iloc[past], reach[past], X.iloc[rows], q, engine) for q in (inner, outer)], axis=0)
        out.loc[rows, ["inner", "outer"]] = area.T                # batas dalam tidak boleh melewati batas luar
    out[BLEND] = (out[HARX] + out[LGBM]) / 2
    return out


def score(pred: pd.DataFrame, days: pd.DataFrame) -> list[dict]:
    """Ketepatan per periode ("Semua", lalu tiap tahun).

    r2 dan miss per model; isi area; dan seberapa sering SATU sisi (atas saja / bawah saja) tersentuh.
    """
    done = pred.dropna()
    years = days["date"].dt.year[done.index]
    sides = days[["up", "down"]].shift(-1)
    out = []
    for name, index in [("Semua", done.index)] + [(str(y), g.index) for y, g in done.groupby(years)]:
        p, side = done.loc[index], sides.loc[index]
        spread = ((p["actual"] - p["actual"].mean()) ** 2).sum()
        touch = {k: float(np.mean([(side[c] >= np.exp(p[k])).mean() for c in side])) for k in ("inner", "outer")}
        out.append({
            "period": name, "n": len(p), "touch": touch,
            "inside": {k: float((p["reach"] <= p[k]).mean()) for k in ("inner", "outer")},
            "r2": {m: float(1 - ((p["actual"] - p[m]) ** 2).sum() / spread) if len(p) > 20 else np.nan for m in MODELS},
            "miss": {m: float((np.exp(p["actual"]) - np.exp(p[m])).abs().mean()) for m in MODELS}})
    return out
