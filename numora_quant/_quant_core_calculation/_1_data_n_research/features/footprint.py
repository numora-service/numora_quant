"""
Footprint feature extractor — fitur penuh (Tier 3 di schema.py).

Modul ini MENGUBAH output dari Ultra_TPO/Segmented_TPO menjadi metric numerik
yang siap dipakai oleh strategi (Pilar 2), backtest (Pilar 3), dan evaluasi (Pilar 5).

Filosofi:
    - TIDAK menggambar Plotly. Pure compute.
    - TIDAK mengubah logika TPO/VP existing.
    - Hanya MEMBACA dictionary VP_Values, VP_Values_Bull, VP_Values_Bear yang
      sudah dihitung Ultra_TPO, lalu memeras metric numerik darinya.

Output kolom (sesuai FOOTPRINT_FEATURES di schema.py):
    - fp_imbalance_buy_max     : ratio buy/sell tertinggi pada level mana pun
    - fp_imbalance_sell_max    : ratio sell/buy tertinggi
    - fp_stacked_imbalance_buy : jumlah level berurutan dengan buy imbalance > threshold
    - fp_stacked_imbalance_sell: idem untuk sell
    - fp_total_delta           : sum delta dari semua level dalam segment
    - fp_delta_poc_price       : harga dengan delta absolut tertinggi
    - fp_delta_min             : delta paling minus (sell pressure max)
    - fp_delta_max             : delta paling plus (buy pressure max)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np
import pandas as pd


# =============================================================================
#  PARAMETER DEFAULT
# =============================================================================
DEFAULT_IMBALANCE_THRESHOLD = 3.0   # ratio 3:1 standard footprint imbalance
DEFAULT_MIN_VOLUME_PER_LEVEL = 1.0  # filter noise: skip level dengan volume kecil


# =============================================================================
#  DATA CLASSES
# =============================================================================
@dataclass(frozen=True)
class FootprintMetrics:
    """Metric per-segment yang akan jadi kolom Feature_Frame."""

    fp_imbalance_buy_max: float
    fp_imbalance_sell_max: float
    fp_stacked_imbalance_buy: int
    fp_stacked_imbalance_sell: int
    fp_total_delta: float
    fp_delta_poc_price: float
    fp_delta_min: float
    fp_delta_max: float

    def as_dict(self) -> dict:
        return {
            "fp_imbalance_buy_max":      self.fp_imbalance_buy_max,
            "fp_imbalance_sell_max":     self.fp_imbalance_sell_max,
            "fp_stacked_imbalance_buy":  self.fp_stacked_imbalance_buy,
            "fp_stacked_imbalance_sell": self.fp_stacked_imbalance_sell,
            "fp_total_delta":            self.fp_total_delta,
            "fp_delta_poc_price":        self.fp_delta_poc_price,
            "fp_delta_min":              self.fp_delta_min,
            "fp_delta_max":              self.fp_delta_max,
        }


# =============================================================================
#  EXTRACTORS
# =============================================================================
def extract_footprint_metrics(
    tpo_segment: dict,
    *,
    imbalance_threshold: float = DEFAULT_IMBALANCE_THRESHOLD,
    min_volume_per_level: float = DEFAULT_MIN_VOLUME_PER_LEVEL,
) -> FootprintMetrics:
    """Ekstrak footprint metric dari satu segment TPO.

    Args:
        tpo_segment: dict hasil Ultra_TPO atau item dari Segmented_TPO.
                     Harus punya keys: VP_Values, VP_Values_Bull, VP_Values_Bear.
                     (Untuk segment dari Segmented_TPO, key-nya list tapi bisa
                     diconvert dulu ke dict price→volume.)
        imbalance_threshold: ratio minimum buy/sell untuk dianggap imbalance.
        min_volume_per_level: skip level dengan total volume < threshold.
    """
    bull = _to_dict(tpo_segment.get("VP_Values_Bull", {}))
    bear = _to_dict(tpo_segment.get("VP_Values_Bear", {}))

    if not bull and not bear:
        return _empty_metrics()

    # Gabungkan semua price level yang muncul
    all_prices = sorted(set(bull) | set(bear))
    if not all_prices:
        return _empty_metrics()

    # Hitung delta per level (buy - sell) dan rasio imbalance
    deltas: dict[float, float] = {}
    imb_buy_per_level: dict[float, float] = {}
    imb_sell_per_level: dict[float, float] = {}

    for price in all_prices:
        b = float(bull.get(price, 0.0))
        s = float(bear.get(price, 0.0))
        total = b + s
        if total < min_volume_per_level:
            continue

        deltas[price] = b - s
        # Imbalance ratio: buy/sell, sell/buy. Inf-safe.
        imb_buy_per_level[price]  = (b / s) if s > 0 else (float("inf") if b > 0 else 0.0)
        imb_sell_per_level[price] = (s / b) if b > 0 else (float("inf") if s > 0 else 0.0)

    if not deltas:
        return _empty_metrics()

    deltas_arr = np.array(list(deltas.values()), dtype=float)
    fp_total_delta = float(deltas_arr.sum())
    fp_delta_min = float(deltas_arr.min())
    fp_delta_max = float(deltas_arr.max())

    # Price dengan |delta| tertinggi → POC delta
    fp_delta_poc_price = float(
        max(deltas, key=lambda p: abs(deltas[p]))
    )

    # Imbalance max — ganti inf dengan ratio besar untuk safety
    def _safe_max(values: Iterable[float]) -> float:
        finite = [v for v in values if v != float("inf")]
        has_inf = any(v == float("inf") for v in values)
        if has_inf:
            # Sinyal kuat — return ratio besar (1000) sebagai proxy
            return 1000.0
        return float(max(finite)) if finite else 0.0

    fp_imbalance_buy_max  = _safe_max(imb_buy_per_level.values())
    fp_imbalance_sell_max = _safe_max(imb_sell_per_level.values())

    # Stacked imbalance — count level berurutan dengan ratio > threshold
    fp_stacked_buy  = _count_stacked(
        all_prices, imb_buy_per_level, imbalance_threshold
    )
    fp_stacked_sell = _count_stacked(
        all_prices, imb_sell_per_level, imbalance_threshold
    )

    return FootprintMetrics(
        fp_imbalance_buy_max=fp_imbalance_buy_max,
        fp_imbalance_sell_max=fp_imbalance_sell_max,
        fp_stacked_imbalance_buy=fp_stacked_buy,
        fp_stacked_imbalance_sell=fp_stacked_sell,
        fp_total_delta=fp_total_delta,
        fp_delta_poc_price=fp_delta_poc_price,
        fp_delta_min=fp_delta_min,
        fp_delta_max=fp_delta_max,
    )


def diagonal_imbalance(bear: list, bull: list, ratio: float) -> tuple[list, list]:
    """Imbalance diagonal footprint. Level harga urut naik.

    Bearish di P: Bear[P] >= ratio x Bull[P+1]. Bullish di P: Bull[P] >= ratio x Bear[P-1].
    Kedua sisi pembanding harus bervolume (> 0).

    Dipindah dari `figures/tpo_figures.py` tanpa mengubah rumusnya, supaya Footprint tab Research dan Footprint
    chart live memakai satu rumus yang sama.
    """
    n = min(len(bear), len(bull))
    bear_flags = [i < n - 1 and bear[i] > 0 and bull[i + 1] > 0 and bear[i] >= ratio * bull[i + 1] for i in range(n)]
    bull_flags = [i > 0 and bull[i] > 0 and bear[i - 1] > 0 and bull[i] >= ratio * bear[i - 1] for i in range(n)]
    return bear_flags, bull_flags


def imbalance_zones(item: dict, ratio: float, end_time, convert=pd.to_datetime) -> list[tuple]:
    """Zona imbalance developing satu sesi: (sisi, harga, waktu_mulai, waktu_akhir).

    Tiap bracket TPO, volume Bear/Bull diakumulasi lalu dicek diagonal. Zona dimulai
    pada bracket imbalance terbentuk, berakhir pada bracket saat kondisinya hilang,
    atau di akhir sesi bila tidak pernah hilang.

    Dipindah dari `figures/tpo_figures.py` (lapisan visual) supaya chart Simulasi memakai hitungan yang sama.
    `convert` mengubah waktu bracket dan `end_time` ke bentuk yang bisa diurutkan; bawaannya `pd.to_datetime`
    (perilaku lama). Chart Simulasi mengirim waktu sebagai milidetik dan memakai `convert=int`.
    """
    prices = item.get("Price_Index", [])
    n = len(prices)
    events: dict = {}
    rows = zip(item.get("TPO_Positions", []), item.get("TPO_Positions_Bear_Vol", []),
               item.get("TPO_Positions_Bull_Vol", []))
    for i, (times, bears, bulls) in enumerate(rows):
        for t, br, bl in zip(times, bears, bulls):
            events.setdefault(convert(t), []).append((i, br, bl))
    bear, bull = [0.0] * n, [0.0] * n
    open_at: dict = {}
    zones = []
    for t in sorted(events):
        for i, br, bl in events[t]:
            bear[i] += br
            bull[i] += bl
        for side, flags in zip(("bear", "bull"), diagonal_imbalance(bear, bull, ratio)):
            for i, flag in enumerate(flags):
                key = (side, i)
                if flag and key not in open_at:
                    open_at[key] = t
                elif not flag and key in open_at:
                    zones.append((side, prices[i], open_at.pop(key), t))
    end = convert(end_time)
    zones += [(side, prices[i], t0, end) for (side, i), t0 in open_at.items()]
    return zones


def add_footprint_columns_from_segments(
    df: pd.DataFrame,
    segments: list[dict],
    *,
    imbalance_threshold: float = DEFAULT_IMBALANCE_THRESHOLD,
    min_volume_per_level: float = DEFAULT_MIN_VOLUME_PER_LEVEL,
) -> pd.DataFrame:
    """Tambah kolom footprint ke df berdasarkan list segment Segmented_TPO.

    Tiap segment dipetakan ke baris df yang Anchor_Time-nya cocok
    (atau baris terdekat <= Anchor_Time).

    Args:
        df: DataFrame OHLCV (sudah ter-validasi schema).
        segments: hasil Segmented_TPO(...).

    Returns:
        df copy dengan kolom fp_* terisi (NaN di baris yang bukan Anchor_Time).
    """
    df = df.copy()
    cols = [
        "fp_imbalance_buy_max", "fp_imbalance_sell_max",
        "fp_stacked_imbalance_buy", "fp_stacked_imbalance_sell",
        "fp_total_delta", "fp_delta_poc_price",
        "fp_delta_min", "fp_delta_max",
    ]
    for c in cols:
        df[c] = np.nan

    if "datetime" not in df.columns or not segments:
        return df

    df_idx = pd.to_datetime(df["datetime"], utc=True).reset_index(drop=True)

    for seg in segments:
        anchor = pd.to_datetime(seg.get("Anchor_Time"), utc=True)

        # Convert format Segmented_TPO (list) → dict price→volume
        seg_for_extract = _segment_lists_to_dicts(seg)

        metrics = extract_footprint_metrics(
            seg_for_extract,
            imbalance_threshold=imbalance_threshold,
            min_volume_per_level=min_volume_per_level,
        ).as_dict()

        # Cari baris dengan datetime == anchor (atau baris pertama setelahnya)
        matches = df_idx[df_idx >= anchor]
        if matches.empty:
            continue
        target_idx = int(matches.index[0])

        for k, v in metrics.items():
            df.at[target_idx, k] = v

    return df


# =============================================================================
#  HELPERS
# =============================================================================
def _to_dict(maybe_dict_or_list) -> dict[float, float]:
    """Normalisasi: dict langsung, atau list (price→by index) belum supported."""
    if isinstance(maybe_dict_or_list, dict):
        return {float(k): float(v) for k, v in maybe_dict_or_list.items()}
    return {}


def _segment_lists_to_dicts(seg: dict) -> dict:
    """Convert format Segmented_TPO output (lists) ke format Ultra_TPO (dict).

    Segmented_TPO menyimpan VP_Values_Bull sebagai list paralel dengan
    Price_Index. Untuk extract_footprint_metrics, kita butuh dict.
    """
    price_index = seg.get("Price_Index", [])
    out = dict(seg)  # shallow copy

    for key_list, key_dict in [
        ("VP_Values",      "VP_Values"),
        ("VP_Values_Bull", "VP_Values_Bull"),
        ("VP_Values_Bear", "VP_Values_Bear"),
    ]:
        v = seg.get(key_list)
        if isinstance(v, list) and len(v) == len(price_index):
            out[key_dict] = {float(p): float(x) for p, x in zip(price_index, v)}

    return out


def _count_stacked(
    prices: list[float],
    ratio_per_price: dict[float, float],
    threshold: float,
) -> int:
    """Hitung run terpanjang dari level berurutan dengan ratio > threshold."""
    longest = 0
    current = 0
    for p in prices:
        ratio = ratio_per_price.get(p, 0.0)
        if ratio >= threshold:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return int(longest)


def _empty_metrics() -> FootprintMetrics:
    return FootprintMetrics(
        fp_imbalance_buy_max=0.0,
        fp_imbalance_sell_max=0.0,
        fp_stacked_imbalance_buy=0,
        fp_stacked_imbalance_sell=0,
        fp_total_delta=0.0,
        fp_delta_poc_price=0.0,
        fp_delta_min=0.0,
        fp_delta_max=0.0,
    )
