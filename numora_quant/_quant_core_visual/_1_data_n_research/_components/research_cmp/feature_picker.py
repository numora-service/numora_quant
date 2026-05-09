"""
feature_picker.py — UI helper Reflex auto-generate dari `feature_catalog()`.

Tujuan (Tahap 6 plug-and-play):
    Tambah indikator baru di `features/custom/` \u2192 langsung muncul sebagai
    checkbox di halaman Research, TANPA harus edit kode UI.

Public API:
    feature_checkbox_grid(state_class, *, tiers=(2, 3))
        \u2192 rx.grid berisi checkbox untuk setiap feature di registry.
        State class harus punya:
            selected_features: list[str]
            toggle_feature: rx.event yang menerima nama feature.

    feature_catalog_table()
        \u2192 rx.table_root: tampilan daftar feature + kolom + deskripsi (read-only).

Catatan integrasi:
    Modul ini AMAN di-import meski parquet/data belum di-seed; cuma membaca
    metadata registry. Bila Reflex tidak terinstal (dev/test), import ini akan\n    raise ImportError \u2014 cukup hindari panggil dari konteks non-Reflex.\n"""

from __future__ import annotations

import reflex as rx

from numora_quant._quant_core_calculation._1_data_n_research.features.registry import (
    feature_catalog,
)


_TIER_LABELS = {
    1: "Tier 1 \u2014 Deterministik",
    2: "Tier 2 \u2014 Parametric",
    3: "Tier 3 \u2014 Segmented (TPO/VP/FP)",
}


def feature_checkbox_grid(
    state_class: type[rx.State],
    *, # menggunakan bintang berarti bawahnya nama parameter harus dipanggil dengan keyword, sedangkan diatas boleh tanpa keyword
    tiers: tuple[int, ...] = (2, 3),
    columns: int = 2,
) -> rx.Component:
    """Bangun grid checkbox dari registry. Setiap checkbox toggle feature di state.

    Pre-condition state class:
        - field `selected_features: list[str]`
        - event handler `toggle_feature(name: str)`

    Filter `tiers` mengontrol tier mana saja yang tampil (default 2 & 3 \u2014 user
    biasanya tidak perlu toggle Tier 1 deterministik).
    """
    catalog = [s for s in feature_catalog() if s["tier"] in tiers]

    sections = []
    for tier in sorted({s["tier"] for s in catalog}):
        items = [s for s in catalog if s["tier"] == tier]
        sections.append(
            rx.vstack(
                rx.heading(_TIER_LABELS.get(tier, f"Tier {tier}"), size="3"),
                rx.grid(
                    *[_feature_checkbox_row(state_class, item) for item in items],
                    columns=str(columns),
                    spacing="3",
                    width="100%",
                ),
                spacing="2",
                width="100%",
                align="start",
            )
        )

    return rx.vstack(*sections, spacing="4", width="100%", align="start")


def _feature_checkbox_row(state_class: type[rx.State], item: dict) -> rx.Component:
    name = item["name"]
    desc = item["description"] or ""
    cols = ", ".join(item["columns"][:4]) + ("\u2026" if len(item["columns"]) > 4 else "")
    
    return rx.hstack(
        rx.checkbox(
            checked=state_class.selected_features.contains(name),  # type: ignore[attr-defined]
            on_change=lambda _val, n=name: state_class.toggle_feature(n),  # type: ignore[attr-defined]
        ),
        rx.vstack(
            rx.text(name, weight="bold", size="2"),
            rx.text(desc, size="1", color="gray"),
            rx.text(f"\u2192 {cols}", size="1", color="gray", style={"fontFamily": "monospace"}),
            spacing="0",
            align="start",
        ),
        spacing="2",
        align="start",
    )


def feature_catalog_table() -> rx.Component:
    """Tabel read-only daftar feature lengkap dengan tier/kolom/requires."""
    rows = feature_catalog()
    return rx.table.root(
        rx.table.header(
            rx.table.row(
                rx.table.column_header_cell("Nama"),
                rx.table.column_header_cell("Tier"),
                rx.table.column_header_cell("Output Columns"),
                rx.table.column_header_cell("Requires"),
                rx.table.column_header_cell("Deskripsi"),
            )
        ),
        rx.table.body(
            *[
                rx.table.row(
                    rx.table.cell(rx.code(r["name"])),
                    rx.table.cell(str(r["tier"])),
                    rx.table.cell(", ".join(r["columns"])),
                    rx.table.cell(", ".join(r["requires"])),
                    rx.table.cell(r["description"]),
                )
                for r in rows
            ]
        ),
        variant="surface",
        size="2",
    )


__all__ = [
    "feature_checkbox_grid", 
    "feature_catalog_table"
    ]
