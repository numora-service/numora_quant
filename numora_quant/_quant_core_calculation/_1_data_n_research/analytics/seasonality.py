"""Statistik seasonal dari candle harian. Murni pandas: dipakai UI sekarang, ML nanti.

Return = close/open - 1 (persen). Satu hari = 00:00 UTC = 08:00 WITA.
"""
from __future__ import annotations

from math import comb

import pandas as pd

WEEKDAYS = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def daily_returns(daily: pd.DataFrame) -> pd.DataFrame:
    """Kolom: date, open, close, ret, range (volatilitas %), year, month, weekday (0=Senin)."""
    df = daily.sort_values("datetime")
    date = pd.to_datetime(df["datetime"], utc=True).dt.tz_localize(None).dt.normalize()
    out = pd.DataFrame({"date": date, "open": df["open"].astype(float), "close": df["close"].astype(float)})
    out["range"] = (df["high"].astype(float) - df["low"].astype(float)) / out["open"] * 100
    out = out.drop_duplicates("date", keep="last").reset_index(drop=True)
    out["ret"] = (out["close"] / out["open"] - 1) * 100
    out["year"], out["month"] = out["date"].dt.year, out["date"].dt.month
    out["weekday"] = out["date"].dt.weekday
    return out


def period_returns(days: pd.DataFrame, by: str) -> pd.DataFrame:
    """``by`` = "year" atau "month". ``full`` False bila periodenya belum/tidak utuh."""
    keys = ["year"] if by == "year" else ["year", "month"]
    rows = []
    for key, g in days.groupby(keys):
        year = int(key[0])
        month = int(key[1]) if by == "month" else 1
        start = pd.Timestamp(year, month, 1)
        end = start + (pd.offsets.YearEnd(0) if by == "year" else pd.offsets.MonthEnd(0))
        full = g["date"].iloc[0] == start and g["date"].iloc[-1] == end and len(g) >= (end - start).days - 1
        rows.append({"year": year, "month": month, "days": len(g), "full": bool(full),
                     "ret": (g["close"].iloc[-1] / g["open"].iloc[0] - 1) * 100})
    return pd.DataFrame(rows, columns=["year", "month", "days", "full", "ret"])


def hourly_bars(minute: pd.DataFrame) -> pd.DataFrame:
    """1m -> per jam: datetime (UTC), range (%). Jam dengan < 50 menit data dibuang."""
    df = minute.drop_duplicates("datetime").sort_values("datetime")
    g = df.groupby(df["datetime"].dt.floor("h"))
    out = g.agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), n=("open", "size"))
    out = out[out["n"] >= 50]
    return pd.DataFrame({"datetime": out.index, "range": ((out["high"] - out["low"]) / out["open"] * 100).values})


def volatility(df: pd.DataFrame, by: str | list[str]) -> pd.DataFrame:
    """Rata-rata, median, dan jumlah sampel kolom ``range`` per kelompok."""
    return df.groupby(by)["range"].agg(mean="mean", median="median", n="size").reset_index()


def longest_streak(values, green: bool = True) -> int:
    best = run = 0
    for v in values:
        run = run + 1 if (v > 0) == green else 0
        best = max(best, run)
    return best


def binom_p(k: int, n: int, p: float) -> float:
    """p-value binomial dua sisi (eksak): seberapa mungkin hasil ini hanya kebetulan."""
    if n == 0 or not 0 < p < 1:
        return 1.0
    probs = [comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(n + 1)]
    return min(1.0, sum(x for x in probs if x <= probs[k] * (1 + 1e-9)))


def summarize(values, base_rate: float) -> dict:
    """``values`` = return (%) berurutan menurut waktu."""
    v = pd.Series(list(values), dtype=float)
    n, green = len(v), int((v > 0).sum())
    return {
        "n": n,
        "pct_green": 100 * green / n if n else 0.0,
        "pct_red": 100 * int((v < 0).sum()) / n if n else 0.0,
        "mean": float(v.mean()) if n else 0.0,
        "median": float(v.median()) if n else 0.0,
        "streak_green": longest_streak(v, True),
        "streak_red": longest_streak(v, False),
        "p": binom_p(green, n, base_rate),
    }
