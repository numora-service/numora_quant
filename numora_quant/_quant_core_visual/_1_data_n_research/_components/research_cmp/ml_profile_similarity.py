"""Tab Machine Learning: Kemiripan Profil Sesi (jarak Wasserstein-1).

Halaman pembaca murni: hanya membaca tabel Parquet hasil `scripts/build_profile_similarity.py`
di `_offline_data/BTCUSDT/analysis/profile_similarity/`. Tidak menghitung ulang profil dari
candle 1 menit di layar, dan tidak menghitung return atau sinyal trading.
"""

from __future__ import annotations

import math

import plotly.graph_objects as go
import reflex as rx

from numora_quant._quant_core_calculation._1_data_n_research.analytics.ml import (
    profile_similarity as ps,
)
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.chart_settings_panel import (
    _DOCK_STYLE,
)
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.ml_gmm import (
    BG,
    _card,
    _number_row,
    _section,
    usage_card,
)
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_chart_opt import (
    DATA_DIR_BASE,
)

BUILD_CMD = "python scripts/build_profile_similarity.py --start 2020-01-01 --end 2026-04-30"
MAIN_COLOR = "#FFA726"
NEIGHBOR_COLORS = ("#64B5F6", "#81D4FA", "#B39DDB", "#CE93D8", "#90A4AE", "#B0BEC5", "#CFD8DC")
NOVELTY_MODES = ("Sesama nama hari", "Semua hari")

USAGE = {
    "Kemiripan Profil (Wasserstein-1)": (
        "Membandingkan BENTUK sebaran volume tiap sesi harian (08.00-08.00 WITA) setelah harga dipetakan ke posisi "
        "0% (Low sesi) sampai 100% (High sesi) dan total volume disamakan menjadi 1.",
        "Membantu melihat apakah bentuk sesi tertentu mirip sesi-sesi lampau atau sedang tidak biasa dibanding "
        "kebiasaan akhir-akhir ini, tanpa terganggu beda tingkat harga, lebar range, atau besar volume.",
        "Jarak 0 berarti bentuk identik; makin besar makin berbeda. Persentil 'tidak biasa' 90% berarti bentuk sesi "
        "itu lebih menyimpang dari 90% sesi lampau. Warna oranye makin pekat = persentase makin tinggi.",
        "Alat deskriptif riset, BUKAN ramalan arah harga dan BUKAN strategi trading. Sesi yang bentuknya mirip belum "
        "tentu berlanjut dengan cara yang sama. Data dibangun maksimal sampai 30 Apr 2026 (holdout tidak dibuka).",
    ),
    "Normalisasi Nama Hari": (
        "Membandingkan skor 'tidak biasa' sebuah sesi dengan sesi-sesi lampau yang BERNAMA HARI SAMA (misalnya "
        "Sabtu dibanding Sabtu-Sabtu sebelumnya).",
        "Mencegah akhir pekan (Sabtu-Minggu) otomatis tampak aneh hanya karena pola volumenya berbeda dari hari kerja.",
        "Bandingkan 'Persentil sesama nama hari' dengan 'Persentil semua hari'. Bila keduanya tinggi, bentuk sesi "
        "memang tidak biasa bahkan untuk nama hari tersebut.",
        "Pada awal riwayat, jumlah kejadian hari yang sama masih sedikit sehingga persentil baru stabil setelah "
        "beberapa bulan.",
    ),
}


def _fmt_num(value: float, digits: int = 0) -> str:
    if not math.isfinite(value):
        return "-"
    return f"{value:,.{digits}f}".translate(str.maketrans(",.", ".,"))


def _fmt_pct(value: float, digits: int = 1) -> str:
    return "-" if not math.isfinite(value) else f"{_fmt_num(value * 100.0, digits)}%"


def _empty_fig(message: str = "Belum ada data profil.") -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(text=message, showarrow=False, font={"color": "#90A4AE", "size": 13})
    fig.update_layout(
        paper_bgcolor=BG,
        plot_bgcolor=BG,
        font={"color": "#D1D4DC"},
        margin={"l": 20, "r": 20, "t": 20, "b": 20},
        xaxis={"visible": False},
        yaxis={"visible": False},
    )
    return fig


def _plot(figure: go.Figure, height: str) -> rx.Component:
    return rx.box(
        rx.plotly(
            data=figure,
            width="100%",
            height=height,
            config={"displaylogo": False, "scrollZoom": False},
        ),
        width="100%",
        min_height=height,
        border="1px solid #2b2b43",
        border_radius="8px",
        overflow="hidden",
    )


