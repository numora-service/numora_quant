"""Sub-tab Simulasi halaman Strategy: chart candle dengan trade arsip, indikator dari daftar, dan profil rentang.

Tata letaknya meniru TradingView: tombol "Indikator" membuka daftar; indikator terpasang muncul di kiri atas chart
dengan ikon mata (sembunyikan), gerigi (setting), dan silang (hapus); setting tampil sebagai panel mengambang di atas
chart. Chart digambar `assets/numora_live_chart.js` (pustaka yang sama dengan halaman Execution). Tombol "Setting"
membuka dock kaca enam kartu (`_sim_settings.py`) yang tata letaknya menyalin panel setting chart tab Research.

Ada dua chart, dipilih lewat saklar di atas kendali: "Pengujian" menggambar trade arsip satu catatan di rentang
data catatan itu; "Bebas" menggambar candle saja di tanggal mana pun di luar holdout, untuk bereksperimen dengan
indikator, skrip, dan profil.

Sub-tab ini penampil: tidak ada strategi yang dijalankan dan hitungan pengujian tidak bertambah.
"""

import reflex as rx

from numora_quant._quant_core_calculation._2_strategy import chart_indicators as ci
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import sim_view as sim
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.date_navigator import date_navigator
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_chart_opt import Chart_State

from ._parts import BORDER, _card, _note, _row, _section, _table
from ._sim_settings import settings_bar, settings_dock
from ._sim_states import (
    CHART_ID,
    HOUR_CHART_ID,
    MINUTE_CHART_ID,
    MODES,
    RANGE_EVENT_ID,
    TOOL_RANGE,
    Sim_State,
)

S = Sim_State
BG = "#131722"
FLOAT_BG = "rgba(24, 28, 39, 0.97)"
CHART_HEIGHT = "640px"
DRILL_HEIGHT = "560px"
DRILL_GUIDE = (
    "Cara pakai: pilih satu tanggal di navigator tanggal (tanggal pertama yang diklik dipakai), atau tekan Session "
    "trade ini. Panel per jam menggambar session itu, satu candle per timeframe panel. Klik nomor blok untuk membuka "
    "blok itu di panel per menit; boleh banyak dan boleh tidak berurutan. Indikator dan setting profil (tombol "
    "Indikator profil: Footprint, TPO, Volume Profile, Delta, CVD) sama dengan chart utama, kecuali garis strategi "
    "dan profil rentang seretan yang hanya ada di chart utama. Timeframe kedua panel diisi di kartu Umum panel "
    "Indikator profil."
)
NUMBERS = {"font_variant_numeric": "tabular-nums"}
LEGEND_TEXT = {"text_shadow": "0 0 3px #131722, 0 0 3px #131722", **NUMBERS}
LEGEND_LINE = {**LEGEND_TEXT, "white_space": "nowrap", "flex_shrink": "0"}  # satu indikator = satu baris
LEGEND_CUT = {
    **LEGEND_TEXT,
    "white_space": "nowrap",
    "overflow": "hidden",
    "text_overflow": "ellipsis",
    "min_width": "0",
}
SETTINGS_NOTE = "Mengubah angka di sini hanya mengubah gambar. Trade arsip tidak berubah dan ini bukan pengujian."
GUIDE = (
    "Cara baca: tiap trade arsip digambar sebagai kotak. Area merah = jarak harga masuk ke stop (risiko yang "
    "dipasang). Area hijau atau merah pekat = jarak harga masuk ke harga keluar (hasil). Segitiga = masuk, silang = "
    "keluar. Trade yang sedang dipilih bergaris tepi lebih terang. Harga masuk dan keluar sudah termasuk slippage; "
    "hasil bersih sudah dikurangi fee dan funding."
)
FREE_GUIDE = (
    "Chart bebas: candle futures coin aktif (pilih di kanan atas halaman) yang sudah diunduh, tanpa trade. Isi "
    "timeframe dan jumlah candle lalu tekan "
    "Tampilkan; panah menggeser satu layar ke kiri atau kanan; Cari membuka layar mulai tanggal yang diisi; tab "
    "tanggal di tepi bawah layar membuka session pilihan. Pasang indikator, skrip, dan profil sesukamu."
)
MODE_GUIDE = (
    "Bebas = bereksperimen di tanggal mana pun (tanpa trade). Pengujian = trade arsip dari catatan backtest, hanya "
    "di rentang data catatan itu."
)
TABLE_GUIDE = (
    "Cara baca tabel: satu baris = satu trade yang terlihat di chart. Klik baris untuk menaruh trade itu di tengah "
    "layar. Bersih = hasil setelah fee, slippage, dan funding (USDT). R = hasil dibagi risiko awal (jarak masuk ke "
    "stop); -1R berarti kena stop penuh. Biaya = fee + slippage. Lipatan = nomor jendela walk-forward."
)


