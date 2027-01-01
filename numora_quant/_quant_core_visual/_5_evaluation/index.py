"""Halaman Trade Evaluation: menilai trade yang SUDAH terjadi, dari sesi demo maupun akun asli.

Dua sumber, satu tampilan. "Sesi demo" membaca folder sesi engine (paper, replay, testnet / Binance Demo Trading).
"Akun asli" membaca berkas riwayat trade Binance Futures yang diimpor sendiri; aplikasi tidak memakai API key.
Hitungan ada di `_quant_core_calculation/_5_evaluation`; berkas ini hanya tata letak.

Paling banyak enam kartu: Sumber, Ringkasan, Biaya dan eksekusi, Kurva, Rincian, Snapshot dan daftar trade.
Snapshot memakai chart lightweight yang sama dengan chart Simulasi (`assets/numora_live_chart.js`).
"""

import reflex as rx

from numora_quant._components.template.terminal_template import terminal_template
from numora_quant._quant_core_calculation._5_evaluation import view as ev
from numora_quant._quant_core_visual._2_strategy._parts import _card, _note, _row, _section, _table
from numora_quant._quant_core_visual._2_strategy.index import _plot
from numora_quant._quant_core_visual._3_backtest_n_optimizing.index import _line

from ._states import ALL, BREAK_TABS, CHART_ID, SIDE_CHOICES, UPLOAD_ID, Evaluation_State

S = Evaluation_State
GRID_3 = rx.breakpoints(initial="minmax(0, 1fr)", lg="repeat(3, minmax(0, 1fr))")
GRID_2 = rx.breakpoints(initial="minmax(0, 1fr)", lg="minmax(0, 3fr) minmax(0, 2fr)")
SHADE = "rgba(131,200,255,"  # satu warna; yang berubah hanya kepekatannya
R_TAB = "R"
CHART_BG = "#131722"
CHART_HEIGHT = "520px"
CHART_BORDER = "1px solid rgba(255,255,255,0.08)"
LEGEND_TEXT = {"text_shadow": "0 0 3px #131722, 0 0 3px #131722", "font_variant_numeric": "tabular-nums"}
PICKED = "rgba(131,200,255,0.16)"  # baris tabel yang sedang digambar di snapshot
SNAP_GUIDE = (
    "Cara baca snapshot: chart memuat satu hari tempat trade itu masuk (08.00 WITA sampai 08.00 WITA besoknya); "
    "bila trade keluar di hari lain, chart diperpanjang sampai hari keluar. Garis putih = harga masuk. Area merah "
    "= jarak harga masuk ke stop loss (risiko yang dipasang). Area hijau tipis = jarak harga masuk ke take profit. "
    "Area hijau atau merah pekat = jarak harga masuk ke harga keluar (hasil). Segitiga = masuk, silang = keluar. "
    "Trade yang dipilih bergaris tepi putih. Snapshot hanya untuk melihat; pola yang tampak di sini belum teruji."
)
ACCEPT = {
    "text/csv": [".csv"],
    "application/json": [".json"],
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": [".xlsx"],
}
INTRO = (
    "Trade Evaluation = menilai trade yang SUDAH terjadi: berapa hasil bersihnya, berapa yang habis untuk biaya, "
    "kapan dan di sisi mana hasilnya datang, dan seberapa rapi eksekusinya. Kegunaan: membandingkan kenyataan "
    "dengan angka backtest dan menemukan kebocoran (biaya, slippage, jam tertentu). Batasan: halaman ini tidak "
    "menguji strategi dan tidak meramal; trade yang sedikit tidak membuktikan apa pun, dan rincian per hari atau "
    "per jam adalah banyak perbandingan sekaligus sehingga baris yang tampak bagus sering hanya kebetulan."
)
REAL_HELP = (
    "Cara mengisi: di Binance buka Futures, Riwayat Order, tab Riwayat Trade, lalu ekspor. Impor berkasnya di sini "
    "(CSV, XLSX, atau JSON). Kolom yang dibutuhkan: waktu, simbol, sisi BUY/SELL, harga, jumlah; fee dan laba "
    "terealisasi dipakai bila ada. Mulailah dari tanggal saat posisi masih kosong. Berkas hanya disimpan di "
    "komputer ini (folder runtime/real) dan tidak ikut ke GitHub. Tidak ada API key yang dipakai."
)


