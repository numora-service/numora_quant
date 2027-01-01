"""Halaman Backtesting & Optimization: isi, periksa, jalankan, baca hasil.

Tab Backtest menguji SATU susunan parameter. Tab Optimize menjalankan walk-forward: parameter dipilih di jendela
latih lalu dinilai di jendela uji sesudahnya. Dua tab memakai isian yang sama, jadi berpindah tab tidak menghapus
apa pun. Hitungan ada di `run_form` (memanggil `cli.main`); berkas ini hanya tata letak.

Paling banyak enam kartu: Pengujian, Setting, Jalankan, Hasil, Rincian, Riwayat.
"""

import reflex as rx

from numora_quant._components.template._state import terminal_template_state
from numora_quant._components.template.terminal_template import terminal_template
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import run_form as rf
from numora_quant._quant_core_visual._2_strategy._parts import _badge, _block, _card, _note, _row, _section, _table
from numora_quant._quant_core_visual._2_strategy.index import _plot, _share, _status, _verdict

from ._states import SETTING_TABS, WALK_TAB, Backtest_State

S = Backtest_State
GRID_3 = rx.breakpoints(initial="minmax(0, 1fr)", lg="repeat(3, minmax(0, 1fr))")
GRID_2 = rx.breakpoints(initial="minmax(0, 1fr)", lg="minmax(0, 1fr) minmax(0, 2fr)")

INTRO = {
    rf.MODE_BACKTEST: (
        "Backtest = menjalankan satu strategi dengan SATU susunan parameter pada candle tersimpan, lengkap dengan "
        "biaya, slippage, funding, dan aturan risiko, lalu menilainya dengan checklist. Kegunaan: memeriksa apakah "
        "sebuah ide menutup biayanya. Batasan: ini hasil pada data masa lalu, bukan janji; dan mengulang dengan "
        "parameter lain sampai bagus bukan bukti."
    ),
    rf.MODE_OPTIMIZE: (
        "Optimasi di sini = walk-forward. Tiap lipatan: semua kombinasi parameter dicoba di jendela LATIH, yang "
        "terbaik dipakai di jendela UJI sesudahnya yang belum pernah dilihat. Yang dinilai hanya hasil uji. "
        "Kegunaan: mencari parameter tanpa menipu diri sendiri. Batasan: grid yang besar tetap bisa kebetulan "
        "cocok; angka PBO melaporkan seberapa besar peluang itu."
    ),
}


# ---------------------------------------------------------------------- kotak isian
def _line(label: str, control: rx.Component, hint: str = "") -> rx.Component:
    return rx.flex(
        rx.text(label, size="1", color_scheme="gray", title=hint, style={"cursor": "help" if hint else "default"}),
        control,
        justify="between",
        align="center",
        spacing="3",
        width="100%",
    )


def _field(label: str, key: str, hint: str = "", width: str = "110px", placeholder: str = "") -> rx.Component:
    """Kotak angka/teks bebas. Nilai dikirim saat kursor keluar dari kotak, supaya mengetik tidak tersendat."""
    return _line(
        label,
        rx.input(
            default_value=S.Form[key],
            key="bt_" + key + "_" + S.Rev.to_string(),
            aria_label=label,
            placeholder=placeholder,
            size="1",
            width=width,
            on_blur=lambda v: S.set_field(key, v),
            custom_attrs={"data-bt-field": key},
        ),
        hint,
    )


def _date(label: str, key: str, hint: str = "") -> rx.Component:
    return _line(
        label,
        rx.input(
            value=S.Form[key],
            type="date",
            aria_label=label,
            size="1",
            width="150px",
            on_change=lambda v: S.set_field(key, v),
            custom_attrs={"data-bt-field": key},
        ),
        hint,
    )


def _choice(label: str, key: str, labels: dict[str, str], hint: str = "") -> rx.Component:
    return _line(
        label,
        rx.select.root(
            rx.select.trigger(aria_label=label),
            rx.select.content(*[rx.select.item(text, value=value) for value, text in labels.items()]),
            value=S.Form[key],
            size="1",
            on_change=lambda v: S.set_field(key, v),
        ),
        hint,
    )