def _icon_button(icon: str, title: str, on_click, **props) -> rx.Component:
    return rx.icon_button(
        rx.icon(icon, size=13), size="1", variant="soft", color_scheme="gray", title=title, on_click=on_click, **props
    )


def _text_input(label: str, name: str, value, width: str, placeholder: str = "") -> rx.Component:
    """Isian bebas; batasnya diperiksa saat tombolnya ditekan, dan yang salah ditolak dengan pesan."""
    return rx.vstack(
        rx.text(label, size="1", color_scheme="gray"),
        rx.input(
            value=value,
            placeholder=placeholder,
            aria_label=label,
            size="1",
            width=width,
            on_change=lambda v: S.set_text(name, v),
        ),
        spacing="1",
        align="stretch",
        min_width="0",
    )


# ---------------------------------------------------------------------- kendali di atas chart
def _controls() -> rx.Component:
    call = f"window.NumoraLive && window.NumoraLive.{{}}('{CHART_ID}'{{}})"
    return rx.vstack(
        rx.flex(
            rx.segmented_control.root(
                *[rx.segmented_control.item(name, value=name) for name in MODES],
                value=S.Mode,
                size="1",
                on_change=S.set_mode,
            ),
            rx.text(MODE_GUIDE, size="1", color_scheme="gray"),
            align="center",
            wrap="wrap",
            spacing="3",
            width="100%",
        ),
        rx.flex(
            rx.cond(
                S.Free,
                rx.vstack(
                    rx.text("Geser layar", size="1", color_scheme="gray"),
                    rx.flex(
                        _icon_button("chevron-left", "Satu layar lebih lama", S.step(-1)),
                        _icon_button("chevron-right", "Satu layar lebih baru", S.step(1)),
                        align="center",
                        spacing="1",
                    ),
                    spacing="1",
                ),
                rx.fragment(
                    rx.vstack(
                        rx.text("Catatan pengujian (yang arsip trade-nya tersimpan)", size="1", color_scheme="gray"),
                        rx.select(S.Runs, value=S.Run, size="1", width="100%", on_change=lambda v: S.set_run(v)),
                        spacing="1",
                        align="stretch",
                        min_width="0",
                        flex="2 1 320px",
                    ),
                    rx.vstack(
                        rx.text("Trade", size="1", color_scheme="gray"),
                        rx.flex(
                            _icon_button("chevron-left", "Trade sebelumnya", S.step(-1)),
                            rx.input(
                                value=S.Trade_Text,
                                aria_label="Nomor trade",
                                size="1",
                                width="70px",
                                on_change=lambda v: S.set_text("Trade_Text", v),
                            ),
                            rx.text("dari ", S.Total, size="1", color_scheme="gray", white_space="nowrap"),
                            _icon_button("chevron-right", "Trade berikutnya", S.step(1)),
                            align="center",
                            spacing="1",
                        ),
                        spacing="1",
                    ),
                ),
            ),
            rx.vstack(
                rx.text("Jumlah candle (50 sampai ", S.Bars_Max, ")", size="1", color_scheme="gray"),
                rx.input(
                    value=S.Bars_Text,
                    aria_label="Jumlah candle",
                    size="1",
                    width="150px",
                    on_change=lambda v: S.set_text("Bars_Text", v),
                ),
                spacing="1",
                align="stretch",
                min_width="0",
            ),
            _text_input("Timeframe (menit, bebas 1 sampai 1440)", "Timeframe_Text", S.Timeframe_Text, "190px", "60"),
            rx.button(
                "Tampilkan",
                size="1",
                variant="soft",
                on_click=S.go,
                title=rx.cond(
                    S.Free, "Pakai jumlah candle dan timeframe", "Pakai nomor trade, jumlah candle, dan timeframe"
                ),
            ),
            _text_input("Lompat ke tanggal (WITA)", "Date_Text", S.Date_Text, "150px", "2024-03-15"),
            rx.button(
                "Cari",
                size="1",
                variant="soft",
                on_click=S.go_date,
                title=rx.cond(S.Free, "Layar dimulai dari tanggal itu", "Trade pertama sejak tanggal itu"),
            ),
            align="end",
            wrap="wrap",
            spacing="3",
            width="100%",
        ),
        rx.flex(
            rx.button(rx.icon("chart-line", size=13), "Indikator", size="1", on_click=S.set_picker(True)),
            rx.button(
                rx.icon("square-dashed-mouse-pointer", size=13),
                rx.cond(S.Tool == TOOL_RANGE, "Seret di chart (klik untuk batal)", "Profil rentang"),
                size="1",
                variant=rx.cond(S.Tool == TOOL_RANGE, "solid", "soft"),
                color_scheme=rx.cond(S.Tool == TOOL_RANGE, "amber", "gray"),
                title="Volume Profile dan TPO untuk rentang yang kamu seret sendiri di chart",
                on_click=S.toggle_range,
            ),
            settings_bar(),
            rx.flex(
                _icon_button("zoom-in", "Perbesar", rx.call_script(call.format("zoom", ", 0.7"))),
                _icon_button("zoom-out", "Perkecil", rx.call_script(call.format("zoom", ", 1.4"))),
                _icon_button("maximize-2", "Tampilkan semua candle", rx.call_script(call.format("fit", ""))),
                _icon_button("refresh-cw", "Muat ulang catatan dan gambar lagi", S.open),
                spacing="1",
            ),
            rx.flex(
                rx.switch(checked=S.Wheel, size="1", on_change=lambda v: S.set_wheel(v)),
                rx.text("Zoom roda mouse", size="1", color_scheme="gray"),
                align="center",
                spacing="2",
                title="Mati: roda mouse menggulir halaman. Nyala: roda mouse memperbesar dan memperkecil chart.",
            ),
            rx.cond(S.Busy, rx.text("Menyusun...", size="1", color_scheme="gray")),
            align="center",
            wrap="wrap",
            spacing="3",
            width="100%",
        ),
        spacing="2",
        width="100%",
    )