def _note(text: str | rx.Var[str]) -> rx.Component:
    return rx.text(text, size="1", color_scheme="gray")


class Profile_Sim_State(rx.State):
    """State pembaca Parquet untuk halaman Kemiripan Profil di tab Machine Learning."""

    Target: str = ""
    Top_K: str = "5"
    History_Bars: str = "120"
    Novelty_Mode: str = NOVELTY_MODES[0]
    Panel_Open: bool = False
    Has_Data: bool = False
    Status: str = ""
    Version: int = 0
    _store: ps.SimilarityStore | None = None

    @staticmethod
    def _parse_int(text: str, default: int, low: int, high: int) -> int:
        try:
            val = float(str(text).replace(",", "."))
        except ValueError:
            return default
        return int(min(max(val, low), high)) if math.isfinite(val) else default

    @rx.event
    def load(self) -> None:
        loaded = ps.load_similarity_store(DATA_DIR_BASE)
        self._store = loaded
        if loaded is None or loaded.sessions.empty:
            self.Has_Data = False
            self.Target = ""
            self.Status = ""
            self.Version += 1
            return
        self.Has_Data = True
        dates = loaded.sessions["date"].astype(str).tolist()
        if self.Target not in dates:
            self.Target = dates[-1]
        self.Status = ""
        self.Version += 1

    @rx.event
    def set_value(self, name: str, value: str) -> None:
        if name in ("Top_K", "History_Bars", "Novelty_Mode"):
            setattr(self, name, value)
            self.Version += 1

    @rx.event
    def set_target(self, date_str: str) -> None:
        self.Target = date_str
        if self._store is not None and not self._store.sessions.empty:
            dates = self._store.sessions["date"].astype(str).tolist()
            if date_str and date_str not in dates:
                self.Status = (
                    f"Tanggal {date_str} tidak ada di arsip ({dates[0]} s.d. {dates[-1]}); menampilkan sesi terbaru."
                )
            else:
                self.Status = ""
        self.Version += 1

    @rx.event
    def latest(self) -> None:
        if self._store is not None and not self._store.sessions.empty:
            self.Target = str(self._store.sessions["date"].iloc[-1])
            self.Status = ""
            self.Version += 1

    @rx.event
    def toggle_panel(self) -> None:
        self.Panel_Open = not self.Panel_Open

    def _view(self) -> dict:
        if self._store is None:
            return {}
        k_use = self._parse_int(self.Top_K, 5, 1, 20)
        bars_use = self._parse_int(self.History_Bars, 120, 20, 2500)
        return ps.select_session_view(self._store, self.Target, top_k=k_use, history_bars=bars_use)

    @rx.var
    def Headline(self) -> str:
        _ = self.Version
        view = self._view()
        if not view:
            return ""
        return str(view["wita_label"])

    @rx.var
    def K_Info(self) -> str:
        """Batas k yang benar-benar tersedia, supaya isian yang lebih besar tidak membingungkan."""
        _ = self.Version
        if self._store is None:
            return ""
        saved = int(self._store.meta.get("k", ps.DEFAULT_K))
        asked = self._parse_int(self.Top_K, 5, 1, 20)
        base = f"Arsip menyimpan {saved} sesi paling mirip untuk tiap sesi."
        if asked > saved:
            return (
                f"{base} Isian {asked} ditampilkan sebagai {saved}; untuk menambah, bangun ulang arsip "
                f"dengan scripts/build_profile_similarity.py --k {asked}."
            )
        return base

    @rx.var
    def Meta_Info(self) -> str:
        _ = self.Version
        view = self._view()
        if not view:
            return ""
        m = view["meta"]
        return (
            f"Arsip: {m.get('start_date', '-')} s.d. {m.get('end_date', '-')} "
            f"({m.get('n_sessions', 0)} sesi lengkap, {m.get('bins', 50)} bin, "
            f"jendela {m.get('window', 20)} sesi, batas holdout: {m.get('holdout_policy', '-')})."
        )

    @rx.var
    def Summary_Cards(self) -> list[list[str]]:
        """Kartu ringkasan: [judul, angka, keterangan, opacity_str] memakai satu warna oranye."""
        _ = self.Version
        view = self._view()
        if not view:
            return []
        top_label = view["nearest"][0]["date"] if view["nearest"] else "-"
        top_dist = _fmt_num(view["nearest"][0]["distance"], 4) if view["nearest"] else "-"
        return [
            [
                "Jarak tidak biasa",
                _fmt_num(view["novelty_dist"], 4),
                "Wasserstein-1 ke rata-rata sesi sebelumnya (0 = sama persis)",
                str(view["novelty_opacity"]),
            ],
            [
                "Persentil sesama nama hari",
                _fmt_pct(view["novelty_pct_same_day"], 1),
                f"Dibanding sesi {view['day_name']} lampau saja",
                str(view["same_day_opacity"]),
            ],
            [
                "Persentil semua hari",
                _fmt_pct(view["novelty_pct"], 1),
                "Dibanding seluruh sesi lampau (semua hari)",
                str(view["novelty_opacity"]),
            ],
            [
                "Sesi lampau paling mirip",
                top_label,
                f"Jarak Wasserstein-1: {top_dist}",
                "0.14",
            ],
        ]

    @rx.var
    def Nearest_Rows(self) -> list[list[str]]:
        """Baris tabel sesi mirip: [peringkat, tanggal_wita, hari, jarak, kemiripan_pct, opacity, range_pct, volume]."""
        _ = self.Version
        view = self._view()
        if not view:
            return []
        rows: list[list[str]] = []
        for item in view["nearest"]:
            rows.append(
                [
                    str(item["rank"]),
                    str(item["wita_label"]),
                    str(item["day_name"]),
                    _fmt_num(float(item["distance"]), 4),
                    _fmt_pct(float(item["similarity"]), 1),
                    str(item["opacity"]),
                    _fmt_pct(float(item["range_pct"]), 2),
                    _fmt_num(float(item["total_volume"]), 0),
                ]
            )
        return rows

    @rx.var
    def Profile_Figure(self) -> go.Figure:
        _ = self.Version
        view = self._view()
        if not view:
            return _empty_fig()
        y_pct = view["bin_centers_pct"]
        fig = go.Figure()
        for idx, item in enumerate(view["nearest"]):
            prof = item["profile"]
            if not prof:
                continue
            color = NEIGHBOR_COLORS[idx % len(NEIGHBOR_COLORS)]
            fig.add_trace(
                go.Scatter(
                    x=[v * 100.0 for v in prof],
                    y=y_pct,
                    mode="lines",
                    name=f"#{item['rank']} {item['date']} ({item['day_name']}, W1={item['distance']:.3f})",
                    line={"color": color, "width": 1.6, "dash": "dot"},
                    opacity=0.85,
                )
            )
        fig.add_trace(
            go.Scatter(
                x=[v * 100.0 for v in view["target_profile"]],
                y=y_pct,
                mode="lines",
                name=f"Terpilih: {view['date']} ({view['day_name']})",
                line={"color": MAIN_COLOR, "width": 3.0},
                fill="tozerox",
                fillcolor="rgba(255,167,38,0.16)",
            )
        )
        fig.update_layout(
            title={
                "text": "Perbandingan Bentuk Volume Profile (0% = Low sesi, 100% = High sesi)",
                "font": {"size": 14},
            },
            paper_bgcolor=BG,
            plot_bgcolor=BG,
            font={"color": "#D1D4DC"},
            xaxis={"title": "Porsi volume per bin (%)", "gridcolor": "rgba(255,255,255,0.08)"},
            yaxis={"title": "Posisi dalam range sesi (%)", "range": [0, 100], "gridcolor": "rgba(255,255,255,0.08)"},
            legend={"orientation": "h", "yanchor": "bottom", "y": -0.28, "xanchor": "left", "x": 0},
            margin={"l": 60, "r": 24, "t": 44, "b": 85},
            hovermode="y unified",
        )
        return fig

    @rx.var
    def Novelty_Figure(self) -> go.Figure:
        _ = self.Version
        view = self._view()
        if not view:
            return _empty_fig()
        dates = view["history_dates"]
        if self.Novelty_Mode == NOVELTY_MODES[0]:
            y_vals = [v * 100.0 if math.isfinite(v) else None for v in view["history_novelty_pct_same_day"]]
            y_title = "Persentil tidak biasa - sesama nama hari (%)"
            selected_y = view["novelty_pct_same_day"] * 100.0 if math.isfinite(view["novelty_pct_same_day"]) else None
        else:
            y_vals = [v * 100.0 if math.isfinite(v) else None for v in view["history_novelty_pct"]]
            y_title = "Persentil tidak biasa - semua hari (%)"
            selected_y = view["novelty_pct"] * 100.0 if math.isfinite(view["novelty_pct"]) else None

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=dates,
                y=y_vals,
                mode="lines",
                name="Riwayat persentil",
                line={"color": "rgba(255,167,38,0.85)", "width": 2.0},
                fill="tozeroy",
                fillcolor="rgba(255,167,38,0.10)",
            )
        )
        if selected_y is not None:
            fig.add_trace(
                go.Scatter(
                    x=[view["date"]],
                    y=[selected_y],
                    mode="markers",
                    name=f"Sesi terpilih ({view['date']})",
                    marker={"color": "#FFFFFF", "size": 10, "line": {"color": MAIN_COLOR, "width": 2.5}},
                )
            )
        fig.add_hline(y=90.0, line_dash="dash", line_color="rgba(255,167,38,0.45)", annotation_text="Persentil 90%")
        fig.update_layout(
            title={
                "text": "Riwayat Skor 'Tidak Biasa' (Kausal, 1 titik = 1 sesi mulai 08.00 WITA)",
                "font": {"size": 14},
            },
            paper_bgcolor=BG,
            plot_bgcolor=BG,
            font={"color": "#D1D4DC"},
            xaxis={"title": "Tanggal sesi (mulai 08.00 WITA)", "gridcolor": "rgba(255,255,255,0.08)"},
            yaxis={"title": y_title, "range": [0, 102], "gridcolor": "rgba(255,255,255,0.08)"},
            legend={"orientation": "h", "yanchor": "bottom", "y": -0.24, "xanchor": "left", "x": 0},
            margin={"l": 60, "r": 24, "t": 44, "b": 70},
            hovermode="x unified",
        )
        return fig