def _flag(label: str, key: str, hint: str = "") -> rx.Component:
    return _line(
        label,
        rx.switch(
            checked=S.Form[key] == "1", size="1", aria_label=label, on_change=lambda v: S.set_flag(key, v)
        ),
        hint,
    )


# ---------------------------------------------------------------------- kartu 1: pengujian
def _what_card() -> rx.Component:
    return _card(
        "Pengujian",
        "flask-conical",
        _line(
            "Strategi",
            rx.select(
                S.Names,
                value=S.Form["strategy"],
                size="1",
                aria_label="Strategi",
                on_change=lambda v: S.set_strategy(v),
            ),
            "Strategi yang terdaftar di kode. Menambah strategi baru: lihat docs/STRATEGY_SCRIPTS.md.",
        ),
        _note(S.About["description"]),
        rx.cond(S.About["note"] != "", _note(S.About["note"])),
        _section("Data"),
        _field("Simbol", "symbol", "Simbol yang candle 1 menitnya sudah diunduh di tab Data."),
        _choice("Pasar", "market", {"futures": "Futures USD-M", "spot": "Spot"}),
        _field(
            "Timeframe (menit)",
            "tf",
            "Angka bebas: 15, 45, 60, 240. Candle dibentuk dari candle 1 menit tersimpan.",
            width="84px",
        ),
        _date("Tanggal awal (UTC)", "start"),
        _date("Tanggal akhir (UTC)", "end", "Hari ini ikut dihitung penuh."),
        _note(
            "Holdout " + S.Summary["holdout"] + " tidak bisa diuji dari halaman ini. Tanggal akhir paling jauh "
            + S.Summary["last_day"] + "."
        ),
        _section("Hipotesis (wajib, ditulis sebelum menguji)"),
        rx.text_area(
            default_value=S.Form["hypothesis"],
            key="bt_hypothesis_" + S.Rev.to_string(),
            placeholder="Apa yang diharapkan dan kapan disebut lulus. Mis. 'Breakout 60 menit menutup biaya; "
            "lulus bila checklist LAYAK'.",
            aria_label="Hipotesis",
            size="1",
            rows="3",
            width="100%",
            on_blur=lambda v: S.set_field("hypothesis", v),
            custom_attrs={"data-bt-field": "hypothesis"},
        ),
        _field(
            "Keluarga hipotesis",
            "family",
            "Pengujian dalam satu keluarga dikoreksi bersama. Kosong = nama strategi.",
            width="170px",
            placeholder="kosong = nama strategi",
        ),
    )


# ---------------------------------------------------------------------- kartu 2: setting
def _param_line(row, mode: str) -> rx.Component:
    cells = [
        rx.table.cell(rx.text(row["name"], size="1", weight="medium", title=row["hint"])),
        rx.table.cell(row["default"]),
        rx.table.cell(
            rx.input(
                default_value=row["value"],
                key="bt_p_" + row["name"] + "_" + S.Rev.to_string(),
                placeholder=row["default"],
                aria_label="Nilai " + row["name"],
                size="1",
                width="84px",
                on_blur=lambda v: S.set_param(row["name"], v),
                custom_attrs={"data-bt-param": row["name"]},
            )
        ),
    ]
    if mode == rf.MODE_OPTIMIZE:
        cells.append(
            rx.table.cell(
                rx.input(
                    default_value=row["grid"],
                    key="bt_g_" + row["name"] + "_" + S.Rev.to_string(),
                    placeholder="mis. 20,55",
                    aria_label="Nilai yang dicoba " + row["name"],
                    size="1",
                    width="120px",
                    on_blur=lambda v: S.set_grid(row["name"], v),
                    custom_attrs={"data-bt-grid": row["name"]},
                )
            )
        )
    return rx.table.row(*cells)