# ---------------------------------------------------------------------- chart, legenda, panel setting
def _legend_row(row, state=S, chart_id: str = CHART_ID) -> rx.Component:
    """Satu indikator terpasang di kiri atas chart: nama dengan angka settingnya, nilai di candle bawah kursor,
    lalu tiga tombol. Keterangan panjang tidak ditulis di chart; ia muncul saat kursor diam di atas nama."""
    shown = row["visible"] == "1"
    return rx.flex(
        rx.box(width="8px", height="8px", border_radius="2px", background=row["color"], flex_shrink="0"),
        rx.text(
            row["title"],
            size="1",
            weight="medium",
            opacity=rx.cond(shown, "1", "0.45"),
            title=row["detail"],
            pointer_events="auto",
            style=LEGEND_LINE,
        ),
        rx.text(id=chart_id + "-v-" + row["id"], size="1", color_scheme="gray", style=LEGEND_CUT),
        rx.cond(
            row["problem"] == "1",
            # Hanya indikator yang TIDAK digambar yang menulis sebabnya, supaya jelas apa yang harus dilakukan.
            rx.text(
                row["detail"],
                size="1",
                color_scheme="orange",
                title=row["detail"],
                pointer_events="auto",
                style=LEGEND_CUT,
                custom_attrs={"data-numora-sim-problem": row["id"]},
            ),
        ),
        rx.flex(
            rx.icon_button(
                rx.cond(shown, rx.icon("eye", size=12), rx.icon("eye-off", size=12)),
                size="1",
                variant="ghost",
                color_scheme="gray",
                title="Sembunyikan atau tampilkan",
                on_click=state.toggle(row["id"]),
            ),
            rx.cond(
                row["settings"] == "1",
                rx.icon_button(
                    rx.icon("settings", size=12),
                    size="1",
                    variant="ghost",
                    color_scheme="gray",
                    title="Setting",
                    on_click=state.edit(row["id"]),
                ),
            ),
            rx.icon_button(
                rx.icon("x", size=12),
                size="1",
                variant="ghost",
                color_scheme="gray",
                title="Hapus dari chart",
                on_click=state.remove(row["id"]),
            ),
            align="center",
            spacing="2",
            padding_left="4px",
            pointer_events="auto",
            flex_shrink="0",
        ),
        align="center",
        spacing="2",
        min_height="20px",
        max_width="100%",
        padding="0 4px",
        margin_left="-4px",
        border_radius="4px",
        background="rgba(19, 23, 34, 0.6)",  # supaya nama indikator terbaca di atas candle
    )


