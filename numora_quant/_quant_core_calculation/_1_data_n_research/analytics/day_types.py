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
    "Rasio candle": ["body", "log_upper_body", "log_lower_body", "log_wick_ratio",
                     "log_body_prev", "log_range_prev", "log_vol_body"],
    "Return": ["return_pct"],
    "Arah return": ["return_sign"],
    "Range": ["log_range"],
    "Volume": ["rel_volume"],
    "Delta": ["delta_ratio"],
    "Posisi CVD": ["cvd_close"],
    "Arah CVD": ["cvd_sign"],
    "TPO": ["tpo_poc_pos", "tpo_va_width", "ib_ratio"],
    "Volume Profile": ["vp_poc_pos", "vp_va_width"],
    "Candle kemarin": ["prev_pos"],
    "Developing TPO": ["dev_tpo_shift", "dev_tpo_travel"],
    "Developing Volume": ["dev_vp_shift", "dev_vp_travel"],
    "Developing Bullish Volume": ["dev_bull_shift", "dev_bull_travel"],
    "Developing Bearish Volume": ["dev_bear_shift", "dev_bear_travel"],
    "Level delta": ["delta_above_vah", "delta_below_val"],
}
LABELS = {
    "body": "Body / range", "log_upper_body": "Wick atas / body (log)",
    "log_lower_body": "Wick bawah / body (log)", "log_wick_ratio": "Wick atas / bawah (log)",
    "log_body_prev": "Body / body sebelumnya (log)", "log_range_prev": "Range / range sebelumnya (log)",
    "log_vol_body": "Volume / body (log)",
    "return_pct": "Return (close - open)", "return_sign": "Arah return (+ / 0 / -)", "log_range": "Range (log)", "rel_volume": "Volume relatif (log)",
    "delta_ratio": "Delta / volume", "cvd_close": "Posisi CVD akhir",
    "cvd_sign": "Arah CVD (+ / -)",
    "tpo_poc_pos": "Posisi TPO POC", "tpo_va_width": "Lebar VA TPO", "ib_ratio": "Initial balance",
    "vp_poc_pos": "Posisi VPOC", "vp_va_width": "Lebar VA volume",
    "prev_pos": "Close vs candle kemarin",
    "dev_tpo_shift": "Geser dev TPO POC", "dev_tpo_travel": "Gerak dev TPO POC",
    "dev_vp_shift": "Geser dev VPOC", "dev_vp_travel": "Gerak dev VPOC",
    "dev_bull_shift": "Geser dev Bull POC", "dev_bull_travel": "Gerak dev Bull POC",
    "dev_bear_shift": "Geser dev Bear POC", "dev_bear_travel": "Gerak dev Bear POC",
    "delta_above_vah": "Delta di atas VAH", "delta_below_val": "Delta di bawah VAL",
}
# panduan baca tabel rata-rata; harus sejalan dengan rumus di day_features
GUIDE = {
    "body": "(close - open) / range, dari -1 sampai 1. Positif = hijau, negatif = merah, dekat 0 = doji.",
    "log_upper_body": "Sumbu atas dibagi body (tabel: median). 2 = sumbu 2x body. Dibatasi 10.",
    "log_lower_body": "Sumbu bawah dibagi body (tabel: median). 2 = sumbu 2x body. Dibatasi 10.",
    "log_wick_ratio": "Sumbu atas dibagi sumbu bawah (median). Di atas 1 = penolakan dari atas lebih besar.",
    "log_body_prev": "Body dibanding body candle sebelumnya (median). Di atas 1 = lebih besar.",
    "log_range_prev": "Range dibanding range candle sebelumnya (median). Di bawah 1 = menyempit.",
    "log_vol_body": "Volume relatif dibagi body relatif terhadap 20 candle sebelumnya (median). 1 = biasa, "
                    "besar = volume banyak tetapi body kecil (kandidat penyerapan).",
    "return_pct": "RATA-RATA (close - open) / open semua candle di kelompok itu. Bukan batas minimal dan "
                  "bukan return candle berikutnya.",
    "return_sign": "Hanya arah candle: +1 hijau, 0 close = open, -1 merah. Besar geraknya diabaikan.",
    "log_range": "ln(range / open). Makin dekat 0 makin lebar: -3,0 sekitar 5%, -3,5 sekitar 3%.",
    "rel_volume": "ln(volume / median 20 hari sebelumnya). 0 = normal, +0,7 sekitar 2x, -0,7 sekitar separuh.",
    "delta_ratio": "(taker beli - taker jual) / volume. 0,03 = beli agresif lebih banyak 3% dari volume.",
    "cvd_close": "Letak CVD penutupan di rentang CVD hari itu. 1 = ditutup di puncak, 0 = di dasar.",
    "cvd_sign": "Hanya tanda CVD penutupan (sama dengan tanda delta session): +1 beli agresif lebih banyak, "
                "-1 jual lebih banyak. Besarnya diabaikan.",
    "tpo_poc_pos": "Letak TPO POC di range harga. 0 = di low, 0,5 = tengah, 1 = di high.",
    "tpo_va_width": "Lebar value area TPO 70% dibanding range. Kecil = waktu menumpuk di area sempit.",
    "ib_ratio": "Range 1 jam pertama (08.00-09.00 WITA) / range hari. Kecil = ekstensi jauh dari IB.",
    "vp_poc_pos": "Letak harga bervolume terbesar di range. 0 = di low, 1 = di high.",
    "vp_va_width": "Lebar value area volume 70% dibanding range. Kecil = volume menumpuk.",
    "prev_pos": "Letak close terhadap candle kemarin. Di atas 1 = di atas high kemarin, 0 sampai 1 = dalam range, "
                "di bawah 0 = di bawah low kemarin. Dibatasi -1 sampai 2.",
    **{f"dev_{key}_shift": f"Geser {name} dari jam pertama ke akhir hari, dibanding range. Positif = naik, negatif = turun."
       for key, name in (("tpo", "TPO POC"), ("vp", "VPOC"), ("bull", "POC volume candle hijau"),
                         ("bear", "POC volume candle merah"))},
    **{f"dev_{key}_travel": f"Total perpindahan {name} setelah jam pertama, dibanding range. 0 = diam, besar = sering pindah."
       for key, name in (("tpo", "TPO POC"), ("vp", "VPOC"), ("bull", "POC volume candle hijau"),
                         ("bear", "POC volume candle merah"))},
    "delta_above_vah": "Jumlah delta semua level di atas VAH, dibanding volume candle. Positif = hijau.",
    "delta_below_val": "Jumlah delta semua level di bawah VAL, dibanding volume candle. Negatif = merah.",
}
# fitur ukuran yang ikut pola nama hari -> kolom versi yang sudah dinormalisasi
WEEKDAY = {f: f"{f}_wd" for f in ("log_range", "rel_volume", "log_range_prev")}
LABELS |= {"log_range_wd": "Range vs hari yang sama (log)", "rel_volume_wd": "Volume vs hari yang sama (log)",
           "log_range_prev_wd": "Range / sebelumnya vs hari yang sama (log)"}