def _params_tab(mode: str) -> rx.Component:
    headers = ["Parameter", "Bawaan", "Nilai"]
    guide = "Kosong = pakai bawaan strategi. Arahkan kursor ke nama parameter untuk melihat jenis nilainya."
    if mode == rf.MODE_OPTIMIZE:
        headers.append("Nilai yang dicoba")
        guide = (
            "Kolom 'Nilai yang dicoba': beberapa nilai dipisah koma, mis. 20,55. Parameter yang diisi di kolom itu "
            "ikut dicari; yang kosong memakai kolom Nilai (atau bawaan). Jumlah kombinasi = hasil kali banyaknya "
            "nilai tiap parameter."
        )
    return rx.vstack(
        _note(guide),
        _table(headers, S.Params, lambda row: _param_line(row, mode), "Strategi ini tidak punya parameter."),
        spacing="2",
        width="100%",
        align="stretch",
    )


def _costs_tab() -> rx.Component:
    return rx.vstack(
        _note("Isian awal = bawaan aturan risiko proyek. Semua angka dalam persen kecuali leverage."),
        _field("Ekuitas awal (USDT)", "equity"),
        _field("Biaya per sisi (%)", "fee_pct", "Fee bursa sekali masuk atau sekali keluar."),
        _field("Slippage per sisi (%)", "slippage_pct", "Selisih harga isi dari harga yang diharapkan."),
        _section("Aturan risiko"),
        _field("Risiko per trade (%)", "risk_pct", "Bagian ekuitas yang hilang bila stop kena."),
        _field("Batas rugi harian (%)", "daily_loss_pct", "Sesudah tercapai, order baru ditolak sampai besok."),
        _field("Batas drawdown (%)", "max_dd_pct", "Sesudah tercapai, kill switch aktif: tidak ada posisi baru."),
        _field("Leverage paling tinggi", "max_leverage"),
        _field(
            "Batas lama posisi (candle)",
            "max_hold_bars",
            "Posisi ditutup sesudah sekian candle. Kosong = tidak dibatasi.",
            placeholder="kosong = tanpa batas",
        ),
        spacing="2",
        width="100%",
        align="stretch",
    )


def _funding_tab() -> rx.Component:
    return rx.vstack(
        _note(
            "Funding = biaya (atau penerimaan) menahan posisi futures, dibayar tiap 8 jam. Riwayat Binance memakai "
            "tarif yang sebenarnya terjadi; unduh dulu dengan `python scripts/sync_funding.py`."
        ),
        _choice("Funding", "funding", rf.FUNDING_LABEL),
        rx.cond(
            S.Form["funding"] == "fixed",
            _field("Tarif tetap per 8 jam (%)", "funding_pct", "Mis. 0.01. Dikenakan sama rata sepanjang rentang."),
        ),
        rx.cond(
            S.Form["market"] == "spot",
            _note("Spot tidak punya funding; pilihan riwayat tidak berlaku."),
        ),
        spacing="2",
        width="100%",
        align="stretch",
    )


def _rules_tab() -> rx.Component:
    return rx.vstack(
        _note(
            "Aturan ukuran order bursa menentukan pembulatan jumlah dan order terkecil. Angkanya tidak ditulis tetap "
            "di kode karena bisa berubah; ambil yang terbaru dengan `python scripts/risk_check.py`."
        ),
        rx.cond(S.Form["filters_source"] != "", _note("Sumber angka di bawah: " + S.Form["filters_source"] + ".")),
        _field("Kelipatan harga (tick)", "tick"),
        _field("Kelipatan jumlah (step)", "step"),
        _field("Jumlah paling kecil", "min_qty"),
        _field("Nilai order paling kecil (USDT)", "min_notional"),
        spacing="2",
        width="100%",
        align="stretch",
    )