def _field(row, state=S) -> rx.Component:
    """Satu isian panel setting: saklar untuk pilihan nyala atau mati, selain itu angka bebas."""
    return rx.box(
        # Judul kelompok (mis. "Profil", "Footprint") di atas isian pertama kelompok itu.
        rx.cond(row["head"] != "", rx.box(_section(row["head"]), padding="2px 0 4px 0")),
        rx.cond(
            row["kind"] == ci.BOOL,
            rx.flex(
                rx.text(row["label"], size="1"),
                rx.switch(checked=row["value"] == "1", size="1", on_change=lambda v: state.set_switch(row["key"], v)),
                justify="between",
                align="center",
                spacing="3",
            ),
            rx.flex(
                rx.text(row["label"], size="1"),
                rx.input(
                    value=row["value"],
                    aria_label=row["label"],
                    size="1",
                    width="96px",
                    on_change=lambda v: state.set_field(row["key"], v),
                ),
                justify="between",
                align="center",
                spacing="3",
            ),
        ),
        rx.cond(row["hint"] != "", rx.text(row["hint"], size="1", color_scheme="gray")),
        width="100%",
    )


def _about(label: str, text) -> rx.Component:
    return rx.box(_section(label), rx.text(text, size="1", color_scheme="gray"), width="100%")


def _settings_panel(state=S, chart_id: str = CHART_ID, note: str = SETTINGS_NOTE) -> rx.Component:
    """Panel setting mengambang di kanan atas chart (muncul saat ikon gerigi diklik)."""
    return rx.cond(
        state.Edit_Id != "",
        rx.vstack(
            rx.flex(
                rx.text(state.Edit["title"], size="2", weight="bold"),
                rx.icon_button(
                    rx.icon("x", size=13),
                    size="1",
                    variant="ghost",
                    color_scheme="gray",
                    title="Tutup",
                    on_click=state.close_edit,
                ),
                justify="between",
                align="center",
                width="100%",
            ),
            rx.foreach(state.Edit_Fields, lambda row: _field(row, state)),
            rx.cond(state.Edit_Error != "", rx.text(state.Edit_Error, size="1", color_scheme="orange")),
            rx.flex(
                rx.button("Terapkan", size="1", on_click=state.apply_edit),
                rx.button("Bawaan", size="1", variant="soft", color_scheme="gray", on_click=state.reset_edit),
                spacing="2",
            ),
            _about("Kegunaan", state.Edit["use"]),
            _about("Cara baca", state.Edit["read"]),
            _about("Batasan", state.Edit["limits"]),
            _note(note),
            id=f"{chart_id}-settings",
            position="absolute",
            top="8px",
            right="76px",
            width="300px",
            max_width="calc(100% - 90px)",
            max_height="calc(100% - 16px)",
            overflow_y="auto",
            z_index="6",
            spacing="2",
            padding="10px 12px",
            background=FLOAT_BG,
            border=BORDER,
            border_radius="10px",
            box_shadow="0 8px 24px rgba(0,0,0,0.45)",
        ),
    )


def _legend_fold(state=S) -> rx.Component:
    """Panah kecil di bawah legenda: melipat daftar indikator supaya chart lega; angka = jumlah indikator."""
    return rx.cond(
        state.Legend.length() > 0,
        rx.flex(
            rx.icon_button(
                rx.cond(state.Legend_Open, rx.icon("chevron-up", size=12), rx.icon("chevron-down", size=12)),
                size="1",
                variant="ghost",
                color_scheme="gray",
                title=rx.cond(state.Legend_Open, "Lipat daftar indikator", "Buka daftar indikator"),
                on_click=state.toggle_legend,
                custom_attrs={"data-numora-sim-legend-fold": "1"},
            ),
            rx.cond(
                state.Legend_Open,
                rx.fragment(),
                rx.text(
                    state.Legend.length().to_string() + " indikator", size="1", color_scheme="gray", style=LEGEND_LINE
                ),
            ),
            align="center",
            spacing="2",
            padding_top="2px",
            pointer_events="auto",
        ),
    )