def _rows(rows) -> rx.Component:
    return rx.foreach(rows, lambda row: _row(row["label"], row["value"], row["hint"]))


def _shade(text, alpha) -> rx.Component:
    """Sel persen: satu warna, nilai tertinggi paling pekat. Tidak ada merah supaya tidak terbaca sebagai minus."""
    return rx.table.cell(text, background=SHADE + alpha + ")")


# ---------------------------------------------------------------------- kartu 1: sumber
def _session_source() -> rx.Component:
    return rx.vstack(
        _note(
            "Sesi = satu kali engine dijalankan di halaman Execution (paper, replay, atau testnet / Binance Demo "
            "Trading). Uangnya simulasi."
        ),
        _line(
            "Sesi",
            rx.select(
                S.Sessions,
                value=S.Session,
                placeholder="belum ada sesi",
                size="1",
                on_change=S.pick,
                custom_attrs={"data-ev-field": "session"},
            ),
            "Folder sesi di runtime/live, terbaru di atas.",
        ),
        spacing="2",
        width="100%",
        align="stretch",
    )


def _real_source() -> rx.Component:
    return rx.vstack(
        _note(REAL_HELP),
        rx.upload(
            rx.flex(
                rx.icon("upload", size=16),
                rx.text("Seret berkas riwayat trade ke sini, atau klik untuk memilih", size="1"),
                align="center",
                justify="center",
                spacing="2",
            ),
            id=UPLOAD_ID,
            multiple=False,
            accept=ACCEPT,
            on_drop=S.import_upload(rx.upload_files(upload_id=UPLOAD_ID)),
            border="1px dashed rgba(255,255,255,0.35)",
            border_radius="8px",
            padding="12px",
            width="100%",
            cursor="pointer",
        ),
        rx.cond(S.Import_Note != "", rx.callout(S.Import_Note, icon="check", color_scheme="gray", size="1")),
        rx.cond(
            S.Import_Error != "",
            rx.callout(S.Import_Error, icon="triangle-alert", color_scheme="orange", size="1"),
        ),
        _line(
            "Berkas impor",
            rx.flex(
                rx.select(
                    S.Imports,
                    value=S.Import,
                    placeholder="belum ada berkas",
                    size="1",
                    on_change=S.pick,
                    custom_attrs={"data-ev-field": "import"},
                ),
                rx.button(
                    rx.icon("trash-2", size=13),
                    size="1",
                    variant="ghost",
                    color_scheme="gray",
                    title="Hapus berkas impor yang dipilih dari komputer ini.",
                    aria_label="Hapus berkas impor",
                    disabled=S.Import == "",
                    on_click=S.delete_import,
                ),
                align="center",
                spacing="2",
            ),
            "Berkas yang sudah diimpor, terbaru di atas.",
        ),
        _line(
            "Modal awal (USDT)",
            rx.input(
                default_value=S.Form["capital"],
                key="ev_capital_" + S.Rev.to_string(),
                type="number",
                aria_label="Modal awal (USDT)",
                placeholder="mis. 1000",
                size="1",
                width="110px",
                on_blur=lambda v: S.set_field("capital", v),
                custom_attrs={"data-ev-field": "capital"},
            ),
            "Saldo akun sebelum trade pertama di berkas. Hanya dipakai untuk angka persen; boleh dikosongkan.",
        ),
        spacing="2",
        width="100%",
        align="stretch",
    )


