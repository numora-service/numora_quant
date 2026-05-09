"""
tutorial_cmp.py — UI Tutorial Pilar 1 end-to-end.

Komponen ini menampilkan workflow lengkap dalam 5 step:
    1. Pilih simbol + range tanggal
    2. Pilih feature (auto-checkbox dari registry)
    3. Pilih timeframe target (default 1D, offset 8h)
    4. Pilih labeler (auto-checkbox dari registry, Tier A/B/C)
    5. Klik "Jalankan Pipeline" → hasilnya muncul di tabel preview

Komponen ini DIDESAIN untuk diletakkan di bawah ``Session_Chart()`` di
``Tab_Research()``.

Public API:
    tutorial_section() -> rx.Component
"""
from __future__ import annotations

import reflex as rx

from .feature_picker import (
    feature_checkbox_grid,
    feature_catalog_table,
)
from .labeler_picker import (
    labeler_checkbox_grid,
    labeler_catalog_table,
    timeframe_picker,
)
from numora_quant._quant_core_visual._1_data_n_research._tutorial_state import (
    TutorialState,
)


# =============================================================================
#  STYLE TOKENS — LOKAL UNTUK TUTORIAL_CMP SAJA
#  (Tidak dipakai oleh navigasi bulanan/tahunan / komponen lain.)
# =============================================================================
TUTORIAL_CARD_STYLE = dict(
    border_radius="12px",
    background="rgba(255, 255, 255, 0.04)",
    backdrop_filter="blur(8px)",
    border="1px solid rgba(255, 255, 255, 0.1)",
    box_shadow="0 4px 30px rgba(0, 0, 0, 0.2)",
    padding="20px",
)

STEP_HEADER_STYLE = dict(
    color="#f0d264",
    weight="bold",
    size="4",
)


# =============================================================================
#  STEP 1 — Pengambilan Data
# =============================================================================
def _step1_data() -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.badge("STEP 1", color_scheme="amber", variant="solid"),
            rx.heading("Pengambilan Data", **STEP_HEADER_STYLE),
            spacing="2",
            align="center",
        ),
        rx.text(
            "Tarik data 1m mentah lewat load_features() — otomatis baca parquet "
            "lokal, fallback ke Binance API kalau parquet kosong.",
            size="2",
            color="gray",
        ),
        rx.grid(
            rx.vstack(
                rx.text("Symbol", size="1", weight="medium"),
                rx.input(
                    value=TutorialState.symbol,
                    on_change=TutorialState.set_symbol,
                    placeholder="BTCUSDT",
                ),
                spacing="1",
                align="start",
            ),
            rx.vstack(
                rx.text("Tanggal mulai (UTC)", size="1", weight="medium"),
                rx.input(
                    type="date",
                    value=TutorialState.start_date,
                    on_change=TutorialState.set_start_date,
                ),
                spacing="1",
                align="start",
            ),
            rx.vstack(
                rx.text("Tanggal akhir (UTC)", size="1", weight="medium"),
                rx.input(
                    type="date",
                    value=TutorialState.end_date,
                    on_change=TutorialState.set_end_date,
                ),
                spacing="1",
                align="start",
            ),
            columns="3",
            spacing="3",
            width="100%",
        ),
        rx.hstack(
            rx.checkbox(
                "Offline mode (parquet only, tanpa Binance API)",
                checked=TutorialState.offline_only,
                on_change=TutorialState.toggle_offline_only,
                color_scheme="jade",
            ),
            rx.spacer(),
            rx.cond(
                TutorialState.offline_only,
                rx.badge("OFFLINE", color_scheme="jade", variant="soft"),
                rx.badge("LIVE (butuh Binance API)", color_scheme="orange", variant="soft"),
            ),
            width="100%",
            align="center",
        ),
        rx.code_block(
            (
                "# Mode offline (default) — langsung baca parquet:\n"
                "loader.store.read_range(\n"
                "    'BTCUSDT', '1m',\n"
                "    '2026-01-01', '2026-04-30',\n"
                "    derivative='futures',\n"
                ")\n\n"
                "# Mode live — fallback ke Binance API kalau parquet kosong:\n"
                "loader.load_features(\n"
                "    'BTCUSDT', '1m',\n"
                "    '2026-01-01', '2026-04-30',\n"
                "    features=[], derivative='futures',\n"
                ")"
            ),
            language="python",
            font_size="0.8em",
            width="100%",
        ),
        spacing="3",
        width="100%",
        align="start",
        **TUTORIAL_CARD_STYLE,
    )


