"""Feature engineering modules untuk Pilar 1.

Tahap 2 split — compute pisah dari visual:
    - _tpo_compute  : pure compute TPO/VP (no Plotly)
    - tpo           : SHIM yang re-export compute + figure (backward compat)
    - footprint     : extract metric numerik dari TPO/VP segments
    - volume_profile: re-export Volume Profile dari tpovp.py
    - aggression    : delta & spike detection (mixed compute + figure)
    - price_level   : row size, price bins, value area
    - registry      : FEATURE_REGISTRY untuk load_features() di api.py
    - tpo_historical: versi multi-day (untuk research multi-period)

File figure builders (Plotly) ada di:
    numora_quant/_quant_core_visual/_1_data_n_research/figures/tpo_figures.py
"""

# Compute pure (aman di-import di Pilar 2-5 tanpa Plotly)
from ._tpo_compute import (
    Segmented_TPO,
    Ultra_TPO,
    Generate_Value_Area,
)

from .footprint import (
    FootprintMetrics,
    extract_footprint_metrics,
    add_footprint_columns_from_segments,
)

from .price_level import (
    calculate_value_area,
    create_price_bins,
    get_row_size,
)

from .volume_profile import (
    generate_volume_profile,
    generate_developing_vp,
)

from .registry import (
    FEATURE_REGISTRY,
    FeatureSpec,
    SegmentedFeatureSpec,
    list_features,
    feature_catalog,
    apply_features,
    combine_features,
    register_feature,
    register_spec,
    get_feature,
    load_plugin_features,
    MissingColumnError,
    FeatureConflictError,
    UnknownFeatureError,
)

# Side-effect import: register TPO/VP/Footprint sebagai SegmentedFeatureSpec.
from . import segmented as _segmented  # noqa: F401

# Side-effect import: auto-discover folder custom/ + plugin entry-points.
# Aman dipanggil ulang — idempotent.
load_plugin_features()

__all__ = [
    # TPO compute
    "Segmented_TPO",
    "Ultra_TPO",
    "Generate_Value_Area",
    # Footprint
    "FootprintMetrics",
    "extract_footprint_metrics",
    "add_footprint_columns_from_segments",
    # Price level
    "calculate_value_area",
    "create_price_bins",
    "get_row_size",
    # Volume profile
    "generate_volume_profile",
    "generate_developing_vp",
    # Registry (Tahap 6 plug-and-play)
    "FEATURE_REGISTRY",
    "FeatureSpec",
    "SegmentedFeatureSpec",
    "list_features",
    "feature_catalog",
    "apply_features",
    "combine_features",
    "register_feature",
    "register_spec",
    "get_feature",
    "load_plugin_features",
    "MissingColumnError",
    "FeatureConflictError",
    "UnknownFeatureError",
]
