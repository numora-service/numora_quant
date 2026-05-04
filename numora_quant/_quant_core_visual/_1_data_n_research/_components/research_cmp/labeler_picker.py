"""
labeler_picker.py — UI helper Reflex auto-generate dari ``labeler_catalog()``.

Bersaudara dengan ``feature_picker.py``. Begitu kamu drop file labeler baru
ke ``labelers/custom/``, checkbox-nya muncul otomatis di halaman Research.

Public API:
    labeler_checkbox_grid(state_class, *, tiers=("A","B","C"), columns=2)
        \u2192 rx.vstack berisi grid checkbox untuk setiap labeler di registry.
        State class harus punya:
            selected_labelers: list[str]
            toggle_labeler:    rx.event(name: str)

    labeler_catalog_table()
        \u2192 rx.table.root: tampilan daftar labeler + tier + scope + deskripsi.

    timeframe_picker(state_class, options=("1m","5m","15m","1h","4h","1D","1W"))
        \u2192 rx.select untuk pilih TF target resample (default 1D, offset 8h).
"""
from __future__ import annotations

import reflex as rx

from numora_quant._quant_core_calculation._1_data_n_research.labelers.registry import (
    labeler_catalog,
)


_TIER_LABELS = {
    "A": "Tier A \u2014 Otomatis (rule-based)",
    "B": "Tier B \u2014 Event Calendar",
    "C": "Tier C \u2014 Manual Overlay",
}


def labeler_checkbox_grid(
    state_class: type,
    *,
    tiers: tuple[str, ...] = ("A", "B", "C"),
    columns: int = 2,
) -> rx.Component:
    """Grid checkbox auto-generate dari ``labeler_catalog()``.

    Pre-condition state class:
        - field ``selected_labelers: list[str]``
        - event handler ``toggle_labeler(name: str)``
    """
    catalog = [s for s in labeler_catalog() if s["tier"] in tiers]
    sections = []
    for tier in tiers:
        items = [s for s in catalog if s["tier"] == tier]
        if not items:
            continue
        sections.append(
            rx.vstack(
                rx.heading(_TIER_LABELS.get(tier, f"Tier {tier}"), size="3"),
                rx.grid(
                    *[_labeler_row(state_class, item) for item in items],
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


def _labeler_row(state_class: type, item: dict) -> rx.Component:
    name = item["name"]
    desc = item["description"] or ""
    labels = ", ".join(item["labels"][:4]) + ("\u2026" if len(item["labels"]) > 4 else "")
    return rx.hstack(
        rx.checkbox(
            checked=state_class.selected_labelers.contains(name),  # type: ignore[attr-defined]
            on_change=lambda _val, n=name: state_class.toggle_labeler(n),  # type: ignore[attr-defined]
        ),
        rx.vstack(
            rx.text(name, weight="bold", size="2"),
            rx.text(desc, size="1", color="gray"),
            rx.text(
                f"\u2192 {labels}",
                size="1",
                color="gray",
                style={"fontFamily": "monospace"},
            ),
            spacing="0",
            align="start",
        ),
        spacing="2",
        align="start",
    )


def labeler_catalog_table() -> rx.Component:
    rows = labeler_catalog()
    return rx.table.root(
        rx.table.header(
            rx.table.row(
                rx.table.column_header_cell("Nama"),
                rx.table.column_header_cell("Tier"),
                rx.table.column_header_cell("Scope"),
                rx.table.column_header_cell("Output Labels"),
                rx.table.column_header_cell("Requires"),
                rx.table.column_header_cell("Deskripsi"),
            )
        ),
        rx.table.body(
            *[
                rx.table.row(
                    rx.table.cell(rx.code(r["name"])),
                    rx.table.cell(r["tier"]),
                    rx.table.cell(r["scope"]),
                    rx.table.cell(", ".join(r["labels"])),
                    rx.table.cell(", ".join(r["requires"])),
                    rx.table.cell(r["description"]),
                )
                for r in rows
            ]
        ),
        variant="surface",
        size="2",
    )


def timeframe_picker(
    state_class: type,
    *,
    options: tuple[str, ...] = ("1m", "5m", "15m", "1h", "4h", "1D", "1W"),
    default: str = "1D",
) -> rx.Component:
    """Select dropdown untuk pilih timeframe target resample.

    Pre-condition state class:
        - field ``selected_timeframe: str``
        - event handler ``set_timeframe(value: str)``

    Default ``"1D"`` mengikuti konvensi Numora (boundary 08:00 WITA via
    ``offset="8h"`` di resampler).
    """
    return rx.hstack(
        rx.text("Timeframe:", weight="bold", size="2"),
        rx.select(
            list(options),
            value=state_class.selected_timeframe,  # type: ignore[attr-defined]
            on_change=state_class.set_timeframe,  # type: ignore[attr-defined]
            default_value=default,
        ),
        spacing="2",
        align="center",
    )


__all__ = [
    "labeler_checkbox_grid",
    "labeler_catalog_table",
    "timeframe_picker",
]