# =============================================================================
#  STEP 2 — Feature Engineering (plug-and-play)
# =============================================================================
def _step2_feature() -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.badge("STEP 2", color_scheme="amber", variant="solid"),
            rx.heading("Feature Engineering", **STEP_HEADER_STYLE),
            spacing="2",
            align="center",
        ),
        rx.text(
            "Pilih indikator yang mau dihitung. Daftar checkbox auto-generate dari "
            "feature_catalog() — drop file baru di features/custom/ langsung muncul.",
            size="2",
            color="gray",
        ),
        #  Feature Enginering adalah kita dapat memilih indicator
        feature_checkbox_grid(
            TutorialState, 
            tiers=(2, 3), 
            columns=2
            ), 
        
        rx.divider(),
        rx.text("Feature aktif: ", size="2", weight="medium", color="gray", as_="span"),
        
        rx.code(TutorialState.selected_features_display),
        spacing="3",
        width="100%",
        align="start",
        **TUTORIAL_CARD_STYLE,
    )


# =============================================================================
#  STEP 3 — Resampling (timeframe target)
# =============================================================================
def _step3_resample() -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.badge("STEP 3", color_scheme="amber", variant="solid"),
            rx.heading("Resample ke Timeframe Target", **STEP_HEADER_STYLE),
            spacing="2",
            align="center",
        ),
        rx.text(
            "Resample 1m → TF target dengan offset 8h (boundary 08:00 WITA). "
            "Feature yang dipilih di Step 2 di-recompute ulang di TF baru biar "
            "matematisnya benar (bukan agregasi naif).",
            size="2",
            color="gray",
        ),
        timeframe_picker(TutorialState),
        rx.code_block(
            (
                "from numora_quant._quant_core_calculation._1_data_n_research.resampler "
                "import resample_with_features\n\n"
                "daily = resample_with_features(\n"
                "    df_raw, TF='24h',\n"
                "    features=['vwap', 'ema', 'bollinger', 'aggression'],\n"
                "    offset='8h',  # 08:00 WITA boundary\n"
                ")"
            ),
            language="python",
            # theme="dracula",
            font_size="0.8em",
            width="100%",
        ),
        spacing="3",
        width="100%",
        align="start",
        **TUTORIAL_CARD_STYLE,
    )


# =============================================================================
#  STEP 4 — Labeler (Tier A / B / C)
# =============================================================================
def _step4_labeler() -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.badge("STEP 4", color_scheme="amber", variant="solid"),
            rx.heading("Labeler (Tier A / B / C)", **STEP_HEADER_STYLE),
            spacing="2",
            align="center",
        ),
        rx.text(
            "Pilih labeler untuk supervised learning / analytics. Tier A = "
            "rule-based otomatis, Tier B = event calendar CSV, Tier C = manual "
            "overlay YAML. Drop file baru di labelers/custom/ langsung muncul di sini.",
            size="2",
            color="gray",
        ),
        labeler_checkbox_grid(TutorialState, tiers=("A", "B", "C"), columns=2),
        rx.divider(),
        rx.text("Labeler aktif: ", size="2", weight="medium", color="gray", as_="span"),
        rx.code(TutorialState.selected_labelers_display, color_scheme="amber"),
        spacing="3",
        width="100%",
        align="start",
        **TUTORIAL_CARD_STYLE,
    )