def _walk_tab() -> rx.Component:
    return rx.vstack(
        _note(
            "Satu lipatan = jendela latih lalu jendela uji tepat sesudahnya. Lipatan berikutnya digeser sejauh "
            "jendela uji, jadi jendela uji tidak tumpang tindih."
        ),
        _field("Jendela latih (hari)", "train_days", width="84px"),
        _field("Jendela uji (hari)", "test_days", width="84px"),
        _field(
            "Geser antar lipatan (hari)",
            "step_days",
            "Kosong = sama dengan jendela uji. Tidak boleh lebih pendek dari jendela uji.",
            width="84px",
            placeholder="= uji",
        ),
        _flag(
            "Latih selalu dari awal data",
            "anchored",
            "Nyala: jendela latih terus memanjang. Mati: jendela latih bergeser dengan panjang tetap.",
        ),
        _choice(
            "Pilih parameter menurut",
            "objective",
            rf.OBJECTIVE_LABEL,
            "Ukuran di jendela latih yang dipakai memilih kombinasi terbaik.",
        ),
        _field(
            "Trade latih paling sedikit",
            "min_train_trades",
            "Kombinasi dengan trade latih lebih sedikit dari ini tidak dipilih.",
            width="84px",
        ),
        _flag(
            "Hitung PBO",
            "grid_returns",
            "PBO = peluang parameter yang menang di data latih ternyata di bawah median di data uji. "
            "Menjalankan semua kombinasi di jendela uji, jadi kira-kira dua kali lebih lama.",
        ),
        spacing="2",
        width="100%",
        align="stretch",
    )


def _settings_card(mode: str) -> rx.Component:
    tabs = [*SETTING_TABS, WALK_TAB] if mode == rf.MODE_OPTIMIZE else SETTING_TABS
    cases = [
        ("Risiko", _costs_tab()),
        ("Funding", _funding_tab()),
        ("Bursa", _rules_tab()),
    ]
    if mode == rf.MODE_OPTIMIZE:
        cases.append((WALK_TAB, _walk_tab()))
    return _card(
        "Setting",
        "sliders-horizontal",
        rx.box(
            rx.segmented_control.root(
                *[rx.segmented_control.item(name, value=name) for name in tabs],
                value=S.Setting_Tab,
                on_change=S.set_setting_tab,
                size="1",
            ),
            overflow_x="auto",
            width="100%",
        ),
        rx.match(S.Setting_Tab, *cases, _params_tab(mode)),
    )


# ---------------------------------------------------------------------- kartu 3: jalankan
def _run_card(mode: str) -> rx.Component:
    label = "Jalankan optimasi" if mode == rf.MODE_OPTIMIZE else "Jalankan backtest"
    ready = S.Check_Ok & (S.Check_Mode == mode)
    return _card(
        "Jalankan",
        "play",
        _note(
            "Urutannya: 1) Periksa isian (tidak membaca candle, tidak mencatat apa pun). 2) Centang tanda paham. "
            "3) Jalankan. Mengubah isian membatalkan pemeriksaan."
        ),
        _row("Catatan di tracker", S.Summary["records"], "Semua catatan, termasuk yang bukan backtest."),
        _row(
            "Hitungan pengujian sekarang",
            S.Summary["tests"],
            "Dipakai mengoreksi nilai p. Makin banyak pengujian, makin berat syarat lulus.",
        ),
        rx.flex(
            rx.button(
                rx.icon("list-checks", size=13),
                "Periksa isian",
                size="1",
                variant="soft",
                disabled=S.Busy,
                on_click=S.check(mode),
                custom_attrs={"data-bt-check": mode},
            ),
            rx.button(
                rx.icon("rotate-ccw", size=13),
                "Isian awal",
                size="1",
                variant="ghost",
                color_scheme="gray",
                disabled=S.Busy,
                on_click=S.reset_form,
            ),
            spacing="3",
            align="center",
        ),
        rx.cond(
            S.Check_Error != "",
            rx.callout(S.Check_Error, icon="triangle-alert", color_scheme="orange", size="1", width="100%"),
        ),
        rx.cond(
            ready,
            rx.vstack(
                _section("Yang akan dijalankan"),
                rx.foreach(S.Check_Rows, lambda row: _row(row["label"], row["value"])),
                rx.foreach(
                    S.Check_Warnings,
                    lambda text: rx.callout(text, icon="info", color_scheme="amber", size="1", width="100%"),
                ),
                _block("Perintah yang sama di terminal", S.Command),
                rx.flex(
                    rx.checkbox(
                        checked=S.Agree,
                        size="1",
                        on_change=S.set_agree,
                        aria_label="Saya paham pengujian ini dicatat",
                        custom_attrs={"data-bt-agree": mode},
                    ),
                    rx.text(
                        "Saya paham: pengujian ini dicatat ke tracker, menambah hitungan pengujian, dan tidak bisa "
                        "dihapus. Catatannya ikut berubah di berkas research/ yang dilacak git.",
                        size="1",
                    ),
                    spacing="2",
                    align="start",
                ),
                rx.button(
                    rx.icon("play", size=13),
                    label,
                    size="2",
                    disabled=~S.Agree | S.Busy,
                    loading=S.Busy,
                    on_click=S.run(mode),
                    width="100%",
                    custom_attrs={"data-bt-run": mode},
                ),
                spacing="2",
                width="100%",
                align="stretch",
            ),
        ),
        rx.cond(
            S.Busy,
            rx.callout(
                S.Busy_Text + " Halaman boleh ditinggal; hasilnya muncul di kartu Hasil dan Riwayat.",
                icon="loader",
                color_scheme="blue",
                size="1",
                width="100%",
            ),
        ),
        rx.cond(
            S.Run_Error != "",
            rx.callout(S.Run_Error, icon="triangle-alert", color_scheme="orange", size="1", width="100%"),
        ),
        rx.cond(
            S.Run_Note != "",
            rx.callout(S.Run_Note, icon="check", color_scheme="gray", size="1", width="100%"),
        ),
    )