def _chart() -> rx.Component:
    def line(suffix: str) -> rx.Component:
        return rx.text(id=f"{CHART_ID}-{suffix}", size="1", color_scheme="gray", style=LEGEND_TEXT)

    return rx.box(
        rx.box(id=CHART_ID, width="100%", height="100%"),
        rx.vstack(
            line("legend"),
            line("profile"),
            line("trade"),
            rx.cond(S.Legend_Open, rx.foreach(S.Legend, lambda row: _legend_row(row))),
            _legend_fold(),
            position="absolute",
            top="6px",
            left="10px",
            max_width="calc(100% - 90px)",
            z_index="3",
            spacing="0",
            pointer_events="none",
        ),
        _settings_panel(),
        # Diklik oleh chart saat pemilik selesai menyeret profil rentang; lihat `_sim_states.py`.
        rx.el.button(id=RANGE_EVENT_ID, on_click=S.range_event, style={"display": "none"}, aria_hidden="true"),
        position="relative",
        width="100%",
        height=CHART_HEIGHT,
        background=BG,
        border=BORDER,
        border_radius="10px",
        overflow="hidden",
    )


# ---------------------------------------------------------------------- daftar indikator
def _listing_row(row, state=S) -> rx.Component:
    taken = row["taken"] == "1"
    return rx.box(
        rx.cond(row["first"] == "1", rx.box(_section(row["group"]), padding="6px 0 2px 0")),
        rx.box(
            rx.flex(
                rx.text(row["name"], size="2", weight="medium"),
                rx.text(rx.cond(taken, "sudah terpasang", row["where"]), size="1", color_scheme="gray"),
                justify="between",
                align="center",
                spacing="3",
            ),
            rx.text(row["use"], size="1", color_scheme="gray"),
            padding="6px 8px",
            border_radius="6px",
            opacity=rx.cond(taken, "0.45", "1"),
            cursor=rx.cond(taken, "default", "pointer"),
            _hover={"background": "rgba(255,255,255,0.07)"},
            on_click=rx.cond(taken, rx.noop(), state.add(row["key"])),
        ),
        width="100%",
    )


def _picker(state=S) -> rx.Component:
    """Kotak pilih indikator: kotak cari di atas, daftar terkelompok di bawah. Klik satu baris untuk memasang."""
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title("Indikator", size="3"),
            rx.dialog.description(
                "Klik satu indikator untuk memasangnya di chart. Angkanya (periode dan lain-lain) diatur lewat ikon "
                "gerigi di samping nama indikator pada chart.",
                size="1",
                color_scheme="gray",
            ),
            rx.input(
                value=state.Search,
                placeholder="Cari, mis. ema, profil, volatilitas",
                aria_label="Cari indikator",
                size="2",
                width="100%",
                margin_top="8px",
                on_change=lambda v: state.set_search(v),
            ),
            rx.box(
                rx.cond(
                    state.Listing.length() > 0,
                    rx.foreach(state.Listing, lambda row: _listing_row(row, state)),
                    _note("Tidak ada indikator yang cocok dengan kata itu."),
                ),
                max_height="420px",
                overflow_y="auto",
                margin_top="8px",
                padding_right="6px",
            ),
            rx.flex(
                rx.dialog.close(rx.button("Tutup", size="1", variant="soft", color_scheme="gray")),
                justify="end",
                margin_top="10px",
            ),
            max_width="520px",
        ),
        open=state.Picker_Open,
        on_open_change=lambda v: state.set_picker(v),
    )


def indicator_legend(state, chart_id: str) -> rx.Component:
    """Baris legenda indikator (nama, nilai di candle bawah kursor, mata, gerigi, hapus) untuk chart `chart_id`.

    Dipakai chart live Execution. `state` harus punya var dan kejadian bernama sama dengan `Sim_State`: `Legend`,
    `Legend_Open`, `toggle`, `edit`, `remove`, `toggle_legend`.
    """
    return rx.fragment(
        rx.cond(state.Legend_Open, rx.foreach(state.Legend, lambda row: _legend_row(row, state, chart_id))),
        _legend_fold(state),
    )