# =============================================================================
#  RUN BUTTON & STATUS
# =============================================================================
_TUTORIAL_RUN_PANEL_STYLE = {
    **TUTORIAL_CARD_STYLE,
    "background": "rgba(240, 210, 100, 0.08)",
    "border": "1px solid rgba(240, 210, 100, 0.3)",
}


def _run_panel() -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.button(
                rx.cond(
                    TutorialState.is_running,
                    rx.hstack(
                        rx.spinner(size="2"),
                        rx.text("Menjalankan..."),
                        spacing="2",
                    ),
                    rx.hstack(
                        rx.icon("play", size=18),
                        rx.text("Jalankan Pipeline"),
                        spacing="2",
                    ),
                ),
                on_click=TutorialState.run_pipeline,
                disabled=TutorialState.is_running,
                color_scheme="amber",
                size="3",
                variant="solid",
            ),
            rx.button(
                rx.cond(
                    TutorialState.is_saving,
                    rx.hstack(
                        rx.spinner(size="2"),
                        rx.text("Menyimpan..."),
                        spacing="2",
                    ),
                    rx.hstack(
                        rx.icon("save", size=18),
                        rx.text("Simpan ke Parquet"),
                        spacing="2",
                    ),
                ),
                on_click=TutorialState.save_labels_to_disk,
                disabled=TutorialState.is_saving,
                color_scheme="jade",
                size="3",
                variant="soft",
            ),
            rx.text(TutorialState.status_message, size="2", color="gray"),
            spacing="3",
            align="center",
            width="100%",
            wrap="wrap",
        ),
        # Status save + daftar file yang ditulis
        rx.cond(
            TutorialState.save_message != "",
            rx.vstack(
                rx.text(
                    TutorialState.save_message,
                    size="2",
                    color="#9ed8b3",
                    weight="medium",
                ),
                rx.cond(
                    TutorialState.saved_files.length() > 0,
                    rx.vstack(
                        rx.text("File tersimpan:", size="1", color="gray"),
                        rx.foreach(
                            TutorialState.saved_files,
                            lambda p: rx.code(p, size="1", color_scheme="jade"),
                        ),
                        spacing="1",
                        align="start",
                        width="100%",
                    ),
                    rx.fragment(),
                ),
                spacing="2",
                align="start",
                width="100%",
            ),
            rx.fragment(),
        ),
        spacing="2",
        width="100%",
        **_TUTORIAL_RUN_PANEL_STYLE,
    )


# =============================================================================
#  STEP 5 — Output (preview + analytics)
# =============================================================================
def _preview_table(
    headers_var,
    rows_var,
    title: str,
    empty_msg: str = "Belum ada data. Klik 'Jalankan Pipeline' dulu.",
) -> rx.Component:
    """Render preview table dari headers (list[str]) + rows (list[list[str]])."""
    return rx.vstack(
        rx.heading(title, size="3", color="#f0d264"),
        rx.cond(
            rows_var.length() > 0,
            rx.box(
                rx.table.root(
                    rx.table.header(
                        rx.table.row(
                            rx.foreach(
                                headers_var,
                                lambda h: rx.table.column_header_cell(h),
                            ),
                        ),
                    ),
                    rx.table.body(
                        rx.foreach(
                            rows_var,
                            lambda row: rx.table.row(
                                rx.foreach(
                                    row,
                                    lambda cell: rx.table.cell(
                                        rx.text(cell, size="1"),
                                    ),
                                ),
                            ),
                        ),
                    ),
                    variant="surface",
                    size="1",
                ),
                width="100%",
                overflow_x="auto",
            ),
            rx.text(empty_msg, size="2", color="gray", style={"fontStyle": "italic"}),
        ),
        spacing="2",
        width="100%",
        align="start",
    )


