"""
research_lab.py — Komponen pengantar workspace "Research Lab".

Diletakkan di Tab_Research() **DI ATAS** ``tutorial_section()`` (tutorial_cmp.py).
Sifatnya 100% visual / dokumentatif: tidak menyentuh state Reflex, tidak
melakukan perhitungan apapun. Tujuan utamanya:

    1. Memberi pengantar tentang workspace research lab.
    2. Menjelaskan flow research: parquet daily → analisis candle anatomy →
       simpan kembali ke parquet flat-columnar.
    3. Mendaftar fitur candle anatomy (5 rasio dasar) dgn formula-nya.
    4. Menampilkan contoh struktur output flat parquet.
    5. Menampilkan contoh kode ``compute_candle_structure_features(df)``.

Style tokens dibuat LOKAL supaya tidak tabrakan dengan glass effect navigasi
bulanan/tahunan di ``index.py``.

Public API:
    research_lab_section() -> rx.Component
"""
from __future__ import annotations

import reflex as rx






# =============================================================================
#  STYLE TOKENS — LOKAL UNTUK RESEARCH_LAB SAJA
# =============================================================================
LAB_CARD_STYLE = dict(
    border_radius="14px",
    background="rgba(255, 255, 255, 0.04)",
    backdrop_filter="blur(8px)",
    border="1px solid rgba(255, 255, 255, 0.10)",
    box_shadow="0 4px 30px rgba(0, 0, 0, 0.2)",
    padding="22px",
)

LAB_SUBCARD_STYLE = dict(
    border_radius="10px",
    background="rgba(255, 255, 255, 0.03)",
    border="1px solid rgba(255, 255, 255, 0.08)",
    padding="14px",
)

LAB_TITLE_STYLE = dict(
    color="#f0d264",
    weight="bold",
    size="6",
)

LAB_SECTION_TITLE_STYLE = dict(
    color="#f0d264",
    weight="bold",
    size="4",
)


# =============================================================================
#  DATA — semua content dideklarasi sekali, mudah di-edit
# =============================================================================
_RESEARCH_FLOW_STEPS: list[tuple[str, str, str]] = [
    (
        "01",
        "Load Parquet Daily",
        "Baca OHLCV daily langsung dari _offline_data/ tanpa hit ke Binance API.",
    ),
    (
        "02",
        "Analisis Candle Anatomy",
        "Hitung rasio struktur candle (body, shadow, posisi close/open) per baris.",
    ),
    (
        "03",
        "Simpan Flat-Columnar",
        "Persist hasil analisis ke parquet kolomnar pipih: 1 baris = 1 candle.",
    ),
    (
        "04",
        "Pakai Ulang di Labeler",
        "Hasil flat parquet jadi input cepat untuk labeler / strategy backtest.",
    ),
]

_CANDLE_FEATURES: list[tuple[str, str, str, str]] = [
    (
        "body_to_range_ratio",
        "abs(close - open) / (high - low)",
        "Body Strength",
        "Seberapa dominan body dibanding total range. ~1 = candle marubozu, ~0 = doji.",
    ),
    (
        "upper_shadow_ratio",
        "(high - max(open, close)) / (high - low)",
        "Upper Wick",
        "Panjang sumbu atas relatif terhadap range. Indikasi rejection di puncak.",
    ),
    (
        "lower_shadow_ratio",
        "(min(open, close) - low) / (high - low)",
        "Lower Wick",
        "Panjang sumbu bawah relatif terhadap range. Indikasi rejection di dasar.",
    ),
    (
        "close_position",
        "(close - low) / (high - low)",
        "Close Location",
        "Posisi close dalam range 0..1 (0 = close di low, 1 = close di high).",
    ),
    (
        "open_position",
        "(open - low) / (high - low)",
        "Open Location (opsional)",
        "Posisi open dalam range 0..1. Pasangan dgn close_position untuk arah candle.",
    ),
]

_OUTPUT_SCHEMA: list[tuple[str, str, str]] = [
    ("date", "datetime[ns, UTC]", "Timestamp candle (boundary 08:00 WITA = offset 8h)."),
    ("symbol", "str", "Simbol pair, mis. BTCUSDT."),
    ("timeframe", "str", "Timeframe candle, mis. 1D / 4h."),
    ("body_to_range_ratio", "float64", "0..1 — kekuatan body."),
    ("upper_shadow_ratio", "float64", "0..1 — panjang sumbu atas."),
    ("lower_shadow_ratio", "float64", "0..1 — panjang sumbu bawah."),
    ("close_position", "float64", "0..1 — lokasi close dalam range."),
    ("open_position", "float64", "0..1 — lokasi open dalam range."),
]

_CODE_EXAMPLE = """\
import pandas as pd

def compute_candle_structure_features(df: pd.DataFrame) -> pd.DataFrame:
    \"\"\"Hitung 5 rasio anatomy per candle.

    Args:
        df: DataFrame dgn kolom open, high, low, close (boleh include
            datetime + symbol + timeframe untuk metadata).

    Returns:
        DataFrame flat-columnar siap di-save ke parquet.
    \"\"\"
    out = df.copy()

    rng = (out["high"] - out["low"]).replace(0, pd.NA)

    out["body_to_range_ratio"] = (out["close"] - out["open"]).abs() / rng
    out["upper_shadow_ratio"] = (out["high"] - out[["open", "close"]].max(axis=1)) / rng
    out["lower_shadow_ratio"] = (out[["open", "close"]].min(axis=1) - out["low"]) / rng
    out["close_position"]     = (out["close"] - out["low"]) / rng
    out["open_position"]      = (out["open"]  - out["low"]) / rng

    cols = [
        "date", "symbol", "timeframe",
        "body_to_range_ratio", "upper_shadow_ratio",
        "lower_shadow_ratio", "close_position", "open_position",
    ]
    return out[[c for c in cols if c in out.columns]]
"""