def indicator_settings(state, chart_id: str, note: str) -> rx.Component:
    """Panel setting mengambang satu indikator untuk chart `chart_id` (Kegunaan, Cara baca, Batasan ikut tampil)."""
    return _settings_panel(state, chart_id, note)


def indicator_picker(state) -> rx.Component:
    """Kotak pilih indikator untuk `state` (daftarnya diisi state itu sendiri)."""
    return _picker(state)


# ---------------------------------------------------------------------- kartu
def _chart_card() -> rx.Component:
    return _card(
        "Chart simulasi",
        "chart-candlestick",
        rx.cond(S.Free, _note(FREE_GUIDE), _note(GUIDE)),
        _controls(),
        rx.cond(S.Error != "", rx.callout(S.Error, icon="triangle-alert", color_scheme="orange", size="1")),
        _chart(),
        rx.foreach(S.Notes, _note),
        rx.cond(S.Free, rx.fragment(), _note(sim.NOT_A_TEST)),  # chart bebas: keterangannya sudah ada di `Notes`
    )


def _screen_card() -> rx.Component:
    """Chart bebas: keterangan layar saja (tidak ada trade)."""
    head = S.Head
    return _card(
        "Layar chart bebas",
        "monitor",
        _row("Simbol", head["symbol"]),
        _row("Timeframe", head["timeframe"]),
        _row("Rentang layar", head["window"]),
        _row("Candle di layar", head["candles"]),
        _note(
            "Chart bebas tidak menjalankan strategi dan tidak menggambar trade. Aturan masuk dan keluar baru "
            "dianggap teruji bila dijalankan di halaman Backtest, karena di sana biaya dihitung dan pengujiannya "
            "tercatat. Holdout tetap terkunci di kedua chart."
        ),
    )


def _trade_card() -> rx.Component:
    head = S.Head
    return _card(
        "Trade terpilih dan layar",
        "crosshair",
        _section("Trade terpilih"),
        _row("Trade", head["trade"]),
        _row("Masuk", head["trade_entry"], "Harga masuk sudah termasuk slippage."),
        _row("Keluar", head["trade_exit"], "Alasan keluar di dalam kurung."),
        _row("Stop awal", head["trade_stop"]),
        _row("Hasil bersih", head["trade_result"], "Setelah fee, slippage, dan funding."),
        _row("Biaya", head["trade_cost"]),
        _row("Lipatan walk-forward", head["trade_fold"]),
        _section("Layar"),
        _row("Catatan", head["record"]),
        _row("Strategi", head["strategy"]),
        _row("Jenis uji", head["kind"]),
        _row("Putusan checklist", head["verdict"], "Putusan tersimpan catatan ini. Bukan rekomendasi."),
        _row("Simbol", head["symbol"]),
        _row("Timeframe", head["timeframe"]),
        _row("Rentang layar", head["window"]),
        _row("Candle di layar", head["candles"]),
        _row("Trade di layar", head["trades_window"], "Trade yang terlihat dari semua trade catatan ini."),
        _row("Hasil bersih trade di layar", head["net_window"], "Jumlah hasil bersih trade yang terlihat saja."),
        _row("Hasil bersih seluruh catatan", head["net_total"], "Angka yang sama dengan sub-tab Detail."),
    )


def _table_card() -> rx.Component:
    def line(row) -> rx.Component:
        return rx.table.row(
            rx.table.cell(row["no"]),
            rx.table.cell(row["side"]),
            rx.table.cell(row["entry_time"]),
            rx.table.cell(row["entry"]),
            rx.table.cell(row["exit_time"]),
            rx.table.cell(row["exit"]),
            rx.table.cell(row["reason"]),
            rx.table.cell(row["held"]),
            rx.table.cell(row["net"]),
            rx.table.cell(row["r"]),
            rx.table.cell(row["cost"]),
            rx.table.cell(row["fold"]),
            background=rx.cond(row["selected"] == "1", "rgba(255,255,255,0.08)", "transparent"),
            cursor="pointer",
            style=NUMBERS,
            on_click=S.pick(row["no"]),
        )

    return _card(
        "Trade di layar",
        "table",
        _note(TABLE_GUIDE),
        _table(
            [
                "No",
                "Arah",
                "Masuk (WITA)",
                "Harga masuk",
                "Keluar (WITA)",
                "Harga keluar",
                "Alasan",
                "Candle",
                "Bersih",
                "R",
                "Biaya",
                "Lipatan",
            ],
            S.Rows,
            line,
            "Tidak ada trade di layar ini.",
            max_height="360px",
        ),
    )