def _panel() -> rx.Component:
    s = Profile_Sim_State
    return rx.box(
        rx.flex(
            rx.text("Setting kemiripan profil", size="3", weight="bold"),
            rx.spacer(),
            rx.icon_button(rx.icon("x", size=14), size="1", variant="ghost", on_click=s.toggle_panel),
            align="center",
            spacing="3",
            width="100%",
            flex_shrink="0",
        ),
        rx.flex(
            _card(
                "Tampilan",
                "sliders-horizontal",
                _section("Langsung berlaku"),
                _number_row("Jumlah sesi mirip (k)", "Top_K", "1-20, paling banyak sebanyak isi arsip", state=s),
                _note(s.K_Info),
                _number_row("Riwayat grafik (sesi)", "History_Bars", "20-2500 sesi", state=s),
            ),
            direction="row",
            spacing="2",
            flex="1",
            min_height="0",
            width="100%",
            overflow_x="auto",
            overflow_y="hidden",
            align="stretch",
        ),
        **_DOCK_STYLE,
    )


def _about_block() -> rx.Component:
    return rx.flex(
        *[usage_card(name, *text) for name, text in USAGE.items()],
        wrap="wrap",
        spacing="3",
        width="100%",
        align="stretch",
    )


def _empty_state() -> rx.Component:
    return rx.vstack(
        rx.card(
            rx.vstack(
                rx.text("Arsip Kemiripan Profil belum tersedia", size="3", weight="bold", color_scheme="amber"),
                rx.text(
                    "Analisis berat ini dibangun sekali dari candle 1 menit lalu disimpan ke Parquet agar layar "
                    "tinggal membaca. Jalankan perintah berikut dari akar proyek untuk membangunnya:",
                    size="2",
                ),
                rx.code_block(BUILD_CMD, language="bash"),
                _note("Perintah ini hanya membaca data sampai 30 Apr 2026 (tidak menyentuh holdout)."),
                spacing="2",
                width="100%",
                align="start",
            ),
            width="100%",
        ),
        _about_block(),
        width="100%",
        spacing="3",
        align="start",
    )