# =============================================================================
#  HEADER
# =============================================================================
def _header() -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.badge("RESEARCH LAB", color_scheme="amber", variant="solid"),
            rx.heading("Pillar 1 · Workspace Research", **LAB_TITLE_STYLE),
            spacing="3",
            align="center",
        ),
        rx.text(
            "Workspace ini dirancang untuk eksperimen reproducible: load data "
            "daily dari parquet lokal, ekstrak fitur candle anatomy, lalu "
            "persist hasilnya kembali ke parquet flat-columnar supaya "
            "labeler & strategy bisa pakai ulang tanpa recompute.",
            size="2",
            color="gray",
        ),
        spacing="2",
        align="start",
        width="100%",
    )


# =============================================================================
#  ALUR RESEARCH (4 step horizontal)
# =============================================================================
def _flow_step_card(num: str, title: str, desc: str) -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.badge(num, color_scheme="jade", variant="soft"),
            rx.text(title, weight="bold", size="3", color="#f0d264"),
            spacing="2",
            align="center",
        ),
        rx.text(desc, size="2", color="gray"),
        spacing="2",
        align="start",
        **LAB_SUBCARD_STYLE,
        width="100%",
    )


def _flow_research() -> rx.Component:
    return rx.vstack(
        rx.heading("Alur Research", **LAB_SECTION_TITLE_STYLE),
        rx.grid(
            *[_flow_step_card(n, t, d) for n, t, d in _RESEARCH_FLOW_STEPS],
            columns="2",
            spacing="3",
            width="100%",
        ),
        spacing="3",
        align="start",
        width="100%",
    )


# =============================================================================
#  CANDLE ANATOMY FEATURES
# =============================================================================
def _feature_row(name: str, formula: str, label: str, desc: str) -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.code(name, color_scheme="amber"),
            rx.spacer(),
            rx.badge(label, color_scheme="iris", variant="soft"),
            width="100%",
            align="center",
        ),
        rx.code(formula, size="2", color_scheme="gray"),
        rx.text(desc, size="2", color="gray"),
        spacing="2",
        align="start",
        **LAB_SUBCARD_STYLE,
        width="100%",
    )


def _candle_anatomy() -> rx.Component:
    return rx.vstack(
        rx.heading("Fitur Candle Anatomy", **LAB_SECTION_TITLE_STYLE),
        rx.text(
            "Lima rasio dasar yang menggambarkan struktur candle. Semua "
            "ter-normalize ke skala 0..1 sehingga aman dipakai sebagai "
            "feature ML / komponen labeler tanpa rescale tambahan.",
            size="2",
            color="gray",
        ),
        rx.vstack(
            *[_feature_row(n, f, l, d) for n, f, l, d in _CANDLE_FEATURES],
            spacing="2",
            width="100%",
        ),
        spacing="3",
        align="start",
        width="100%",
    )


# =============================================================================
#  CONTOH OUTPUT FLAT PARQUET
# =============================================================================
def _output_schema() -> rx.Component:
    rows = [
        rx.table.row(
            rx.table.row_header_cell(rx.code(col)),
            rx.table.cell(rx.badge(dtype, color_scheme="jade", variant="soft")),
            rx.table.cell(rx.text(desc, size="2", color="gray")),
        )
        for col, dtype, desc in _OUTPUT_SCHEMA
    ]
    return rx.vstack(
        rx.heading("Output Flat-Columnar", **LAB_SECTION_TITLE_STYLE),
        rx.text(
            "Skema parquet yang akan ditulis ke disk. Satu baris per candle, "
            "schema stabil supaya pipeline downstream tidak berubah saat "
            "ada feature baru.",
            size="2",
            color="gray",
        ),
        rx.box(
            rx.table.root(
                rx.table.header(
                    rx.table.row(
                        rx.table.column_header_cell("Kolom"),
                        rx.table.column_header_cell("Tipe"),
                        rx.table.column_header_cell("Deskripsi"),
                    )
                ),
                rx.table.body(*rows),
                variant="surface",
                size="2",
            ),
            width="100%",
            overflow_x="auto",
        ),
        spacing="3",
        align="start",
        width="100%",
    )


# =============================================================================
#  CODE BLOCK — referensi visual saja
# =============================================================================
def _code_reference() -> rx.Component:
    return rx.vstack(
        rx.heading("Backend Reference", **LAB_SECTION_TITLE_STYLE),
        rx.text(
            "Snippet ini hanya untuk referensi — implementasi sebenarnya hidup "
            "di _quant_core_calculation. UI ini tidak menjalankan kode.",
            size="2",
            color="gray",
        ),
        rx.code_block(
            _CODE_EXAMPLE,
            language="python",
            show_line_numbers=True,
            width="100%",
        ),
        spacing="3",
        align="start",
        width="100%",
    )


# =============================================================================
#  PUBLIC API
# =============================================================================
def research_lab_section() -> rx.Component:
    """Section pengantar Research Lab.

    Render order:
        header → alur research → fitur candle anatomy →
        output flat parquet → code reference.
    """
    
    
    
    return rx.vstack(
        _header(),
        rx.divider(margin_y="2"),
        _flow_research(),
        rx.divider(margin_y="2"),
        _candle_anatomy(),
        rx.divider(margin_y="2"),
        _output_schema(),
        rx.divider(margin_y="2"),
        _code_reference(),
        spacing="4",
        align="start",
        width="100%",
        **LAB_CARD_STYLE,
    )


__all__ = ["research_lab_section"]