def _usage_card() -> rx.Component:
    return _card(
        "Kegunaan, cara baca, batasan",
        "info",
        _section("Kegunaan"),
        _note(
            "Melihat di mana strategi masuk dan keluar pada chart, di samping indikator yang kamu pilih sendiri. "
            "Dipakai untuk memeriksa apakah trade yang tercatat masuk akal, bukan untuk mencari aturan baru."
        ),
        _section("Dua chart"),
        _note(
            "Saklar di atas kendali memilih chartnya. Pengujian: trade arsip satu catatan backtest atau "
            "walk-forward, hanya di rentang data yang dipakai catatan itu. Bebas: candle saja di tanggal mana pun "
            "yang datanya sudah diunduh, untuk mengamati pasar dan mencoba indikator, skrip, dan profil. Indikator "
            "yang terpasang dibawa saat pindah chart; garis strategi dan profil rentang seretan tidak. Ide dari "
            "chart Bebas menjadi strategi setelah ditulis sebagai aturan dan dijalankan di halaman Backtest."
        ),
        _section("Cara pakai"),
        _note(
            "Tombol Indikator membuka daftar; klik satu untuk memasang. Di kiri atas chart, ikon mata menyembunyikan, "
            "gerigi membuka setting (periode dan lain-lain), silang menghapus. Tombol Profil rentang lalu seret di "
            "chart membuat Volume Profile dan TPO untuk rentang itu; seret tepinya untuk mengubah, seret batang di "
            "dasar kotaknya untuk memindahkan."
        ),
        _note(
            "Tombol Indikator profil membuka panel enam kartu seperti di tab Research: Footprint, TPO, Volume "
            "Profile, Volume Delta (semuanya untuk profil tiap session di layar), CVD, dan Umum. Saklar berlaku "
            "seketika; angka "
            "berlaku saat kotaknya ditinggalkan. Setting profil disimpan di browser lewat tombol Simpan di kartu "
            "Umum. Indikator lain (EMA, RSI, CVD, skrip) bisa disimpan dengan nama di kartu Umum, lalu dimuat lagi "
            "dengan mengeklik namanya."
        ),
        _note(
            "Pindah tanggal: klik tab tanggal di tepi bawah layar. Pilih tahun dan bulan di kiri, lalu klik tanggal "
            "di kanan atau candle di chart bulanan. Chart membuka session tanggal itu (08.00 sampai 08.00 WITA); "
            "beberapa tanggal yang dicentang dibuka sebagai satu rentang dari yang pertama sampai yang terakhir. "
            "Pilihan tanggal ini sama dengan yang di tab Research."
        ),
        _section("Batasan"),
        _note(
            "Garis strategi pada walk-forward memakai parameter lipatan yang jendela ujinya memuat candle itu, jadi "
            "di batas lipatan garis bisa melompat. Volume Profile dan TPO dihitung dari candle 1 menit, bukan dari "
            "tiap transaksi. Mencocokkan indikator dengan trade yang sudah terjadi mudah menghasilkan pola yang "
            "kebetulan: aturan baru tetap harus diuji lewat backtest yang tercatat."
        ),
        _note(sim.NO_FOOTPRINT),
    )


# ---------------------------------------------------------------------- panel per jam dan per menit
def _drill_chart(chart_id: str) -> rx.Component:
    """Kotak satu chart lightweight. Baris keterangan ber-id `<chart>-legend` dst. diisi oleh pustaka chart."""

    def line(suffix: str) -> rx.Component:
        return rx.text(id=f"{chart_id}-{suffix}", size="1", color_scheme="gray", style=LEGEND_TEXT)

    return rx.box(
        rx.box(id=chart_id, width="100%", height="100%"),
        rx.vstack(
            line("legend"),
            line("profile"),
            line("trade"),
            position="absolute",
            top="6px",
            left="10px",
            max_width="calc(100% - 90px)",
            z_index="3",
            spacing="0",
            pointer_events="none",
        ),
        position="relative",
        width="100%",
        height=DRILL_HEIGHT,
        background=BG,
        border=BORDER,
        border_radius="10px",
        overflow="hidden",
    )