def _filter() -> rx.Component:
    def date(label: str, key: str, hint: str) -> rx.Component:
        return _line(
            label,
            rx.input(
                value=S.Form[key],
                type="date",
                aria_label=label,
                size="1",
                width="150px",
                on_change=lambda v: S.set_field(key, v),
                custom_attrs={"data-ev-field": key},
            ),
            hint,
        )

    return rx.vstack(
        date("Dari", "start", "Trade yang MASUK sejak hari ini. Hari dimulai 08.00 WITA. Kosong = dari awal."),
        date("Sampai", "end", "Trade yang MASUK sampai hari ini (ikut dihitung). Kosong = sampai akhir."),
        _line(
            "Sisi",
            rx.select.root(
                rx.select.trigger(aria_label="Sisi"),
                rx.select.content(*[rx.select.item(text, value=value) for value, text in SIDE_CHOICES.items()]),
                value=S.Side_Value,
                size="1",
                on_change=lambda v: S.set_field("side", v),
            ),
        ),
        rx.cond(
            S.Symbols.length() > 1,
            _line(
                "Simbol",
                rx.select.root(
                    rx.select.trigger(aria_label="Simbol"),
                    rx.select.content(
                        rx.select.item(ev.ALL_SYMBOLS, value=ALL),
                        rx.foreach(S.Symbols, lambda name: rx.select.item(name, value=name)),
                    ),
                    value=S.Symbol_Value,
                    size="1",
                    on_change=lambda v: S.set_field("symbol", v),
                ),
            ),
        ),
        rx.flex(
            rx.spacer(),
            rx.button(
                rx.icon("rotate-ccw", size=13),
                "Hapus saringan",
                size="1",
                variant="ghost",
                color_scheme="gray",
                on_click=S.reset_filter,
            ),
            width="100%",
        ),
        spacing="2",
        width="100%",
        align="stretch",
    )


def _source_card() -> rx.Component:
    return _card(
        "Sumber",
        "database",
        rx.segmented_control.root(
            *[rx.segmented_control.item(name, value=name) for name in ev.SOURCES],
            value=S.Source,
            on_change=S.set_source,
            size="1",
            width="100%",
        ),
        rx.cond(S.Is_Real, _real_source(), _session_source()),
        _section("Saringan"),
        _filter(),
        rx.cond(S.Ready, rx.vstack(_section("Tentang sumber"), _rows(S.About), spacing="2", width="100%")),
    )


# ---------------------------------------------------------------------- kartu 2 dan 3
def _summary_card() -> rx.Component:
    return _card(
        "Ringkasan",
        "clipboard-check",
        rx.cond(
            S.Ready,
            rx.vstack(
                rx.box(
                    rx.foreach(S.Lines, lambda line: rx.text(line, size="2", margin_bottom="4px")),
                    padding="8px 10px",
                    border_radius="8px",
                    background="rgba(255,255,255,0.05)",
                    width="100%",
                    custom_attrs={"data-ev-conclusion": "1"},
                ),
                rx.foreach(
                    S.Warnings,
                    lambda text: rx.callout(text, icon="info", color_scheme="amber", size="1", width="100%"),
                ),
                _note(
                    "Cara baca: hasil bersih sudah dipotong biaya. Arahkan kursor ke nama baris untuk arti "
                    "angkanya. Ini catatan masa lalu, bukan janji."
                ),
                _rows(S.Summary),
                spacing="2",
                width="100%",
                align="stretch",
            ),
            _note("Pilih sumber di kartu Sumber."),
        ),
    )


