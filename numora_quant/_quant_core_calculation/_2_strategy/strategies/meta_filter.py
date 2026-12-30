"""Meta-labeling untuk dua strategi. Arah berasal dari strategi dasar, model hanya boleh membatalkan masuk.

Pelatihan dijadwalkan sejak candle pertama dan memakai seluruh riwayat yang sudah selesai. Untuk engine
live gunakan --max-history 0. Menghitung ulang dari awal pada tiap candle bisa lambat.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping
from typing import Any

import pandas as pd

from ..methods.meta_model import META_DEFAULTS, meta_filter
from .base import StrategySpec, register_strategy
from .reference import DONCHIAN_BREAKOUT
from .tsmom import TSMOM


def _register(name: str, primary: StrategySpec) -> StrategySpec:
    """Pertahankan seluruh parameter dasar dan tambahkan empat pengaturan penyaring."""

    def signals(bars: pd.DataFrame, params: Mapping[str, Any]) -> pd.DataFrame:
        """Hitung sinyal dasar sebelum penyaringan agar aturan keluar selalu sama."""
        base = primary.signals(bars, {key: params[key] for key in primary.defaults})
        return meta_filter(bars, base, params)[0]

    return register_strategy(
        StrategySpec(
            name=name,
            function=signals,
            defaults={**primary.defaults, **META_DEFAULTS},
            description=f"Saring sinyal masuk {primary.name} berdasarkan peluang untung setelah biaya.",
            note="Tanpa model selama pemanasan. Perlu seluruh riwayat (--max-history 0). Belum terbukti membantu.",
            min_history=lambda _: sys.maxsize,
        )
    )


META_TSMOM = _register("meta_tsmom", TSMOM)
META_DONCHIAN = _register("meta_donchian", DONCHIAN_BREAKOUT)