def _nearest_table() -> rx.Component:
    s = Profile_Sim_State
    heads = ("#", "Tanggal sesi (WITA)", "Hari", "Jarak W1", "Kemiripan", "Range sesi", "Total volume")
    return rx.vstack(
        rx.text("Sesi Lampau Paling Mirip", size="3", weight="bold"),
        _note(
            "Panduan baca: hanya sesi yang sudah selesai SEBELUM sesi terpilih. Jarak W1 makin kecil berarti "
            "bentuk profil makin mirip; Kemiripan = 1 - jarak W1 (oranye makin pekat = makin mirip)."
        ),
        rx.box(
            rx.table.root(
                rx.table.header(rx.table.row(*[rx.table.column_header_cell(h) for h in heads])),
                rx.table.body(
                    rx.foreach(
                        s.Nearest_Rows,
                        lambda r: rx.table.row(
                            rx.table.cell(r[0]),
                            rx.table.cell(r[1]),
                            rx.table.cell(r[2]),
                            rx.table.cell(r[3]),
                            rx.table.cell(
                                rx.box(
                                    rx.text(r[4], size="1", weight="bold"),
                                    background=f"rgba(255,167,38,{r[5]})",
                                    border_radius="6px",
                                    padding_x="8px",
                                    padding_y="2px",
                                    display="inline-block",
                                )
                            ),
                            rx.table.cell(r[6]),
                            rx.table.cell(r[7]),
                        ),
                    )
                ),
                size="1",
                variant="surface",
            ),
            overflow_x="auto",
            width="100%",
        ),
        width="100%",
        spacing="2",
        align="start",
    )


