"""Kit indikator: alat untuk menulis indikator dan gambarnya, dengan nama yang meniru Pine Script.

    from numora_quant._quant_core_calculation._1_data_n_research.features.kit import (
        ta, barstate, timeframe, color, inputs, indicator, run,
    )

Isi:
    `ta`         hitungan teknikal (`ta.sma`, `ta.ema`, `ta.rsi`, `ta.crossover`, `ta.pivothigh`, ...)
    `barstate`   keadaan candle (`barstate.islast`, `barstate.isconfirmed`, ...)
    `timeframe`  waktu dan timeframe (`timeframe.change`, `timeframe.htf`, `timeframe.hour`, ...)
    `color`      warna (`color.blue`, `color.new`, `color.where`)
    `inputs`     isian panel setting (`inputs.int`, `inputs.float`, `inputs.bool`)
    `indicator`  dekorator pendaftar skrip; di dalam skrip, `s.plot`, `s.hline`, `s.fill`, `s.bgcolor`,
                 `s.plotshape`, `s.box`, `s.line`, `s.label`, `s.polyline`
    `run`        menjalankan skrip pada tabel candle (untuk memeriksa hasilnya tanpa membuka aplikasi)

Manual lengkap: `docs/INDICATOR_MANUAL.md` (dibangkitkan dari docstring; `python -m ...features.kit.manual`).

Paket ini tidak mengimpor bagian aplikasi yang lain, jadi aman diimpor dari mana saja.
"""

from . import barstate, color, inputs, ta, timeframe
from .script import SCRIPTS, Script, ScriptError, ScriptResult, indicator, run

__all__ = [
    "SCRIPTS",
    "Script",
    "ScriptError",
    "ScriptResult",
    "barstate",
    "color",
    "indicator",
    "inputs",
    "run",
    "ta",
    "timeframe",
]