def _cost_card() -> rx.Component:
    def event(row) -> rx.Component:
        return rx.table.row(
            rx.table.cell(row["event"]),
            rx.table.cell(row["n"]),
            rx.table.cell(row["slip"]),
            rx.table.cell(row["delay"]),
        )

    return _card(
        "Biaya dan eksekusi",
        "receipt",
        rx.cond(
            S.Ready,
            rx.vstack(
                _note(
                    "Cara baca: biaya adalah bagian hasil yang hilang apa pun arah harganya. Bila biaya per nilai "
                    "transaksi di sini lebih besar daripada yang dipakai saat backtest, backtest itu terlalu manis."
                ),
                _rows(S.Costs),
                _section("Eksekusi"),
                _note(S.Execution_Note),
                _rows(S.Execution),
                rx.cond(
                    S.Execution_Rows.length() > 0,
                    rx.vstack(
                        _note(
                            "Per jenis order: selisih rata-rata terhadap acuan paper (bps, positif = lebih buruk) "
                            "dan jeda rata-rata (ms)."
                        ),
                        _table(["Jenis", "Terisi", "Selisih (bps)", "Jeda (ms)"], S.Execution_Rows, event, "-"),
                        spacing="2",
                        width="100%",
                    ),
                ),
                spacing="2",
                width="100%",
                align="stretch",
            ),
            _note("Belum ada yang ditampilkan."),
        ),
    )


# ---------------------------------------------------------------------- kartu 4 dan 5
def _curve_card() -> rx.Component:
    return _card(
        "Kurva hasil",
        "chart-line",
        _note(
            "Cara baca: garis atas = hasil bersih kumulatif (USDT), naik satu anak tangga tiap trade selesai. "
            "Bidang bawah = seberapa jauh hasil sedang turun dari puncak tertingginya."
        ),
        rx.cond(
            S.Has_Curve,
            _plot(S.Figure, "380px"),
            _note("Belum ada trade selesai untuk digambar."),
        ),
    )


def _break_card() -> rx.Component:
    def line(row) -> rx.Component:
        return rx.table.row(
            rx.table.cell(row["label"]),
            rx.table.cell(row["n"]),
            _shade(row["share"], row["share_alpha"]),
            _shade(row["win_rate"], row["win_alpha"]),
            rx.table.cell(row["net_pnl"]),
            rx.table.cell(row["mean_pnl"]),
            rx.table.cell(row["cost"]),
            rx.table.cell(row["mean_r"]),
        )

    def bucket(row) -> rx.Component:
        return rx.table.row(
            rx.table.cell(row["label"]),
            rx.table.cell(row["n"]),
            _shade(row["share"], row["share_alpha"]),
            rx.table.cell(row["net_pnl"]),
        )

    return _card(
        "Rincian",
        "table-2",
        rx.box(
            rx.segmented_control.root(
                *[rx.segmented_control.item(name, value=name) for name in BREAK_TABS],
                value=S.Break_Tab,
                on_change=S.set_break_tab,
                size="1",
            ),
            overflow_x="auto",
            width="100%",
        ),
        _note(S.Break_Guide),
        _note(
            rx.cond(
                S.Break_Tab == R_TAB,
                "Cara baca: tiap baris = satu rentang R. Porsi = bagian dari jumlah trade; makin pekat warnanya makin "
                "besar persennya (bukan tanda baik atau buruk). Hasil bersih dalam USDT.",
                "Cara baca: Porsi = bagian dari jumlah trade; Menang = porsi trade untung di baris itu. Makin pekat "
                "warnanya makin besar persennya (bukan tanda baik atau buruk). Hasil dan biaya dalam USDT. Baris "
                "dengan sedikit trade jangan dijadikan aturan.",
            )
        ),
        rx.cond(
            S.Break_Tab == R_TAB,
            _table(
                ["Rentang", "Trade", "Porsi", "Hasil bersih"],
                S.Break_Rows,
                bucket,
                "Sumber ini tidak mencatat risiko awal (stop), jadi R tidak bisa dihitung.",
            ),
            _table(
                ["Kelompok", "Trade", "Porsi", "Menang", "Hasil bersih", "Rata-rata", "Biaya", "Rata-rata R"],
                S.Break_Rows,
                line,
                "Belum ada trade pada pilihan ini.",
            ),
        ),
    )