# ---------------------------------------------------------------------- kartu 4: hasil
def _result_card() -> rx.Component:
    R = S.Result

    def check(row) -> rx.Component:
        return rx.table.row(
            rx.table.cell(row["name"]),
            rx.table.cell(_status(row["status"])),
            rx.table.cell(row["detail"]),
        )

    return _card(
        "Hasil",
        "clipboard-check",
        rx.cond(
            S.Shown_Id == "",
            _note("Belum ada hasil yang dipilih. Jalankan pengujian, atau tekan Lihat pada baris Riwayat."),
            rx.vstack(
                rx.flex(
                    rx.text("Catatan " + S.Shown_Id, size="2", weight="bold"),
                    _verdict(R["verdict"]),
                    rx.spacer(),
                    rx.button(
                        rx.icon("copy", size=13),
                        "Pakai isian ini",
                        size="1",
                        variant="ghost",
                        title="Salin strategi, rentang, biaya, dan parameter catatan ini ke isian. Hipotesis "
                        "dikosongkan; tidak ada yang dijalankan.",
                        on_click=S.use_record(S.Shown_Id),
                    ),
                    align="center",
                    spacing="2",
                    width="100%",
                ),
                rx.cond(
                    ~S.Has_Result,
                    _note("Catatan ini menyentuh holdout atau tidak punya tanda holdout; hasilnya tidak ditampilkan."),
                ),
                _note(
                    "Cara baca: putusan LAYAK hanya bila semua butir checklist lulus. Hasil bersih sudah dipotong "
                    "biaya. p terkoreksi = nilai p dikali jumlah pengujian; di bawah 0,05 baru sulit dijelaskan "
                    "kebetulan. Ini hasil pada data masa lalu, bukan janji."
                ),
                rx.cond(R["warning"] != "", rx.callout(R["warning"], icon="info", color_scheme="amber", size="1")),
                _row("Jenis", R["kind"]),
                _row("Strategi dan data", R["symbol"] + ", " + R["timeframe"]),
                _row("Rentang", R["period"]),
                _row("Jumlah trade", R["trades"]),
                _row("Hasil bersih", R["net"] + " (" + R["net_pnl"] + " USDT)"),
                _row("Sebelum biaya", R["gross_pnl"] + " USDT"),
                _row("Biaya total", R["total_cost"] + " USDT", "Fee, slippage, dan funding."),
                _row("Drawdown terdalam", R["drawdown"]),
                _row("Trade menang", R["win_rate"]),
                _row("Profit factor", R["profit_factor"], "Untung kotor dibagi rugi kotor. Di bawah 1 = rugi."),
                _row("Sharpe tahunan", R["sharpe"]),
                _row("Kill switch", R["kill_switch"]),
                _row("Nilai p", R["p_value"]),
                _row(
                    "p terkoreksi",
                    R["p_adjusted"] + " (keluarga, " + R["family_tests"] + " uji); " + R["p_adjusted_all"]
                    + " (semua, " + R["all_tests"] + " uji)",
                ),
                _row("Stabil lintas periode", R["stability"]),
                rx.cond(R["walk"] != "-", _block("Walk-forward", R["walk"])),
                rx.cond(R["pbo"] != "-", _block("PBO (peluang overfit)", R["pbo"])),
                _block(R["params_label"], R["params"]),
                _block("Biaya dan funding", R["costs"]),
                _block("Hipotesis", R["hypothesis"]),
                _section("Checklist"),
                _table(["Butir", "Status", "Keterangan"], S.Checklist, check, "Catatan ini tidak memuat checklist."),
                spacing="2",
                width="100%",
                align="stretch",
            ),
        ),
    )


