"""Potongan kecil yang dipakai semua sub-tab halaman Strategy & Risk: kartu, baris label, catatan, tabel.

Dipindah dari `index.py` tanpa diubah, supaya sub-tab yang ditulis di berkas sendiri (mis. `_sim_tab.py`) memakai
potongan yang sama dan tidak mengimpor `index.py` (impor melingkar).
"""

import reflex as rx

BORDER = "1px solid rgba(255,255,255,0.12)"
PANEL = "rgba(19, 23, 34, 0.82)"


def _section(title: str) -> rx.Component:
    return rx.flex(
        rx.text(title, size="1", weight="bold", color_scheme="green"),
        rx.box(height="1px", flex="1", background="rgba(255,255,255,0.15)"),
        align="center",
        spacing="2",
        width="100%",
        padding_top="4px",
    )


def _card(title: str, icon: str, *children: rx.Component) -> rx.Component:
    """Kartu panel, serupa kartu di halaman Execution dan kartu Setting chart di tab Research."""
    return rx.box(
        rx.flex(
            rx.icon(icon, size=14),
            rx.text(title, size="2", weight="bold"),
            align="center",
            spacing="2",
            padding="8px 10px",
            border_bottom=BORDER,
        ),
        rx.vstack(*children, spacing="2", width="100%", align="stretch", padding="8px 12px 12px 10px"),
        min_width="0",
        background=PANEL,
        border=BORDER,
        border_radius="10px",
    )


def _row(label: str, value, hint: str = "") -> rx.Component:
    """Satu baris label dan nilai. `hint` muncul saat kursor di atas label."""
    return rx.flex(
        rx.text(label, size="1", color_scheme="gray", title=hint, flex_shrink="0"),
        rx.text(value, size="1", weight="medium", text_align="right", style={"overflow_wrap": "anywhere"}),
        justify="between",
        spacing="3",
        width="100%",
    )


def _block(label: str, value) -> rx.Component:
    """Label di atas, teks panjang di bawah (hipotesis, parameter, aturan risiko)."""
    return rx.box(
        rx.text(label, size="1", color_scheme="gray"),
        rx.text(value, size="1", weight="medium", style={"overflow_wrap": "anywhere"}),
        width="100%",
    )


def _note(text) -> rx.Component:
    return rx.text(text, size="1", color_scheme="gray")


def _badge(text, scheme: str) -> rx.Component:
    return rx.badge(text, color_scheme=scheme, variant="soft", radius="full")


def _table(headers: list[str], rows, line, empty: str, max_height: str = "420px") -> rx.Component:
    return rx.cond(
        rows.length() > 0,
        rx.box(
            rx.table.root(
                rx.table.header(rx.table.row(*[rx.table.column_header_cell(text) for text in headers])),
                rx.table.body(rx.foreach(rows, line)),
                size="1",
                variant="surface",
                width="100%",
            ),
            max_height=max_height,
            overflow="auto",
            width="100%",
        ),
        _note(empty),
    )
