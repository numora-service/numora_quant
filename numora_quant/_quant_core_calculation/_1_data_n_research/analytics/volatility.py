"""Prediksi volatilitas session berikutnya: HAR, HAR-X, LightGBM kuantil, rezim HMM, dan session mirip (DTW).

Semua prediksi dihitung maju (walk-forward): tiap awal bulan model dilatih ulang hanya dari session yang
hasil besoknya sudah diketahui. Yang diprediksi adalah BESAR gerakan, bukan arah.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TARGETS = {"Range": "lr", "Volatilitas": "lrv"}        # pilihan di layar -> kolom log
DAYS = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
HAR, HARX, LGBM, BLEND = "HAR biasa", "HAR-X", "LightGBM", "Gabungan"
MODELS = (HAR, HARX, LGBM, BLEND)
STATES = ("Sempit", "Normal", "Lebar")
STATE_REFIT = 3         # HMM dilatih ulang tiap 3 bulan
BLOCKS = 48             # jalur volatilitas dalam satu session: 48 blok 30 menit
DTW_BAND = 4            # jam boleh bergeser paling banyak 4 blok (2 jam)
MIN_TRAIN = 300


# ------------------------------------------------------------------ data harian
def session_row(df: pd.DataFrame) -> dict:
    """Ringkasan satu session dari candle 1 menit (urut waktu, mulai 08.00 WITA)."""
    o, h, l, c = (df[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close"))
    r = np.diff(np.log(c[4::5]))                                  # return 5 menit
    block = np.minimum(np.arange(len(df)) * BLOCKS // len(df), BLOCKS - 1)
    parts = pd.DataFrame({"h": h, "l": l}).groupby(block).agg({"h": "max", "l": "min"})
    return {
        "open": o[0], "high": h.max(), "low": l.min(), "close": c[-1], "volume": float(df["volume"].sum()),
        "rv": float((r ** 2).sum()), "rv_down": float((r[r < 0] ** 2).sum()),
        "bv": float(np.pi / 2 * np.abs(r[1:] * r[:-1]).sum()),    # variasi tanpa lompatan
        "path": np.log(np.log(parts["h"] / parts["l"]).clip(lower=1e-5)).round(5).tolist(),
    }


def add_columns(days: pd.DataFrame) -> pd.DataFrame:
    """Kolom log dan nama hari. Tanggal yang bolong disisipkan kosong agar "besok" selalu tepat 1 hari."""
    days = days.assign(date=pd.to_datetime(days["date"])).sort_values("date").set_index("date").asfreq("D")
    bad = ~((days["rv"] > 0) & (days["high"] > days["low"]) & (days["volume"] > 0) & (days["bv"] > 0))
    days.loc[bad, [c for c in days if c != "path"]] = np.nan
    days = days.reset_index()
    days["lr"] = np.log((days["high"] - days["low"]) / days["open"])
    days["lrv"] = 0.5 * np.log(days["rv"])
    days["ret"] = days["close"] / days["open"] - 1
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


def predict(days: pd.DataFrame, target: str, year_from: int, low: float, high: float, train_days: int,
            engine: str = "", on_step=None) -> pd.DataFrame:
    """Prediksi log target session berikutnya, per session mulai ``year_from``.

    Kolom: actual, tiap nama MODELS, low, high. Baris terakhir belum punya actual: itulah prediksi besok.
    """
    X, y, engine = features(days), days[target].shift(-1), engine or quantile_engine()
    har = ["v1", "v7", "v30"]
    harx = har + [c for c in X if c.startswith("d_")]
    usable = X.notna().all(axis=1).to_numpy()
    known = usable & y.notna().to_numpy()
    out = pd.DataFrame(np.nan, index=days.index, columns=["actual", *MODELS, "low", "high"])
    out["actual"] = y
    months = month_starts(days, year_from)
    for step, (first, end) in enumerate(months, 1):
        # target baris ``first - 1`` baru diketahui saat close session pertama bulan itu: tidak dipakai
        past = np.flatnonzero(known[:max(first - 1, 0)])
        rows = np.arange(first, end)[usable[first:end]]
        if len(past) < MIN_TRAIN or not len(rows):
            continue
        recent = past[past >= first - train_days] if train_days else past
        if len(recent) < MIN_TRAIN:
            recent = past[-MIN_TRAIN:]
        values = y.to_numpy()
        out.loc[rows, HAR] = _ols(X[har].to_numpy()[past], values[past], X[har].to_numpy()[rows])
        out.loc[rows, HARX] = _ols(X[harx].to_numpy()[recent], values[recent], X[harx].to_numpy()[rows])
        bands = np.sort([_quantile(X.iloc[past], values[past], X.iloc[rows], q, engine)
                         for q in (low, 0.5, high)], axis=0)       # kuantil tidak boleh terbalik
        out.loc[rows, ["low", LGBM, "high"]] = bands.T
        if on_step:
            on_step(step, len(months))
    out[BLEND] = (out[HARX] + out[LGBM]) / 2
    return out


def score(pred: pd.DataFrame, years: pd.Series) -> list[dict]:
    """Ketepatan per model dan periode: R2 (log), selisih rata-rata dalam nilai asli, isi pita."""
    done = pred.dropna()
    groups = [("Semua", done.index)] + [(str(y), g.index) for y, g in done.groupby(years[done.index])]
    out = []
    for name, index in groups:
        part = done.loc[index]
        spread = ((part["actual"] - part["actual"].mean()) ** 2).sum()
        inside = part["actual"].between(part["low"], part["high"]).mean()
        out.append({"period": name, "n": len(part), "inside": float(inside),
                    "r2": {m: float(1 - ((part["actual"] - part[m]) ** 2).sum() / spread) if len(part) > 20 else np.nan
                           for m in MODELS},
                    "miss": {m: float((np.exp(part["actual"]) - np.exp(part[m])).abs().mean()) for m in MODELS}})
    return out


# ------------------------------------------------------------------ rezim HMM
def _emission(z: np.ndarray, mean: np.ndarray, var: np.ndarray) -> np.ndarray:
    logp = -0.5 * (np.log(2 * np.pi * var) + (z[:, None] - mean) ** 2 / var)
    return logp


def _forward(logp: np.ndarray, start: np.ndarray, trans: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """Peluang state tiap hari memakai data SAMPAI hari itu saja, penskala, dan log-likelihood."""
    peak = logp.max(axis=1, keepdims=True)
    like = np.exp(logp - peak)
    alpha, scale = np.empty_like(like), np.empty(len(like))
    current = start * like[0]
    for t in range(len(like)):
        if t:
            current = (current @ trans) * like[t]
        scale[t] = current.sum()
        current = current / scale[t]
        alpha[t] = current
    return alpha, scale, float(np.log(scale).sum() + peak.sum())


def fit_hmm(z: np.ndarray, model: tuple | None = None, k: int = 3, max_iter: int = 200, tol: float = 1e-2) -> tuple:
    """Gaussian HMM satu fitur (Baum-Welch). State diurutkan dari rata-rata terkecil.

    ``model`` = hasil periode sebelumnya sebagai titik awal, supaya arti state tidak berganti.
    """
    if model is None:
        cut = np.array_split(np.sort(z), k)
        mean, var = np.array([c.mean() for c in cut]), np.full(k, z.var() / 2)
        start, trans = np.full(k, 1 / k), np.full((k, k), 0.1 / (k - 1)) + np.eye(k) * (0.9 - 0.1 / (k - 1))
    else:
        start, trans, mean, var = model
    before = -np.inf
    for _ in range(max_iter):
        logp = _emission(z, mean, var)
        alpha, scale, total = _forward(logp, start, trans)
        like = np.exp(logp - logp.max(axis=1, keepdims=True))
        beta = np.ones_like(like)
        for t in range(len(z) - 2, -1, -1):
            beta[t] = trans @ (like[t + 1] * beta[t + 1]) / scale[t + 1]
        gamma = alpha * beta
        gamma /= gamma.sum(axis=1, keepdims=True)
        pairs = trans * (alpha[:-1].T @ (like[1:] * beta[1:] / scale[1:, None]))
        start, trans = gamma[0], pairs / pairs.sum(axis=1, keepdims=True)
        weight = gamma.sum(axis=0)
        mean = gamma.T @ z / weight
        var = np.maximum((gamma * (z[:, None] - mean) ** 2).sum(axis=0) / weight, 1e-3)
        if total - before < tol:
            break
        before = total
    order = np.argsort(mean)
    return start[order], trans[np.ix_(order, order)], mean[order], var[order]


def regimes(days: pd.DataFrame, year_from: int, weeks: int) -> pd.DataFrame:
    """Rezim range per session setelah pola nama hari dibuang.

    Kolom: rel (log range dibanding biasanya di hari itu), state, p0..p2 (hari ini), next0..next2 (besok).
    Label memakai peluang maju (forward); peluang halus (smoothed) mengintip masa depan dan tidak dipakai.
    """
    rel = days["lr"] - weekday_level(days["lr"], days["wd"], weeks)
    out = pd.DataFrame({"rel": rel, "state": np.nan}, index=days.index)
    out[[f"{a}{i}" for a in ("p", "next") for i in range(3)]] = np.nan
    valid, model = rel.dropna(), None
    for first, end in month_starts(days, year_from)[::STATE_REFIT]:
        train = valid[valid.index < first].to_numpy()
        if len(train) < MIN_TRAIN:
            continue
        model = fit_hmm(train, model)
        start, trans, mean, var = model
        alpha, _, _ = _forward(_emission(valid.to_numpy(), mean, var), start, trans)
        rows = valid.index >= first                                # ditimpa oleh model periode berikutnya
        out.loc[valid.index[rows], ["p0", "p1", "p2"]] = alpha[rows]
        out.loc[valid.index[rows], ["next0", "next1", "next2"]] = alpha[rows] @ trans
    seen = out["p0"].notna()
    out.loc[seen, "state"] = out.loc[seen, ["p0", "p1", "p2"]].to_numpy().argmax(axis=1)
    return out


def panic(days: pd.DataFrame, state: pd.Series, drop_pct: float) -> pd.Series:
    """Tanda terpisah dari HMM: rezim Lebar dan session itu turun minimal ``drop_pct`` persen."""
    return (state == 2) & (days["ret"] <= -abs(drop_pct) / 100)


def regime_table(days: pd.DataFrame, reg: pd.DataFrame, drop_pct: float) -> list[list[str]]:
    after, stay = reg["rel"].shift(-1), reg["state"].shift(-1)
    masks = [(name, reg["state"] == i, i) for i, name in enumerate(STATES)]
    masks.append((f"Panic (Lebar, turun >= {abs(drop_pct):g}%)", panic(days, reg["state"], drop_pct), 2))
    rows, total = [], int(reg["state"].notna().sum())
    for name, mask, i in masks:
        n = int(mask.sum())
        if not n:
            rows.append([name, "0"] + ["-"] * 6)
            continue
        follow = stay[mask].dropna()
        rows.append([name, str(n), f"{n / total:.0%}", f"{np.exp(reg['rel'][mask].median()):.2f}x",
                     f"{np.exp(after[mask].median()):.2f}x", f"{(follow == i).mean():.0%}" if len(follow) else "-",
                     f"{(days['ret'][mask] < 0).mean():.0%}", f"{(days['wd'][mask] >= 5).mean():.0%}"])
    return rows


# ------------------------------------------------------------------ session mirip
def dtw_distance(query: np.ndarray, others: np.ndarray, band: int = DTW_BAND) -> np.ndarray:
    """Jarak DTW satu jalur ke banyak jalur sekaligus; titik boleh bergeser paling banyak ``band``."""
    n, m = others.shape
    previous = np.full((n, m + 1), np.inf)
    previous[:, 0] = 0.0
    for i in range(1, m + 1):
        current = np.full((n, m + 1), np.inf)
        for j in range(max(1, i - band), min(m, i + band) + 1):
            best = np.minimum(np.minimum(previous[:, j], previous[:, j - 1]), current[:, j - 1])
            current[:, j] = (query[i - 1] - others[:, j - 1]) ** 2 + best
        previous = current
    return np.sqrt(previous[:, m])


def similar(days: pd.DataFrame, row: int, count: int, same_day: bool = True) -> pd.DataFrame:
    """Session masa lalu dengan jalur volatilitas paling mirip session ``row``. Terdekat dulu."""
    empty = pd.DataFrame(columns=["row", "distance"])
    if not isinstance(days["path"].iloc[row], (list, np.ndarray)):
        return empty
    pool = [i for i in range(row) if isinstance(days["path"].iloc[i], (list, np.ndarray))
            and (not same_day or days["wd"].iloc[i] == days["wd"].iloc[row])]
    if not pool:
        return empty
    distance = dtw_distance(np.array(days["path"].iloc[row], dtype=float),
                            np.array([days["path"].iloc[i] for i in pool], dtype=float))
    order = np.argsort(distance, kind="stable")[:count]
    return pd.DataFrame({"row": np.array(pool)[order], "distance": distance[order]})