# ---------------------------------------------------------------------- kartu 5: rincian
def _detail_card() -> rx.Component:
    def fold(row) -> rx.Component:
        return rx.table.row(
            rx.table.cell(row["fold"]),
            rx.table.cell(row["test"]),
            rx.table.cell(row["params"]),
            rx.table.cell(row["train_score"]),
            rx.table.cell(row["trades"]),
            rx.table.cell(_share(row["net"], row["net_opacity"])),
            rx.table.cell(row["drawdown"]),
            rx.table.cell(row["kill_switch"]),
        )

    return _card(
        "Rincian",
        "chart-line",
        rx.cond(
            S.Shown_Id == "",
            _note("Kurva modal dan lipatan muncul di sini sesudah ada hasil yang dipilih."),
            rx.vstack(
                _section("Kurva modal"),
                _note(
                    "Atas: nilai akun setelah biaya. Bawah: makin dalam garis, makin jauh modal dari puncaknya saat "
                    "itu. Titik harian bisa melewatkan penurunan di tengah hari."
                ),
                _note(S.Equity_Note),
                rx.cond(S.Has_Equity, _plot(S.Equity_Figure)),
                rx.cond(
                    S.Folds.length() > 0,
                    rx.vstack(
                        _section("Lipatan walk-forward"),
                        _note(
                            "Cara baca: satu baris = satu lipatan. Parameter dipilih di data latih (Skor latih = "
                            "nilai sasaran di data latih), lalu dipakai di rentang uji yang belum pernah dilihat. "
                            "Yang dinilai adalah kolom uji. Makin terang angka hasil uji, makin tinggi nilainya."
                        ),
                        _table(
                            ["Lipatan", "Rentang uji (WITA)", "Parameter terpilih", "Skor latih", "Trade uji",
                             "Hasil uji", "Drawdown uji", "Kill switch"],
                            S.Folds,
                            fold,
                            "Catatan ini tidak memuat lipatan.",
                            max_height="360px",
                        ),
                        spacing="2",
                        width="100%",
                        align="stretch",
                    ),
                ),
                rx.cond(
                    (S.Run_Text != "") & (S.Run_Id == S.Shown_Id),
                    rx.vstack(
                        rx.flex(
                            rx.button(
                                rx.cond(
                                    S.Show_Report, rx.icon("chevron-down", size=13), rx.icon("chevron-right", size=13)
                                ),
                                "Laporan teks lengkap",
                                size="1",
                                variant="ghost",
                                on_click=S.toggle_report,
                                custom_attrs={"data-bt-report": "1"},
                            ),
                            _note("Sama dengan yang dicetak terminal: per tahun, penolakan risk engine, lubang data."),
                            align="center",
                            spacing="3",
                            wrap="wrap",
                        ),
                        rx.cond(
                            S.Show_Report,
                            rx.el.pre(
                                S.Run_Text,
                                style={
                                    "font_size": "11px",
                                    "line_height": "1.45",
                                    "overflow": "auto",
                                    "max_height": "420px",
                                    "padding": "8px",
                                    "background": "rgba(0,0,0,0.25)",
                                    "border_radius": "6px",
                                    "margin": "0",
                                },
                            ),
                        ),
                        spacing="2",
                        width="100%",
                        align="stretch",
                    ),
                ),
                spacing="2",
                width="100%",
                align="stretch",
            ),
        ),
    )