def profile_similarity() -> rx.Component:
    """Halaman 'Kemiripan profil' di dalam tab Machine Learning (halaman Research)."""
    s = Profile_Sim_State
    return rx.vstack(
        rx.heading("Kemiripan Profil Sesi", size="5"),
        rx.text(
            "Membandingkan bentuk Volume Profile antar sesi harian (08.00-08.00 WITA) memakai jarak Wasserstein-1. "
            "Alat riset deskriptif, bukan sinyal trading.",
            size="2",
            color_scheme="gray",
        ),
        rx.flex(
            rx.button(
                rx.icon("settings-2", size=14),
                "Setting",
                size="2",
                on_click=s.toggle_panel,
                variant=rx.cond(s.Panel_Open, "solid", "surface"),
            ),
            rx.cond(
                s.Has_Data,
                rx.flex(
                    rx.text("Session", size="1", color_scheme="gray"),
                    rx.input(value=s.Target, type="date", size="2", on_change=s.set_target),
                    rx.button("Terbaru", size="1", variant="soft", on_click=s.latest),
                    align="center",
                    spacing="2",
                ),
            ),
            spacing="3",
            wrap="wrap",
            align="center",
        ),
        rx.cond(s.Status != "", rx.text(s.Status, size="2", color_scheme="amber")),
        rx.cond(s.Panel_Open, _panel()),
        rx.cond(
            s.Has_Data,
            rx.vstack(
                rx.card(
                    rx.vstack(
                        rx.text("Ringkasan Sesi Terpilih", size="1", weight="bold", color_scheme="orange"),
                        rx.text(s.Headline, size="5", weight="bold"),
                        rx.flex(
                            rx.foreach(
                                s.Summary_Cards,
                                lambda c: rx.box(
                                    rx.text(c[0], size="1", color_scheme="gray"),
                                    rx.text(c[1], size="4", weight="bold"),
                                    rx.text(c[2], size="1", color_scheme="gray"),
                                    background=f"rgba(255,167,38,{c[3]})",
                                    border="1px solid rgba(255,255,255,0.12)",
                                    border_radius="8px",
                                    padding="10px",
                                    flex="1 1 180px",
                                ),
                            ),
                            wrap="wrap",
                            spacing="2",
                            width="100%",
                        ),
                        spacing="2",
                        width="100%",
                        align="start",
                    ),
                    width="100%",
                ),
                _plot(s.Profile_Figure, "420px"),
                _nearest_table(),
                rx.flex(
                    rx.text("Grafik Skor 'Tidak Biasa'", size="3", weight="bold"),
                    rx.spacer(),
                    rx.segmented_control.root(
                        *[rx.segmented_control.item(m, value=m) for m in NOVELTY_MODES],
                        value=s.Novelty_Mode,
                        on_change=lambda v: Profile_Sim_State.set_value("Novelty_Mode", v),
                        size="1",
                    ),
                    align="center",
                    wrap="wrap",
                    spacing="2",
                    width="100%",
                ),
                _plot(s.Novelty_Figure, "360px"),
                _about_block(),
                _note(s.Meta_Info),
                width="100%",
                spacing="3",
                align="start",
            ),
            _empty_state(),
        ),
        on_mount=s.load,
        width="100%",
        spacing="3",
        align="start",
    )