_WD_GUIDE = "0 = biasa untuk nama hari itu, +0,7 sekitar 2x, -0,7 sekitar separuh. Dibanding 52 kejadian sebelumnya."
GUIDE |= {"log_range_wd": f"Range dibanding rata-rata hari yang sama. {_WD_GUIDE}",
          "rel_volume_wd": f"Volume relatif dibanding rata-rata hari yang sama. {_WD_GUIDE}",
          "log_range_prev_wd": f"Range / range sebelumnya dibanding kebiasaan hari itu. {_WD_GUIDE}"}
WEEKDAY_COUNT, WEEKDAY_MIN = 52, 20     # kejadian hari yang sama (intraday: hari dan jam yang sama)
VOLUME_WINDOW = 20      # hari sebelumnya untuk volume relatif
MIN_BARS = 1400         # hari dengan data 1m kurang dari ini dilewati
Z_CLIP = 5.0            # hari ekstrem tidak boleh membentuk kelompok sendirian
DAY_MIN = 1440          # timeframe harian dalam menit
MIN_TF = 15             # di bawah ini satu candle 1m-nya terlalu sedikit untuk dibuat profil
FIT_MAX = 20000         # baris latih maksimum untuk fit; di atas ini diambil sampel acak


def tf_params(tf: int, tpo_period: int) -> tuple[int, int]:
    """(periode bracket TPO, menit initial balance) untuk sebuah timeframe.

    Harian memakai periode pilihan dan 1 jam pertama. Intraday memakai bracket yang sama
    dengan Deep Chart (timeframe / 48, minimal 1 menit) dan seperempat candle (maks 60 menit).
    """
    if tf >= DAY_MIN:
        return tpo_period, 60
    return (tf // 48 if tf / 48 >= 1.5 else 1), max(1, min(60, tf // 4))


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


def developing(df: pd.DataFrame, row_size: int, period_min: int) -> tuple[dict, dict]:
    """Jalur POC per menit (TPO, volume, volume candle hijau, candle merah) dan delta per level harga.

    Aturan POC sama dengan ``Ultra_TPO(dev_split=True)``. Delta per level ada dua versi, dibagi rata ke
    level harga yang dilewati tiap candle 1m: "candle" (volume menurut arah candle, sama dengan chart)
    dan "taker" (taker beli - taker jual).
    """
    bracket = df["datetime"].dt.floor(f"{int(period_min)}min")
    upper = (np.ceil(df["high"].to_numpy() / row_size) * row_size).astype(np.int64)
    lower = (np.ceil(df["low"].to_numpy() / row_size) * row_size).astype(np.int64)
    volume = df["volume"].to_numpy(dtype=float)
    delta = 2 * df["taker_buy_base_asset_volume"].to_numpy(dtype=float) - volume
    bull = (df["close"] >= df["open"]).to_numpy()

    tpo: dict[int, int] = defaultdict(int)
    vp: dict[int, float] = defaultdict(float)
    sides = {True: defaultdict(float), False: defaultdict(float)}
    best = {True: (0.0, np.nan), False: (0.0, np.nan)}
    deltas = {"candle": defaultdict(float), "taker": defaultdict(float)}
    visited: set = set()
    current, top, ties, vp_max, vp_poc = None, 0, [], 0.0, 0
    lo_key = hi_key = None
    paths = {"tpo": [], "vp": [], "bull": [], "bear": []}
    for b, lo, up, vol, d, is_bull in zip(bracket.array.asi8.tolist(), lower.tolist(), upper.tolist(),
                                          volume.tolist(), delta.tolist(), bull.tolist()):
        if b != current:
            current = b
            visited.clear()
        n = (up - lo) // row_size + 1
        share, side = vol / n, sides[is_bull]
        lo_key = lo if lo_key is None else min(lo_key, lo)
        hi_key = up if hi_key is None else max(hi_key, up)
        for x in range(lo, up + row_size, row_size):
            if x not in visited:
                visited.add(x)
                tpo[x] += 1
                if tpo[x] > top:
                    top, ties = tpo[x], [x]
                elif tpo[x] == top:
                    ties.append(x)
            vp[x] += share
            if vp[x] > vp_max:
                vp_max, vp_poc = vp[x], x
            side[x] += share
            if side[x] > best[is_bull][0]:
                best[is_bull] = (side[x], x)
            deltas["taker"][x] += d / n
            deltas["candle"][x] += share if is_bull else -share
        mid = (hi_key + lo_key) / 2
        paths["tpo"].append(min(ties, key=lambda x: (abs(x - mid), x)))
        paths["vp"].append(vp_poc if vp_max else np.nan)   # menit awal tanpa transaksi
        paths["bull"].append(best[True][1])
        paths["bear"].append(best[False][1])
    return {k: np.array(v, dtype=float) for k, v in paths.items()}, {k: dict(v) for k, v in deltas.items()}


def path_features(path: np.ndarray, start: int, rng: float) -> tuple[float, float]:
    """(geser, gerak) sebuah jalur POC setelah ``start`` menit pertama, dibanding range hari."""
    after = path[start:]
    after = after[~np.isnan(after)]
    if len(after) < 2:
        return 0.0, 0.0
    return (float(np.clip((after[-1] - after[0]) / rng, -1, 1)),
            float(min(np.abs(np.diff(after)).sum() / rng, 5.0)))


def day_features(df: pd.DataFrame, symbol: str, ticks_per_row: int, period_min: int, va_percent: int,
                 ib_min: int = 60) -> dict:
    """Fitur mentah satu sesi dari candle 1m (``datetime`` sudah WITA, urut)."""
    o, c = float(df["open"].iloc[0]), float(df["close"].iloc[-1])
    high, low = float(df["high"].max()), float(df["low"].min())
    rng = max(high - low, 1e-9)
    volume = float(df["volume"].sum())
    delta = (2 * df["taker_buy_base_asset_volume"] - df["volume"]).to_numpy(dtype=float)
    cvd = np.concatenate([[0.0], np.cumsum(delta)])
    cvd_rng = cvd.max() - cvd.min()
    first_hour = df[df["datetime"] < df["datetime"].iloc[0] + pd.Timedelta(minutes=ib_min)]

    row = int(get_row_size(symbol, ticks_per_row))
    p = profiles(df, row, period_min, va_percent)
    # kotak level p menempati [p - row, p]: pusat POC di p - row/2
    position = lambda price: float(np.clip((price - row / 2 - low) / rng, 0, 1))
    width = lambda vah, val: float(np.clip((vah - val + row) / (rng + row), 0, 1))
    paths, deltas = developing(df, row, period_min)
    start = max(len(first_hour) - 1, 0)                     # titik awal = akhir jam pertama
    extra = {}
    for key, path in paths.items():
        extra[f"dev_{key}_shift"], extra[f"dev_{key}_travel"] = path_features(path, start, rng)
    # delta di luar value area; garis chart: VAH = vah, VAL = val - tinggi baris
    for va in ("tpo", "vp"):
        vah, val = p[f"{va}_vah"], p[f"{va}_val"]
        extra[f"vah_{va}"], extra[f"val_{va}"] = float(vah), float(val - row)
        for src, levels in deltas.items():
            above = sum(d for price, d in levels.items() if price > vah)
            below = sum(d for price, d in levels.items() if price < val)
            extra[f"above_{va}_{src}"] = float(above / volume) if volume else 0.0
            extra[f"below_{va}_{src}"] = float(below / volume) if volume else 0.0
    # delta di baris POC itu sendiri, dibanding volume candle
    for kind in ("tpo", "vp"):
        for src, levels in deltas.items():
            extra[f"poc_delta_{kind}_{src}"] = float(levels.get(p[f"{kind}_poc"], 0.0) / volume) if volume else 0.0
    return {
        **extra,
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
    slot = days["date"].str[11:]           # intraday: dibanding JAM YANG SAMA di hari-hari sebelumnya
    past = days.groupby(slot)["volume"].transform(
        lambda v: v.shift(1).rolling(VOLUME_WINDOW, min_periods=5).median())
    days["rel_volume"] = np.log(days["volume"].where(days["volume"] > 0) / past.where(past > 0))
    return days


def add_weekday_norm(days: pd.DataFrame) -> pd.DataFrame:
    """Kolom ``*_wd``: nilai dikurangi rata-rata 52 kejadian SEBELUMNYA di hari (dan jam) yang sama.

    Tanpa ini Gaussian Mixture cenderung memisahkan akhir pekan dari hari kerja, bukan keadaan pasar.
    Intraday: jam 00.00-07.59 WITA milik session tanggal sebelumnya.
    """
    days = days.sort_values("date").reset_index(drop=True)
    stamp = pd.to_datetime(days["date"])
    intraday = days["date"].str.len() > 10
    session = stamp - pd.to_timedelta(np.where(intraday, 8, 0), unit="h")
    keys = [session.dt.dayofweek.rename("wd"), days["date"].str[11:].rename("slot")]
    for source, name in WEEKDAY.items():
        usual = days.groupby(keys)[source].transform(
            lambda v: v.shift(1).rolling(WEEKDAY_COUNT, min_periods=WEEKDAY_MIN).mean())
        days[name] = days[source] - usual
    return days


RATIO_CAP = 10.0        # rasio melonjak saat pembaginya mendekati nol
# fitur model (log) -> kolom rasio asli yang ditampilkan di tabel
RAW_RATIO = {f"log_{k}": k for k in ("upper_body", "lower_body", "wick_ratio", "body_prev", "range_prev",
                                     "vol_body")}
RAW_LABELS = {
    "return_pct": "Return rata-rata (close - open)",
    "log_upper_body": "Wick atas x body", "log_lower_body": "Wick bawah x body",
    "log_wick_ratio": "Wick atas / bawah", "log_body_prev": "Body vs sebelumnya",
    "log_range_prev": "Range vs sebelumnya", "log_vol_body": "Volume / body",
}


def add_candle_ratios(days: pd.DataFrame, tf: int = DAY_MIN) -> pd.DataFrame:
    """Rasio candle per baris; butuh kolom ``rel_volume``. Rasio antar-candle kosong bila ada celah data."""
    days = days.sort_values("date").reset_index(drop=True)
    o, h, l, c = (days[k].astype(float) for k in ("open", "high", "low", "close"))
    body, rng = (c - o).abs(), h - l
    upper, lower = h - np.maximum(o, c), np.minimum(o, c) - l
    gap = pd.to_datetime(days["date"]).diff().dt.total_seconds() / 60
    follows = gap.isin([tf, tf + DAY_MIN % tf])

    def ratio(top, bottom):
        value = top / bottom.where(bottom > 0)
        value = value.where(bottom > 0, np.where(top > 0, RATIO_CAP, 0.0))
        return value.where(top.notna() & bottom.notna()).clip(0, RATIO_CAP)

    days["return_pct"] = (c - o) / o
    days["return_sign"] = np.sign(c - o)
    if "delta_ratio" in days:
        days["cvd_sign"] = np.sign(days["delta_ratio"])
    days["upper_body"], days["lower_body"] = ratio(upper, body), ratio(lower, body)
    days["wick_ratio"] = ratio(upper, lower).where((upper > 0) | (lower > 0), 1.0)
    days["body_prev"] = ratio(body, body.shift(1)).where(follows)
    days["range_prev"] = ratio(rng, rng.shift(1)).where(follows)
    size = body / o
    past = size.groupby(days["date"].str[11:]).transform(
        lambda v: v.shift(1).rolling(VOLUME_WINDOW, min_periods=5).median())
    days["vol_body"] = ratio(np.exp(days["rel_volume"]), size / past.where(past > 0))
    for name, raw in RAW_RATIO.items():
        days[name] = np.log(days[raw].clip(1 / RATIO_CAP, RATIO_CAP))
    po, pc = o.shift(1), c.shift(1)
    days["engulf"] = (follows & ((c - o) * (pc - po) < 0) & (body > (pc - po).abs())
                      & (np.maximum(o, c) >= np.maximum(po, pc)) & (np.minimum(o, c) <= np.minimum(po, pc)))
    days["inside"] = follows & (h <= h.shift(1)) & (l >= l.shift(1))
    return days


RETURN_UP, RETURN_DOWN, RETURN_ZERO = "Return +", "Return -", "Return 0"


def return_flags(days: pd.DataFrame) -> dict[str, pd.Series]:
    """Arah candle tanpa melihat besarnya: close di atas, di bawah, atau sama dengan open."""
    return {RETURN_UP: days["close"] > days["open"], RETURN_DOWN: days["close"] < days["open"],
            RETURN_ZERO: days["close"] == days["open"]}


PATTERNS = ("Doji", "Momentum", "Pin bar bawah", "Pin bar atas", "Engulfing", "Inside bar")


def pattern_flags(days: pd.DataFrame, doji: float, momentum: float, pin: float) -> dict[str, pd.Series]:
    """Pola per candle. ``doji`` / ``momentum`` = porsi body terhadap range; ``pin`` = kelipatan body.

    Pin bar: satu sumbu minimal ``pin`` x body DAN minimal ``pin`` x sumbu lawannya.
    """
    body, up, low = days["body"].abs(), days["upper_wick"], days["lower_wick"]
    pin_low = (low > 0) & (low >= pin * body - 1e-12) & (low >= pin * up - 1e-12)
    pin_up = (up > 0) & (up >= pin * body - 1e-12) & (up >= pin * low - 1e-12)
    return dict(zip(PATTERNS, (body <= doji, body >= momentum, pin_low, pin_up,
                               days["engulf"].astype(bool), days["inside"].astype(bool))))


PREV_ABOVE, PREV_INSIDE, PREV_BELOW = "Di atas high", "Dalam range", "Di bawah low"
PREV_KINDS = (PREV_ABOVE, PREV_INSIDE, PREV_BELOW)


def add_prev_candle(days: pd.DataFrame, tf: int = DAY_MIN) -> pd.DataFrame:
    """Letak close di range candle KEMARIN: 0 = low kemarin, 1 = high kemarin.

    Hari tanpa data tanggal sebelumnya (celah data) dikosongkan.
    """
    days = days.sort_values("date").reset_index(drop=True)
    gap = pd.to_datetime(days["date"]).diff().dt.total_seconds() / 60
    # candle tepat sebelumnya; sisa menit di akhir sesi (tf tidak membagi habis 1440) boleh terlewat
    yesterday = gap.isin([tf, tf + DAY_MIN % tf])
    high, low = days["high"].shift(1), days["low"].shift(1)
    rng = (high - low).where(lambda r: r > 0)
    days["prev_pos"] = ((days["close"] - low) / rng).clip(-1, 2).where(yesterday)
    return days


def prev_kind(pos: pd.Series) -> pd.Series:
    """Kategori dari ``prev_pos``; tepat di high / low kemarin dihitung dalam range."""
    kind = np.select([pos > 1, pos < 0, pos.notna()], [PREV_ABOVE, PREV_BELOW, PREV_INSIDE], default="")
    return pd.Series(kind, index=pos.index)


ABSORB_BULL, ABSORB_SELL = "Absorpsi bullish", "Absorpsi sell"
DELTA_KINDS = (ABSORB_BULL, ABSORB_SELL)
VA_REFS = {"TPO": "tpo", "Volume": "vp"}                     # pilihan di layar -> akhiran kolom
DELTA_SOURCES = {"Arah candle": "candle", "Aggressor": "taker"}


def select_delta(days: pd.DataFrame, va: str, src: str) -> pd.DataFrame:
    """Isi kolom fitur "Level delta" sesuai VA acuan dan sumber delta yang dipilih."""
    return days.assign(delta_above_vah=days[f"above_{va}_{src}"], delta_below_val=days[f"below_{va}_{src}"])


def delta_flags(days: pd.DataFrame, va: str, src: str, minimum: float = 0.0) -> dict[str, pd.Series]:
    """Absorpsi bullish: delta hijau di atas VAH tetapi close di bawah VAH.
    Absorpsi sell: delta merah di bawah VAL tetapi close di atas VAL.

    ``minimum`` = besar delta di luar VA yang harus dilewati, sebagai porsi volume candle.
    """
    return {ABSORB_BULL: (days[f"above_{va}_{src}"] > minimum) & (days["close"] < days[f"vah_{va}"]),
            ABSORB_SELL: (days[f"below_{va}_{src}"] < -minimum) & (days["close"] > days[f"val_{va}"])}


BULLISH, BEARISH, DOJI, MIXED = "Bullish", "Bearish", "Doji", "Campuran"


def cluster_kind(body: pd.Series, doji_max: float) -> str:
    """Arah candle sebuah kelompok dari ``body`` = (close - open) / range tiap candle.

    Doji: minimal separuh candle-nya doji (body tanpa tanda <= ``doji_max``). Bullish / bearish: rata-rata body
    searah dan minimal 60% candle-nya sewarna. Selain itu campuran (hijau dan merah berbody besar).
    """
    if (body.abs() <= doji_max).mean() >= 0.5:
        return DOJI
    green = (body > 0).mean()
    if body.mean() > 0 and green >= 0.6:
        return BULLISH
    if body.mean() < 0 and green <= 0.4:
        return BEARISH
    return MIXED


def from_open(days: pd.DataFrame) -> pd.DataFrame:
    """Candle digeser agar open = 0; high, low, close dalam persen dari open, urut waktu."""
    days = days.sort_values("date")
    out = pd.DataFrame({"date": days["date"], "open": 0.0}, index=days.index)
    for k in ("high", "low", "close"):
        out[k] = (days[k] / days["open"] - 1) * 100
    return out


def next_return(days: pd.DataFrame, tf: int) -> pd.Series:
    """Return (close - open) / open candle berikutnya; NaN bila belum ada / datanya bolong.

    Hanya untuk dibaca setelah pengelompokan, tidak pernah menjadi fitur model (itu bocoran masa depan).
    """
    return _following((days["close"] - days["open"]) / days["open"], days["date"], tf)


def _following(values: pd.Series, date: pd.Series, tf: int) -> pd.Series:
    """Nilai milik candle berikutnya; NaN bila candle sesudahnya bukan tepat ``tf`` menit kemudian."""
    order = date.sort_values().index
    when = pd.to_datetime(date.loc[order])
    follows = when.shift(-1) - when == pd.Timedelta(minutes=tf)
    return values.loc[order].shift(-1).where(follows).reindex(values.index)


def entry_net(ret: pd.Series, side: str, cost_pct: float) -> pd.Series:
    """Hasil bersih entry di open candle berikutnya, keluar di close-nya (pecahan).

    ``ret`` = keluaran next_return; ``side`` "long" / "short"; ``cost_pct`` = biaya bolak-balik dalam persen.
    """
    return (ret if side == "long" else -ret) - cost_pct / 100


def entry_moves(days: pd.DataFrame, side: str, tf: int) -> pd.DataFrame:
    """Gerak dari open candle berikutnya ke close / high / low-nya (pecahan, sebelum biaya).

    Tandanya dilihat dari posisi: + untung, - rugi. Untuk short, high jadi rugi dan low jadi untung.
    """
    sign = 1 if side == "long" else -1
    rows = [(np.nan,) * 3 if n is None else tuple(sign * (price / n[1] - 1) for price in (n[4], n[2], n[3]))
            for n in next_candle(days, tf)]
    return pd.DataFrame(rows, columns=["close", "high", "low"], index=days.index)


def entry_stats(net: pd.Series) -> tuple[int, float, float, float]:
    """(jumlah entry, porsi untung, rata-rata, total dijumlah); candle tanpa hasil tidak dihitung."""
    net = net.dropna()
    if net.empty:
        return 0, float("nan"), float("nan"), float("nan")
    return len(net), float((net > 0).mean()), float(net.mean()), float(net.sum())


def next_candle(days: pd.DataFrame, tf: int) -> list:
    """Per baris: (date, open, high, low, close) candle berikutnya, None bila belum ada / bolong.

    Hanya untuk digambar, tidak pernah menjadi fitur model.
    """
    cols = ("date", "open", "high", "low", "close")
    after = pd.DataFrame({k: _following(days[k], days["date"], tf) for k in cols})
    return [None if pd.isna(row[0]) else row for row in after.itertuples(index=False, name=None)]


def next_break(days: pd.DataFrame, side: str, tf: int) -> pd.Series:
    """1 bila candle berikutnya menembus ``side`` candle ini ("low" = lebih rendah, "high" = lebih tinggi),
    0 bila tidak, NaN bila belum ada. Hasil masa depan: tidak pernah menjadi fitur model."""
    after = _following(days[side], days["date"], tf)
    broke = after < days[side] if side == "low" else after > days[side]
    return broke.astype(float).where(after.notna())


def cvd_ranges(step: int) -> list[str]:
    """Label rentang letak CVD: 0-25%, 26-50%, ... sesuai kelipatan (rentang akhir boleh lebih pendek)."""
    edges = [*range(0, 100, step), 100]
    return [f"{high}%" if low and low + 1 == high else f"{low + 1 if low else 0}-{high}%"
            for low, high in zip(edges, edges[1:])]


def cvd_range(position: pd.Series, step: int) -> pd.Series:
    """Rentang tiap candle dari ``cvd_close`` (0..1). Batas atas ikut rentang bawah: 25% masuk 0-25%."""
    labels = np.array(cvd_ranges(step))
    percent = (position.astype(float) * 100).round(6)
    index = np.ceil(percent / step).clip(1, len(labels)).fillna(1).astype(int) - 1
    return pd.Series(labels[index], index=position.index).where(position.notna())


POC_ZONES = ["Wick atas", "Body", "Wick bawah"]


def poc_zone(days: pd.DataFrame, kind: str) -> pd.Series:
    """Bagian candle tempat POC (``kind`` = "tpo" / "vp") berada; tepi body dihitung body.

    Dipakai pusat baris POC, dipulihkan dari ``*_poc_pos`` (0 = low, 1 = high).
    """
    price = days["low"] + days[f"{kind}_poc_pos"] * (days["high"] - days["low"])
    tol = days["high"] * 1e-9                      # sisa pembulatan float
    above = price > days[["open", "close"]].max(axis=1) + tol
    below = price < days[["open", "close"]].min(axis=1) - tol
    zone = np.select([above, below], [POC_ZONES[0], POC_ZONES[2]], POC_ZONES[1])
    return pd.Series(zone, index=days.index).where(days[f"{kind}_poc_pos"].notna())


VA_CLOSES = ["Di atas VAH", "Dalam VA", "Di bawah VAL"]


def close_va(days: pd.DataFrame, kind: str) -> pd.Series:
    """Letak close session terhadap value area session itu sendiri (``kind`` = "tpo" / "vp").

    Garisnya sama dengan chart; close tepat di garis dihitung di dalam VA.
    """
    nothing = pd.Series(np.nan, index=days.index)
    vah, val = (days[k] if k in days else nothing for k in (f"vah_{kind}", f"val_{kind}"))
    where = np.select([days["close"] > vah, days["close"] < val], [VA_CLOSES[0], VA_CLOSES[2]], VA_CLOSES[1])
    return pd.Series(where, index=days.index).where(vah.notna() & val.notna())


POC_DELTAS = ["Delta +", "Delta -"]


def poc_delta(days: pd.DataFrame, kind: str, src: str) -> pd.Series:
    """Tanda delta di baris POC (``kind`` = "tpo" / "vp", ``src`` = "taker" / "candle"); 0 atau belum ada = NaN."""
    column = f"poc_delta_{kind}_{src}"
    value = days[column] if column in days else pd.Series(np.nan, index=days.index)
    sign = np.select([value > 0, value < 0], POC_DELTAS, "")
    return pd.Series(sign, index=days.index).where(value.notna() & (value != 0))


def train_test(ahead: pd.Series, train: pd.Series, conditions: list[tuple[str, pd.Series]],
               sign: bool = True, pct: bool = True,
               breaks: list[tuple[str, pd.Series]] = ()) -> tuple[list[str], list[list[str]]]:
    """Return candle BERIKUTNYA tiap kondisi, dipisah tahun latih dan sesudahnya (uji).

    ``ahead`` = return berikutnya (candle terakhir NaN, tidak dihitung). ``sign`` / ``pct`` memilih
    kolom persen hijau dan rata-rata return; ``breaks`` = (label, hasil ``next_break``) tambahan.
    """
    head = ["Kondisi", "Candle latih", "Candle uji"]
    head += ["Latih +", "Uji +", "Selisih uji - latih"] if sign else []
    head += ["Return latih", "Return uji"] if pct else []
    head += [f"{part} {label}" for label, _ in breaks for part in ("Latih", "Uji")]
    train = train.astype(bool)
    rows = []
    for name, mask in conditions:
        parts = [ahead[mask & train].dropna(), ahead[mask & ~train].dropna()]
        row = [name, *(str(len(p)) for p in parts)]
        if sign:
            up = [(p > 0).mean() * 100 if len(p) else None for p in parts]
            row += [f"{v:.1f}%" if v is not None else "-" for v in up]
            row.append(f"{up[1] - up[0]:+.1f}" if None not in up else "-")
        if pct:
            row += [f"{p.mean():+.2%}" if len(p) else "-" for p in parts]
        for _, broke in breaks:
            for side in (broke[mask & train].dropna(), broke[mask & ~train].dropna()):
                row.append(f"{side.mean():.1%}" if len(side) else "-")
        rows.append(row)
    return head, rows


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
    if len(z_train) > FIT_MAX:
        z_train = z_train[np.random.default_rng(seed).choice(len(z_train), FIT_MAX, replace=False)]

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
