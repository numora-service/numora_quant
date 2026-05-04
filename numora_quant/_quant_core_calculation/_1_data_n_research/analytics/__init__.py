"""
Pilar 1 — Research Analytics
============================

Modul analitik **di atas** Feature_Frame (output ``load_features`` /
``resample_with_features``). Fungsi-fungsi di sini bersifat *pure*:
input ``DataFrame`` daily (atau TF lain), output report (``DataFrame`` /
``dict``) tanpa side effect.

Submodul:
    correlation : pearson / spearman / rolling corr / mutual info
    probability : conditional probability, KDE, hit-rate per kondisi
    clustering  : KMeans / DBSCAN / GMM untuk regime detection
"""
from .correlation import (
    correlation_matrix,
    rolling_correlation,
    mutual_information,
)
from .probability import (
    conditional_probability,
    hit_rate,
    kde_pdf,
)
from .clustering import (
    kmeans_regime,
    dbscan_regime,
    gmm_regime,
)

__all__ = [
    "correlation_matrix",
    "rolling_correlation",
    "mutual_information",
    "conditional_probability",
    "hit_rate",
    "kde_pdf",
    "kmeans_regime",
    "dbscan_regime",
    "gmm_regime",
]