def _step5_output() -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.badge("STEP 5", color_scheme="amber", variant="solid"),
            rx.heading("Hasil & Analytics", **STEP_HEADER_STYLE),
            spacing="2",
            align="center",
        ),
        rx.text(
            "Output dari pipeline: preview Feature_Frame, Labeled_Frame, "
            "korelasi, dan hit-rate per regime.",
            size="2",
            color="gray",
        ),
        rx.grid(
            rx.vstack(
                rx.text("Raw 1m rows", size="1", color="gray"),
                rx.heading(TutorialState.n_rows_raw.to_string(), size="5"),
                spacing="0",
                align="start",
            ),
            rx.vstack(
                rx.text("After resample", size="1", color="gray"),
                rx.heading(TutorialState.n_rows_resampled.to_string(), size="5"),
                spacing="0",
                align="start",
            ),
            rx.vstack(
                rx.text("After labeling", size="1", color="gray"),
                rx.heading(TutorialState.n_rows_labeled.to_string(), size="5"),
                spacing="0",
                align="start",
            ),
            columns="3",
            spacing="3",
            width="100%",
        ),
        rx.divider(),
        _preview_table(
            TutorialState.feature_preview_headers,
            TutorialState.feature_preview_rows,
            "5a. Preview Feature_Frame (5 baris pertama setelah resample + feature)",
        ),
        rx.divider(),
        _preview_table(
            TutorialState.label_preview_headers,
            TutorialState.label_preview_rows,
            "5b. Preview Labeled_Frame (5 baris pertama setelah apply labeler)",
        ),
        rx.divider(),
        _preview_table(
            TutorialState.correlation_headers,
            TutorialState.correlation_rows,
            "5c. Correlation Matrix (Pearson)",
            empty_msg="Korelasi muncul setelah pipeline berjalan & ada >=2 kolom numerik.",
        ),
        rx.divider(),
        _preview_table(
            TutorialState.hit_rate_headers,
            TutorialState.hit_rate_rows,
            "5d. Hit Rate fr_return > 0 per Volatility Regime",
            empty_msg="Aktifkan labeler 'volatility_regime' + 'forward_return' lalu jalankan pipeline.",
        ),
        spacing="3",
        width="100%",
        align="start",
        **TUTORIAL_CARD_STYLE,
    )


# =============================================================================
#  CATALOG REFERENCE (collapsible)
# =============================================================================
def _catalog_reference() -> rx.Component:
    return rx.accordion.root(
        rx.accordion.item(
            header=rx.heading("📚 Reference: Daftar Feature & Labeler Lengkap", size="3"),
            content=rx.vstack(
                rx.heading("Feature Catalog", size="3", color="#f0d264"),
                feature_catalog_table(),
                rx.divider(),
                rx.heading("Labeler Catalog", size="3", color="#f0d264"),
                labeler_catalog_table(),
                spacing="3",
                width="100%",
            ),
            value="catalog",
        ),
        type="single",
        collapsible=True,
        width="100%",
    )


# =============================================================================
#  PUBLIC API
# =============================================================================
def tutorial_section() -> rx.Component:
    """Tutorial UI lengkap untuk diletakkan di Tab_Research(), bawah Session_Chart()."""
    return rx.vstack(
        # === Header ===
        rx.vstack(
            rx.hstack(
                rx.icon("graduation-cap", size=24, color="#f0d264"),
                rx.heading(
                    "Tutorial Pilar 1 — Data, Feature, Label & Analytics",
                    size="6",
                    color="#f0d264",
                ),
                spacing="3",
                align="center",
            ),
            rx.text(
                "Workflow end-to-end Pilar 1: ambil data → feature engineering → "
                "resample → labeling → analytics. Semua pakai modul produksi (bukan demo).",
                size="2",
                color="gray",
            ),
            spacing="2",
            align="start",
            width="100%",
            padding_y="20px",
        ),
        # === Steps ===
        _step1_data(),
        _step2_feature(),
        _step3_resample(),
        _step4_labeler(),
        _run_panel(),
        _step5_output(),
        _catalog_reference(),
        spacing="4",
        width="100%",
        align="start",
        padding_top="30px",
        key="Tutorial_Section",
    )


__all__ = ["tutorial_section"]