def _block_button(row) -> rx.Component:
    return rx.button(
        row["i"],
        size="1",
        variant=rx.cond(row["on"] == "1", "solid", "soft"),
        title=row["title"],
        on_click=S.toggle_block(row["i"]),
        custom_attrs={"data-numora-sim-block": row["i"], "data-selected": row["on"]},
    )


def _block_selector() -> rx.Component:
    """Pemilih blok bernomor, tata letaknya sama dengan `Hour_Selector` tab Research."""
    return rx.vstack(
        rx.flex(
            rx.text(S.Block_Label, size="2"),
            rx.foreach(S.Block_Buttons, _block_button),
            spacing="1",
            wrap="wrap",
            align="center",
        ),
        rx.flex(
            rx.text("Pilih cepat:", size="1", color_scheme="gray"),
            rx.button("Semua", size="1", variant="outline", on_click=S.all_blocks),
            rx.button("Hapus", size="1", variant="outline", color_scheme="gray", on_click=S.clear_blocks),
            spacing="1",
            wrap="wrap",
            align="center",
        ),
        spacing="2",
        align="start",
        width="100%",
    )


def _drill_card() -> rx.Component:
    def problem(text) -> rx.Component:
        return rx.cond(text != "", rx.callout(text, icon="triangle-alert", color_scheme="orange", size="1"))

    return _card(
        "Per jam dan per menit (satu session)",
        "layers",
        _note(DRILL_GUIDE),
        rx.flex(
            rx.text("Session:", size="2", color_scheme="gray"),
            rx.text(rx.cond(S.Drill_Day != "", S.Drill_Day, "belum dipilih"), size="2", weight="medium"),
            rx.button(
                rx.icon("crosshair", size=14),
                rx.cond(S.Free, "Session terakhir di layar", "Session trade ini"),
                size="1",
                variant="soft",
                title=rx.cond(
                    S.Free,
                    "Buka session yang memuat candle terakhir di chart utama",
                    "Buka session yang memuat trade yang sedang tampil di chart utama",
                ),
                on_click=S.drill_trade,
            ),
            rx.cond(
                S.Drill_Day != "",
                rx.button("Tutup panel", size="1", variant="outline", color_scheme="gray", on_click=S.close_drill),
            ),
            align="center",
            spacing="2",
            wrap="wrap",
        ),
        rx.cond(
            S.Drill_Day != "",
            rx.vstack(
                _section("Per jam"),
                problem(S.Hour_Error),
                _drill_chart(HOUR_CHART_ID),
                rx.foreach(S.Hour_Notes, _note),
                _section("Per menit"),
                _block_selector(),
                rx.cond(
                    S.Blocks.length() > 0,
                    rx.vstack(
                        problem(S.Minute_Error),
                        _drill_chart(MINUTE_CHART_ID),
                        rx.foreach(S.Minute_Notes, _note),
                        spacing="2",
                        width="100%",
                        align="stretch",
                    ),
                    _note("Klik salah satu nomor blok untuk membuka panel per menit."),
                ),
                rx.cond(S.Free, _note(sim.FREE_NOTE), _note(sim.NOT_A_TEST)),
                spacing="2",
                width="100%",
                align="stretch",
            ),
        ),
    )


def sim_tab() -> rx.Component:
    """Isi sub-tab Simulasi. `on_mount` memicu pembacaan catatan dan gambar pertama."""
    return rx.vstack(
        _chart_card(),
        rx.cond(S.Ready, _drill_card()),
        rx.cond(S.Ready & S.Free, _screen_card()),
        rx.cond(
            S.Ready & ~S.Free,
            rx.grid(
                _trade_card(),
                _table_card(),
                columns=rx.breakpoints(initial="1", lg="minmax(0, 1fr) minmax(0, 2fr)"),
                spacing="3",
                width="100%",
            ),
        ),
        _usage_card(),
        _picker(),
        settings_dock(),
        # Navigator tanggal kaca milik Research (tahun, bulan, chart bulanan, tanggal). Chartnya Plotly; chart
        # Simulasi tetap lightweight. Memilih tanggal membuka chart Simulasi di tanggal itu.
        date_navigator(on_pick=S.open_days),
        spacing="3",
        width="100%",
        align="stretch",
        # Chart session Research tidak tampil di sini: dijeda agar klik tanggal tidak menunggu hitungannya.
        on_mount=[Chart_State.pause_figures, S.open],
    )