# ---------------------------------------------------------------------- kartu 6
def _snap_input(label: str, name: str, value, width: str, placeholder: str = "") -> rx.Component:
    """Isian bebas; diperiksa saat tombol Tampilkan ditekan, dan yang salah ditolak dengan pesan."""
    return rx.vstack(
        rx.text(label, size="1", color_scheme="gray"),
        rx.input(
            value=value,
            placeholder=placeholder,
            aria_label=label,
            size="1",
            width=width,
            on_change=lambda v: S.set_snap_text(name, v),
        ),
        spacing="1",
        align="stretch",
        min_width="0",
    )


def _icon_button(icon: str, title: str, on_click) -> rx.Component:
    return rx.icon_button(
        rx.icon(icon, size=13), size="1", variant="soft", color_scheme="gray", title=title, on_click=on_click
    )


def _snap_controls() -> rx.Component:
    call = f"window.NumoraLive && window.NumoraLive.{{}}('{CHART_ID}'{{}})"
    return rx.flex(
        rx.vstack(
            rx.text("Trade", size="1", color_scheme="gray"),
            rx.flex(
                _icon_button("chevron-left", "Trade sebelumnya", S.snap_step(-1)),
                rx.input(
                    value=S.Snap_Text,
                    aria_label="Nomor trade",
                    size="1",
                    width="70px",
                    on_change=lambda v: S.set_snap_text("Snap_Text", v),
                ),
                rx.text("dari ", S.Snap_Total, size="1", color_scheme="gray", white_space="nowrap"),
                _icon_button("chevron-right", "Trade berikutnya", S.snap_step(1)),
                align="center",
                spacing="1",
            ),
            spacing="1",
            align="stretch",
        ),
        _snap_input("Timeframe (menit)", "Snap_TF", S.Snap_TF, "110px", "otomatis"),
        rx.button("Tampilkan", size="1", on_click=S.snap_go, title="Pakai nomor trade dan timeframe"),
        rx.button(
            "Otomatis",
            size="1",
            variant="soft",
            color_scheme="gray",
            on_click=S.snap_auto,
            title="Kembali ke timeframe otomatis (15 menit bila bisa disusun, selain itu timeframe sesi)",
        ),
        rx.flex(
            _icon_button("zoom-in", "Perbesar", rx.call_script(call.format("zoom", ", 0.7"))),
            _icon_button("zoom-out", "Perkecil", rx.call_script(call.format("zoom", ", 1.4"))),
            _icon_button("maximize-2", "Tampilkan semua candle", rx.call_script(call.format("fit", ""))),
            spacing="1",
        ),
        rx.flex(
            rx.switch(checked=S.Wheel, size="1", on_change=lambda v: S.set_wheel(v)),
            rx.text("Zoom roda mouse", size="1", color_scheme="gray"),
            align="center",
            spacing="2",
            title="Mati: roda mouse menggulir halaman. Nyala: roda mouse memperbesar dan memperkecil chart.",
        ),
        align="end",
        wrap="wrap",
        spacing="3",
        width="100%",
        id=f"{CHART_ID}-top",
    )


def _snap_chart() -> rx.Component:
    """Kotak chart lightweight. Baris ber-id `<chart>-legend` dst. diisi oleh pustaka chart."""

    def line(suffix: str) -> rx.Component:
        return rx.text(id=f"{CHART_ID}-{suffix}", size="1", color_scheme="gray", style=LEGEND_TEXT)

    return rx.box(
        rx.box(id=CHART_ID, width="100%", height="100%"),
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
        height=CHART_HEIGHT,
        background=CHART_BG,
        border=CHART_BORDER,
        border_radius="10px",
        overflow="hidden",
    )


