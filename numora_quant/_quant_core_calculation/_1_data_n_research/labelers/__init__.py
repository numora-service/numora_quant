"""
Pilar 1 — Labelers
==================

Plug-and-play labeling untuk Feature_Frame (default scope: daily, offset 8h).

Tier:
    A : otomatis rule-based (triple_barrier, forward_return, vp_context, ...)
    B : event-based (event_calendar dari CSV)
    C : manual overlay (manual_overlay dari YAML)

Tambah labeler baru cukup drop file ke ``labelers/custom/`` dengan
``@register_labeler`` decorator. Lihat ``docs/CONTRIBUTING_LABELERS.md``.
"""
from .registry import (
    LabelerSpec,
    LabelerRegistryError,
    LabelerMissingColumnError,
    UnknownLabelerError,
    LABELER_REGISTRY,
    register_spec,
    register_labeler,
    resolve_name,
    get_labeler,
    list_labelers,
    labeler_catalog,
    apply_labelers,
    load_plugin_labelers,
)
from .broadcast import broadcast_label_to_intraday

# Side effect: scan labelers/_examples + labelers/custom + entry-points
load_plugin_labelers()

__all__ = [
    "LabelerSpec",
    "LabelerRegistryError",
    "LabelerMissingColumnError",
    "UnknownLabelerError",
    "LABELER_REGISTRY",
    "register_spec",
    "register_labeler",
    "resolve_name",
    "get_labeler",
    "list_labelers",
    "labeler_catalog",
    "apply_labelers",
    "load_plugin_labelers",
    "broadcast_label_to_intraday",
]
