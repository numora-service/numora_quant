"""Meta-labeling untuk dua strategi. Arah berasal dari strategi dasar, model hanya boleh membatalkan masuk.

Dua rancangan terdaftar. `meta_*` memakai ambang tetap 0,5 (T000018, T000019; hampir semua sinyal dibuang).
`meta_impas_*` memakai ambang titik impas yang dihitung dari hasil latih (lihat `methods/meta_model.py`).

Pelatihan dijadwalkan sejak candle pertama dan memakai seluruh riwayat yang sudah selesai. Untuk engine
live gunakan --max-history 0. Menghitung ulang dari awal pada tiap candle bisa lambat.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping
from typing import Any

import pandas as pd

from ..methods.meta_model import BREAKEVEN_DEFAULTS, META_DEFAULTS, RULE_BREAKEVEN, RULE_FIXED, meta_filter
from .base import StrategySpec, register_strategy
from .reference import DONCHIAN_BREAKOUT
from .tsmom import TSMOM


def _register(name: str, primary: StrategySpec, rule: str = RULE_FIXED) -> StrategySpec:
    """Pertahankan seluruh parameter dasar dan tambahkan pengaturan penyaring sesuai `rule`."""
    extra = META_DEFAULTS if rule == RULE_FIXED else BREAKEVEN_DEFAULTS

    def signals(bars: pd.DataFrame, params: Mapping[str, Any]) -> pd.DataFrame:
        """Hitung sinyal dasar sebelum penyaringan agar aturan keluar selalu sama."""
        base = primary.signals(bars, {key: params[key] for key in primary.defaults})
        return meta_filter(bars, base, {key: params[key] for key in extra}, rule=rule)[0]

    def plots(bars: pd.DataFrame, params: Mapping[str, Any]) -> Mapping[str, pd.Series]:
        """Garis strategi dasar: penyaring tidak mengubah arah maupun aturan keluar, hanya membatalkan masuk."""
        return primary.chart_lines(bars, {key: params[key] for key in primary.defaults})

    if rule == RULE_FIXED:
        description = f"Saring sinyal masuk {primary.name} berdasarkan peluang untung setelah biaya."
    else:
        description = (
            f"Saring sinyal masuk {primary.name}: terima bila peluang untung di atas titik impas "
            "(rugi rata-rata dibagi untung ditambah rugi rata-rata, dari hasil latih)."
        )
    return register_strategy(
        StrategySpec(
            name=name,
            function=signals,
            defaults={**primary.defaults, **extra},
            description=description,
            note="Tanpa model selama pemanasan. Perlu seluruh riwayat (--max-history 0). Belum terbukti membantu.",
            min_history=lambda _: sys.maxsize,
            plots=plots if primary.plots is not None else None,
        )
    )


META_TSMOM = _register("meta_tsmom", TSMOM)
META_DONCHIAN = _register("meta_donchian", DONCHIAN_BREAKOUT)
META_IMPAS_TSMOM = _register("meta_impas_tsmom", TSMOM, RULE_BREAKEVEN)
META_IMPAS_DONCHIAN = _register("meta_impas_donchian", DONCHIAN_BREAKOUT, RULE_BREAKEVEN)