def _snapshot() -> rx.Component:
    return rx.vstack(
        _note(SNAP_GUIDE),
        _snap_controls(),
        rx.cond(
            S.Snap_Error != "",
            rx.callout(S.Snap_Error, icon="triangle-alert", color_scheme="orange", size="1", width="100%"),
        ),
        rx.cond(
            S.Snap_Ready,
            rx.vstack(
                _snap_chart(),
                rx.box(
                    rx.foreach(S.Snap_Head, lambda row: _row(row["label"], row["value"])),
                    display="grid",
                    grid_template_columns=rx.breakpoints(initial="minmax(0, 1fr)", md="repeat(2, minmax(0, 1fr))"),
                    column_gap="24px",
                    row_gap="4px",
                    width="100%",
                ),
                rx.foreach(S.Snap_Notes, _note),
                spacing="2",
                width="100%",
            ),
        ),
        spacing="2",
        width="100%",
    )


def _trades_card() -> rx.Component:
    def line(row) -> rx.Component:
        return rx.table.row(
            rx.table.cell(row["no"]),
            rx.table.cell(row["symbol"]),
            rx.table.cell(row["entry_time"]),
            rx.table.cell(row["exit_time"]),
            rx.table.cell(row["side"]),
            rx.table.cell(row["qty"]),
            rx.table.cell(row["entry_price"]),
            rx.table.cell(row["exit_price"]),
            rx.table.cell(row["exit_reason"]),
            rx.table.cell(row["hold"]),
            rx.table.cell(row["costs"]),
            rx.table.cell(row["net_pnl"]),
            rx.table.cell(row["r_multiple"]),
            rx.table.cell(row["cumulative"]),
            on_click=S.snap_pick(row["no"]),
            cursor="pointer",
            background=rx.cond(row["no"] == S.Snap_Pick, PICKED, "transparent"),
            title="Klik untuk melihat snapshot trade ini",
        )

    headers = [
        "No",
        "Simbol",
        "Masuk (WITA)",
        "Keluar (WITA)",
        "Sisi",
        "Ukuran",
        "Harga masuk",
        "Harga keluar",
        "Alasan keluar",
        "Lama",
        "Biaya",
        "Hasil bersih",
        "R",
        "Kumulatif",
    ]
    return _card(
        "Snapshot dan daftar trade",
        "list",
        rx.cond(S.Trades.length() > 0, _snapshot()),
        _note(
            "Cara baca tabel: satu baris = satu trade dari masuk sampai keluar, terbaru di atas. Klik baris untuk "
            "melihat snapshot-nya di chart. Biaya, hasil bersih, dan kumulatif dalam USDT. Kumulatif = jumlah hasil "
            "bersih sampai trade itu. Akun asli: satu trade = posisi dari kosong sampai kosong lagi, harga = "
            "rata-rata tertimbang isiannya."
        ),
        rx.cond(S.Trades_Note != "", _note(S.Trades_Note)),
        _table(headers, S.Trades, line, "Belum ada trade selesai pada pilihan ini."),
    )


@rx.page(route="/terminal/evaluation", title="Numora | Trade Evaluation", on_load=Evaluation_State.on_load)
@terminal_template
def index() -> rx.Component:
    return rx.vstack(
        rx.callout(INTRO, icon="info", color_scheme="gray", size="1", width="100%"),
        rx.cond(
            S.Error != "",
            rx.callout(S.Error, icon="triangle-alert", color_scheme="orange", size="1", width="100%"),
        ),
        rx.box(
            _source_card(),
            _summary_card(),
            _cost_card(),
            display="grid",
            grid_template_columns=GRID_3,
            gap="12px",
            width="100%",
            align_items="start",
        ),
        rx.box(
            _curve_card(),
            _break_card(),
            display="grid",
            grid_template_columns=GRID_2,
            gap="12px",
            width="100%",
            align_items="start",
        ),
        _trades_card(),
        spacing="3",
        width="100%",
        align="stretch",
        padding="12px",
        custom_attrs={"data-ev-page": "1"},
    )
