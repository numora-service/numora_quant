"""
TPO module — single source of truth (post-Tahap 5).

File ini SHIM yang re-export fungsi compute dari `_tpo_compute.py` dan figure
dari `_quant_core_visual/_1_data_n_research/figures/tpo_figures.py`.

Import pattern (Pilar 2/3/4 dan UI):

    from numora_quant._quant_core_calculation._1_data_n_research.features.tpo import (
        Segmented_TPO, Ultra_TPO, TPO_Figure, Footprint_Figure, ...
    )

Folder lama `research_cmp_helper/` sudah dihapus pada Tahap 5; satu pintu
untuk semua konsumen sekarang adalah modul ini.

Pemisahan internal:
    - Pure compute (Segmented_TPO, Ultra_TPO, Generate_Value_Area)
        → _tpo_compute.py (di dalam folder features/, no Plotly dependency)
    - Plotly figures (TPO_Figure, VP_Figure, Footprint_Figure, ...)
        → _quant_core_visual/_1_data_n_research/figures/tpo_figures.py

Strategy (Pilar 2), Backtest (Pilar 3), Execution (Pilar 4) sebaiknya
import langsung dari _tpo_compute (agar tidak menarik dependency Plotly).
"""

# === RE-EXPORT COMPUTE (pure, no Plotly) ===
from ._tpo_compute import (
    Segmented_TPO,
    Ultra_TPO,
    Generate_Value_Area,
)

# === RE-EXPORT FIGURE BUILDERS (Plotly) ===
# Import lazily-friendly: error hanya muncul kalau benar-benar dipakai.
try:
    from numora_quant._quant_core_visual._1_data_n_research.figures.tpo_figures import (
        TPO_Figure,
        VP_Figure,
        Footprint_Figure,
        Footprint_Figure_Dynamic,
        generate_tpo_heatmap_trace,
    )
except ImportError as _e:
    # Plotly belum terpasang di environment ini. Compute tetap dapat dipakai.
    _IMPORT_ERROR = _e

    def _missing(*_args, **_kwargs):  # pragma: no cover
        raise ImportError(
            "Figure builders membutuhkan plotly. "
            f"Original error: {_IMPORT_ERROR}"
        )

    TPO_Figure = _missing
    VP_Figure = _missing
    Footprint_Figure = _missing
    Footprint_Figure_Dynamic = _missing
    generate_tpo_heatmap_trace = _missing


__all__ = [
    # Compute
    "Segmented_TPO",
    "Ultra_TPO",
    "Generate_Value_Area",
    # Figures
    "TPO_Figure",
    "VP_Figure",
    "Footprint_Figure",
    "Footprint_Figure_Dynamic",
    "generate_tpo_heatmap_trace",
]