# ---------------------------------------------------------------------- kartu 6: riwayat
def _history_card() -> rx.Component:
    def line(row) -> rx.Component:
        return rx.table.row(
            rx.table.cell(row["id"]),
            rx.table.cell(row["recorded"]),
            rx.table.cell(row["kind"]),
            rx.table.cell(row["strategy"]),
            rx.table.cell(row["timeframe"]),
            rx.table.cell(row["trades"]),
            rx.table.cell(row["total_cost"]),
            rx.table.cell(row["net"]),
            rx.table.cell(_verdict(row["verdict"])),
            rx.table.cell(
                rx.button(
                    "Lihat",
                    size="1",
                    variant=rx.cond(row["id"] == S.Shown_Id, "solid", "soft"),
                    on_click=S.show_record(row["id"]),
                    custom_attrs={"data-bt-show": row["id"]},
                )
            ),
            background=rx.cond(row["id"] == S.Shown_Id, "rgba(255,255,255,0.05)", "transparent"),
        )

    return _card(
        "Riwayat pengujian",
        "history",
        _note(
            "Cara baca: backtest dan walk-forward yang pernah dijalankan (dari halaman ini maupun terminal), terbaru "
            "di atas. Waktu dalam WITA. Biaya dalam USDT. Tekan Lihat untuk membuka hasilnya di kartu Hasil; itu "
            "hanya membaca catatan, tidak menjalankan apa pun."
        ),
        rx.flex(
            _badge(S.Summary["runs"] + " backtest dan walk-forward", "gray"),
            rx.link(
                "Peringkat dan perbandingan: Strategy", href="/terminal/strategy_n_risk?tab=strategy", size="1"
            ),
            spacing="3",
            align="center",
            wrap="wrap",
        ),
        _table(
            ["Catatan", "Dicatat", "Jenis", "Strategi", "Timeframe", "Trade", "Biaya", "Hasil bersih", "Putusan", ""],
            S.History,
            line,
            "Belum ada backtest atau walk-forward yang tercatat.",
            max_height="360px",
        ),
    )


# ---------------------------------------------------------------------- halaman
def _panel(mode: str) -> rx.Component:
    return rx.vstack(
        rx.callout(INTRO[mode], icon="info", color_scheme="gray", size="1", width="100%"),
        rx.cond(
            S.Error != "",
            rx.callout(S.Error, icon="triangle-alert", color_scheme="orange", size="1", width="100%"),
        ),
        rx.box(
            _what_card(),
            _settings_card(mode),
            _run_card(mode),
            display="grid",
            grid_template_columns=GRID_3,
            gap="12px",
            width="100%",
            align_items="start",
        ),
        rx.box(
            _result_card(),
            _detail_card(),
            display="grid",
            grid_template_columns=GRID_2,
            gap="12px",
            width="100%",
            align_items="start",
        ),
        _history_card(),
        spacing="3",
        width="100%",
        align="stretch",
        padding="12px",
        custom_attrs={"data-bt-panel": mode},
    )


@rx.page(
    route="/terminal/backtest_n_optimize", title="Numora | Backtesting & Optimization", on_load=Backtest_State.on_load
)
@terminal_template
def index() -> rx.Component:
    return rx.cond(
        terminal_template_state.tab_params == "optimize",
        _panel(rf.MODE_OPTIMIZE),
        _panel(rf.MODE_BACKTEST),
    )
