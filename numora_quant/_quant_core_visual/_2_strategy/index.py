"""Halaman Strategy & Risk: daftar, detail, perbandingan strategi (M8), dan Method Library (M9).

Halaman ini penampil. Pengujian dijalankan `scripts/run_backtest.py` dan `scripts/run_live.py` di terminal dan
dicatat di `research/test_tracker.jsonl`. Tab Risk mengacak ulang trade arsip tanpa menjalankan pengujian baru.
"""

from typing import Any

import reflex as rx

from numora_quant._components.template._state import terminal_template_state
from numora_quant._components.template.terminal_template import terminal_template
from numora_quant._quant_core_calculation._2_strategy.methods import catalog as mcat
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import strategy_view as stv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.checklist import FAIL, PASS, VERDICT_OK, WARN
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.portfolio import METHODS

from ._risk_charts import PLOT_CONFIG
from ._states import SUB_TABS, Strategy_State

S = Strategy_State
BORDER = "1px solid rgba(255,255,255,0.12)"
PANEL = "rgba(19, 23, 34, 0.82)"
BACKTEST_COMMAND = (
    "python scripts/run_backtest.py --strategy donchian_breakout --tf 60 --start 2024-01-01 --end 2026-04-30 "
    '--family "setup 1 jam" --hypothesis "..."'
)


# ---------------------------------------------------------------------- potongan kecil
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


def _verdict(text) -> rx.Component:
    """Putusan checklist yang tersimpan. Bukan rekomendasi."""
    return rx.match(
        text,
        (VERDICT_OK, _badge(text, "green")),
        (stv.NO_RESULT, _badge(text, "gray")),
        _badge(text, "orange"),
    )


def _status(text) -> rx.Component:
    return rx.match(
        text,
        (PASS, _badge(text, "green")),
        (WARN, _badge(text, "amber")),
        (FAIL, _badge(text, "orange")),
        _badge(text, "gray"),
    )


def _share(text, opacity, wrap: bool = False) -> rx.Component:
    """Teks persentase: satu warna, kecerahan mengikuti besar angka (tertinggi paling terang)."""
    return rx.el.span(text, style={"opacity": opacity, "white_space": "normal" if wrap else "nowrap"})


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


def _picker(label: str, value, on_change) -> rx.Component:
    return rx.flex(
        rx.text(label, size="2", color_scheme="gray"),
        rx.select(S.Names, value=value, placeholder="Belum ada strategi", size="1", on_change=on_change),
        align="center",
        spacing="2",
    )


# ---------------------------------------------------------------------- daftar
def _list_tab() -> rx.Component:
    def line(row) -> rx.Component:
        return rx.table.row(
            rx.table.cell(row["rank"]),
            rx.table.cell(
                rx.link(
                    row["name"],
                    size="1",
                    weight="medium",
                    underline="hover",
                    cursor="pointer",
                    title="Buka detail strategi ini",
                    on_click=Strategy_State.open_detail(row["name"]),
                )
            ),
            rx.table.cell(row["score"]),
            rx.table.cell(_verdict(row["verdict"])),
            rx.table.cell(row["n_tests"]),
            rx.table.cell(row["evidence"]),
            rx.table.cell(row["period"]),
            rx.table.cell(
                rx.flex(
                    row["trades"],
                    rx.cond(row["warning"] != "", rx.badge(row["warning"], color_scheme="amber", size="1")),
                    spacing="2",
                    align="center",
                    wrap="wrap",
                )
            ),
            rx.table.cell(row["cost"]),
            rx.table.cell(_share(row["net"], row["net_opacity"])),
            rx.table.cell(row["drawdown"]),
        )

    m = S.Summary
    return rx.vstack(
        rx.flex(
            _badge(rx.text("Strategi terdaftar: ", m["strategies"], as_="span"), "gray"),
            _badge(rx.text("Punya hasil historis: ", m["with_result"], as_="span"), "gray"),
            _badge(rx.text("Pengujian tercatat (semua): ", m["total_tests"], as_="span"), "gray"),
            _badge(rx.text("Catatan: ", m["n_records"], as_="span"), "gray"),
            spacing="2",
            wrap="wrap",
        ),
        _note(
            "Cara baca: satu baris = satu strategi terdaftar, urut peringkat. Peringkat mengurutkan menurut Skor, "
            "tidak menyatakan layak: peringkat 1 pun bisa BELUM LAYAK. Skor (0 sampai 100) menggabungkan angka "
            "yang sudah tersimpan: Sharpe tahunan (30), hasil tahunan dibanding drawdown terdalam (25), bagian "
            "periode yang positif (20), profit factor (15), dan signifikansi setelah koreksi (10). Strategi yang "
            "hasil bersihnya tidak positif setelah biaya mendapat skor 0; skor sama diurutkan menurut nama. "
            "Untuk walk-forward, skor dikali bagian jendela uji yang berdagang: berdagang di 4 dari 21 jendela "
            "berarti skornya tinggal 4/21, karena angkanya hanya mewakili sebagian kecil rentang. "
            "Strategi dengan kurang dari 30 trade tetap diberi nomor peringkat tetapi "
            "ditandai peringatan, karena urutannya lebih banyak ditentukan kebetulan. Putusan = hasil "
            "checklist yang tersimpan saat pengujian dijalankan; BELUM LAYAK berarti ada syarat yang gagal atau "
            "belum diperiksa. Pengujian = berapa kali strategi ini diuji (termasuk sesi paper). Bukti = nomor dan "
            "jenis catatan hasil historis terakhir. Rentang data dalam WITA, ujung kanan tidak ikut. Biaya = fee + "
            "slippage (dan funding bila dihitung) dalam USDT. Hasil bersih = perubahan modal setelah biaya. "
            "Drawdown = penurunan terdalam dari puncak modal. Teks hasil bersih yang lebih terang = angkanya "
            'lebih tinggi. "-" = tidak tercatat.'
        ),
        _table(
            [
                "Peringkat",
                "Strategi",
                "Skor",
                "Putusan",
                "Pengujian",
                "Bukti",
                "Rentang data",
                "Trade",
                "Biaya",
                "Hasil bersih",
                "Drawdown",
            ],
            S.Rows,
            line,
            "Belum ada strategi terdaftar.",
        ),
        _note(
            rx.text(
                "Pengujian tercatat per keluarga hipotesis (dipakai untuk koreksi pengujian berganda): ",
                m["families"],
                as_="span",
            )
        ),
        spacing="3",
        width="100%",
        align="stretch",
    )


# ---------------------------------------------------------------------- detail
def _about_card() -> rx.Component:
    a = S.About
    return _card(
        "Strategi",
        "shield-check",
        _row("Nama", a["name"]),
        _block("Ide", a["description"]),
        _block("Batasan", a["note"]),
        _block("Parameter bawaan sekarang", a["defaults"]),
        _section("Catatan pengujian"),
        _note(a["counts"]),
        _note(
            "Parameter bawaan adalah isi kode sekarang. Parameter saat diuji ada di kartu Kondisi uji dan bisa berbeda."
        ),
    )


def _conditions_card() -> rx.Component:
    r = S.Result
    return _card(
        "Kondisi uji",
        "flask-conical",
        _row("Catatan", r["id"], "Nomor catatan di research/test_tracker.jsonl."),
        _row("Metode", r["kind"], "Backtest = satu kali jalan. Walk-forward = parameter dipilih di data latih."),
        _row("Dicatat (WITA)", r["recorded"]),
        _row("Keluarga hipotesis", r["family"], "Pengujian dalam satu keluarga dikoreksi bersama."),
        _block("Hipotesis (ditulis sebelum diuji)", r["hypothesis"]),
        _block(r["params_label"], r["params"]),
        rx.cond(r["walk"] != stv.EMPTY, _block("Walk-forward", r["walk"])),
        _section("Data dan biaya"),
        _row("Simbol", r["symbol"]),
        _row("Timeframe", r["timeframe"]),
        _block("Rentang data", r["period"]),
        _row("Modal awal (USDT)", r["equity"]),
        _block("Asumsi biaya", r["costs"]),
        _block("Aturan risiko", r["risk"]),
    )


def _result_card() -> rx.Component:
    r = S.Result
    return _card(
        "Hasil tersimpan",
        "clipboard-list",
        rx.flex(rx.text("Putusan checklist", size="1", color_scheme="gray"), _verdict(r["verdict"]), justify="between"),
        _section("Trade dan biaya"),
        _row("Jumlah trade", r["trades"]),
        _row("Total biaya (USDT)", r["total_cost"], "Fee + slippage semua trade, ditambah funding bila dihitung."),
        _row("Untung rugi sebelum biaya (USDT)", r["gross_pnl"]),
        _row("Untung rugi bersih (USDT)", r["net_pnl"]),
        _row("Hasil bersih", r["net"], "Perubahan modal setelah biaya."),
        _row("Drawdown terdalam", r["drawdown"], "Penurunan terdalam dari puncak modal."),
        _row("Trade untung", r["win_rate"]),
        _row("Profit factor", r["profit_factor"], "Total untung dibagi total rugi. Di bawah 1 = rugi."),
        _row("Rata-rata R per trade", r["mean_r"], "Hasil bersih dibagi risiko yang dipasang."),
        _row("Sharpe tahunan", r["sharpe"]),
        _row("Kill switch terpicu", r["kill_switch"], "Batas drawdown risk engine tercapai selama pengujian."),
        _row("Periode positif", r["stability"]),
        rx.cond(r["warning"] != "", rx.callout(r["warning"], icon="triangle_alert", color_scheme="amber", size="1")),
        _section("Skor komposit"),
        _row("Skor (0 sampai 100)", r["score"], "Dipakai untuk mengurutkan Daftar. Bukan penentu layak."),
        _block("Rincian skor", r["score_parts"]),
        _section("Signifikansi"),
        _row("p sebelum koreksi", r["p_value"], "Peluang hasil sebagus ini muncul bila strategi tidak punya edge."),
        _row("Pengujian sekeluarga saat diuji", r["family_tests"]),
        _row("p terkoreksi (keluarga)", r["p_adjusted"], "p dikali jumlah pengujian sekeluarga. Batas 0,05."),
        _row("Semua pengujian saat diuji", r["all_tests"]),
        _row("p terkoreksi (semua)", r["p_adjusted_all"]),
        _block(
            "PBO (peluang parameter terpilih hanya kebetulan)",
            r["pbo"],
        ),
        _note(
            "PBO membagi rentang uji menjadi 8 blok waktu, lalu bertanya: bila kombinasi parameter terbaik dipilih "
            "di separuh blok, seberapa sering ia jatuh ke separuh bawah di separuh lainnya. Dekat 0 = pilihan "
            "bertahan; 0,5 ke atas = memilih parameter tidak lebih baik dari menebak. Batasan: grid kecil membuat "
            "angkanya kasar, dan PBO rendah tidak berarti strategi untung. Kosong untuk catatan yang tidak "
            "menyimpan return semua kombinasi."
        ),
        _note(
            "p terkoreksi memakai jumlah pengujian SAAT catatan dibuat dan tidak dihitung ulang di sini. Makin "
            "banyak yang dicoba, makin mudah satu hasil tampak bagus karena kebetulan."
        ),
    )


def _detail_tab() -> rx.Component:
    def check(row) -> rx.Component:
        return rx.table.row(
            rx.table.cell(row["name"]), rx.table.cell(_status(row["status"])), rx.table.cell(row["detail"])
        )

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

    def past(row) -> rx.Component:
        return rx.table.row(
            rx.table.cell(row["id"]),
            rx.table.cell(row["recorded"]),
            rx.table.cell(row["kind"]),
            rx.table.cell(row["family"]),
            rx.table.cell(row["n_tests"]),
            rx.table.cell(row["use"]),
        )

    return rx.vstack(
        _picker("Strategi", S.Selected, lambda v: Strategy_State.select(v)),
        rx.cond(
            (S.Selected != "") & ~S.Has_Result,
            rx.callout(
                "Belum ada hasil historis untuk strategi ini. Angka di bawah kosong, bukan nol.",
                icon="info",
                color_scheme="gray",
                size="1",
                width="100%",
            ),
        ),
        rx.box(
            _about_card(),
            _conditions_card(),
            _result_card(),
            display="grid",
            grid_template_columns=rx.breakpoints(initial="minmax(0, 1fr)", lg="repeat(3, minmax(0, 1fr))"),
            gap="12px",
            width="100%",
            align_items="start",
        ),
        rx.cond(
            S.Has_Result,
            _card(
                "Kurva modal",
                "chart-line",
                _note(
                    "Atas: nilai akun setelah biaya. Bawah: makin dalam garis, makin jauh modal dari puncaknya "
                    "saat itu. Titik harian bisa melewatkan penurunan di tengah hari."
                ),
                _note(S.Equity_Note),
                rx.cond(
                    ~S.Has_Equity,
                    _note(
                        "Untuk catatan lama, sertakan aturan bursa saat pengujian. Lihat bagian arsip di "
                        "docs/BACKTEST.md."
                    ),
                ),
                rx.cond(S.Has_Equity, _plot(S.Equity_Figure)),
            ),
        ),
        _section("Checklist metode"),
        _note(
            "Cara baca: tujuh butir yang wajib lolos sebelum strategi boleh disebut layak. Status diambil dari "
            "catatan pengujian, tidak ditentukan halaman ini. LULUS = syarat terpenuhi. PERINGATAN = terpenuhi "
            "tetapi tipis. GAGAL = tidak terpenuhi. PERIKSA MANUAL = belum dikonfirmasi manusia. Putusan LAYAK "
            "hanya bila tidak ada GAGAL dan tidak ada PERIKSA MANUAL."
        ),
        _table(["Butir", "Status", "Keterangan"], S.Checklist, check, "Catatan ini tidak memuat checklist."),
        rx.cond(
            S.Folds.length() > 0,
            rx.vstack(
                _section("Lipatan walk-forward"),
                _note(
                    "Cara baca: satu baris = satu lipatan. Parameter dipilih di data latih (kolom Skor latih = "
                    "nilai sasaran di data latih; sasarannya tertulis di kartu Kondisi uji), lalu dipakai di "
                    "rentang uji yang belum pernah dilihat. Yang dinilai adalah kolom uji. Rentang uji dalam WITA, "
                    "ujung kanan tidak ikut. Teks hasil bersih yang lebih terang = angkanya lebih tinggi. Kill "
                    "switch = batas drawdown risk engine tercapai di lipatan itu."
                ),
                _table(
                    [
                        "No",
                        "Rentang uji",
                        "Parameter terpilih",
                        "Skor latih",
                        "Trade uji",
                        "Hasil bersih uji",
                        "Drawdown uji",
                        "Kill switch",
                    ],
                    S.Folds,
                    fold,
                    "Tidak ada lipatan.",
                ),
                spacing="2",
                width="100%",
                align="stretch",
            ),
        ),
        _section("Riwayat catatan"),
        _note(
            "Cara baca: semua catatan tracker atas nama strategi ini, terlama di atas. Waktu WITA. Hitungan = "
            "berapa pengujian yang diwakili catatan itu. Kolom Dipakai sebagai menjelaskan kenapa sebuah catatan "
            "menjadi hasil di halaman ini atau tidak. Hasil yang ditampilkan selalu catatan hasil historis "
            "TERAKHIR, bukan yang terbaik."
        ),
        _table(
            ["Catatan", "Dicatat", "Jenis", "Keluarga", "Hitungan", "Dipakai sebagai"],
            S.History,
            past,
            "Belum ada catatan pengujian untuk strategi ini.",
            max_height="260px",
        ),
        spacing="3",
        width="100%",
        align="stretch",
    )


# ---------------------------------------------------------------------- bandingkan
def _compare_tab() -> rx.Component:
    def line(row) -> rx.Component:
        return rx.table.row(
            rx.table.cell(rx.text(row["label"], size="1", color_scheme="gray")),
            rx.table.cell(_share(row["left"], row["left_opacity"], wrap=True)),
            rx.table.cell(_share(row["right"], row["right_opacity"], wrap=True)),
        )

    def warning(text) -> rx.Component:
        return rx.callout(text, icon="triangle-alert", color_scheme="orange", size="1", width="100%")

    return rx.vstack(
        rx.flex(
            _picker("Kiri", S.Left, lambda v: Strategy_State.set_left(v)),
            _picker("Kanan", S.Right, lambda v: Strategy_State.set_right(v)),
            spacing="4",
            wrap="wrap",
        ),
        rx.cond(
            S.Compare_Error != "",
            rx.callout(S.Compare_Error, icon="info", color_scheme="gray", size="1", width="100%"),
            rx.vstack(
                rx.foreach(S.Compare_Warnings, warning),
                _note(
                    "Cara baca: dua strategi pada baris yang sama, dari catatan hasil historis terakhir "
                    "masing-masing. Tidak ada selisih, peringkat, atau pemenang. Selama ada peringatan kondisi uji "
                    "di atas tabel, angka kedua kolom TIDAK sebanding: bedanya bisa berasal dari periode atau "
                    "metode, bukan dari strateginya. Teks hasil bersih yang lebih terang = angkanya lebih tinggi. "
                    'p terkoreksi di bawah 0,05 baru disebut signifikan. "-" = tidak tercatat.'
                ),
                rx.box(
                    rx.table.root(
                        rx.table.header(
                            rx.table.row(
                                rx.table.column_header_cell("Baris"),
                                rx.table.column_header_cell(S.Left),
                                rx.table.column_header_cell(S.Right),
                            )
                        ),
                        rx.table.body(rx.foreach(S.Compare_Rows, line)),
                        size="1",
                        variant="surface",
                        width="100%",
                    ),
                    overflow="auto",
                    width="100%",
                ),
                spacing="3",
                width="100%",
                align="stretch",
            ),
        ),
        spacing="3",
        width="100%",
        align="stretch",
    )


# ---------------------------------------------------------------------- metode (M9)
def _method_status(text) -> rx.Component:
    """Status metode di katalog. Tersedia tidak berarti menguntungkan."""
    return rx.match(
        text,
        (mcat.STATUS_AVAILABLE, _badge(text, "green")),
        (mcat.STATUS_NEEDS_DATA, _badge(text, "amber")),
        (mcat.STATUS_BLOCKED, _badge(text, "orange")),
        _badge(text, "gray"),
    )


def _method_verdict(text) -> rx.Component:
    return rx.match(
        text,
        (VERDICT_OK, _badge(text, "green")),
        (mcat.NOT_A_STRATEGY, rx.text(text, size="1", color_scheme="gray")),
        (mcat.NOT_TESTED, _badge(text, "gray")),
        _badge(text, "orange"),
    )


def _path_list(label: str, paths) -> rx.Component:
    return rx.cond(
        paths.length() > 0,
        rx.box(
            rx.text(label, size="1", color_scheme="gray"),
            rx.foreach(paths, lambda path: rx.code(path, size="1", style={"overflow_wrap": "anywhere"})),
            display="flex",
            flex_direction="column",
            gap="4px",
            width="100%",
        ),
    )


def _method_tab() -> rx.Component:
    def tier(row) -> rx.Component:
        return rx.text(
            rx.text("Tier ", row["tier"], ": ", row["title"], as_="span", weight="medium"),
            " (",
            row["count"],
            " metode). ",
            row["note"],
            size="1",
            color_scheme="gray",
        )

    def line(row) -> rx.Component:
        return rx.table.row(
            rx.table.cell(row["tier"]),
            rx.table.cell(
                rx.link(
                    row["name"],
                    size="1",
                    weight="medium",
                    underline="hover",
                    cursor="pointer",
                    title="Tampilkan penjelasan metode ini di bawah tabel",
                    on_click=Strategy_State.select_method(row["key"]),
                )
            ),
            rx.table.cell(row["category"]),
            rx.table.cell(_method_status(row["status"])),
            rx.table.cell(_method_verdict(row["verdict"])),
            rx.table.cell(rx.text(row["purpose"], size="1", style={"white_space": "normal", "min_width": "280px"})),
            background=rx.cond(row["key"] == S.Method_Key, "rgba(255,255,255,0.06)", "transparent"),
        )

    def reference(row) -> rx.Component:
        return rx.link(
            row["text"],
            href=row["url"],
            is_external=True,
            rel="noopener noreferrer",
            size="1",
            style={"overflow_wrap": "anywhere"},
        )

    m, d = S.Method_Summary, S.Method
    return rx.vstack(
        rx.flex(
            _badge(rx.text("Metode di katalog: ", m["total"], as_="span"), "gray"),
            _badge(rx.text("Tersedia: ", m["available"], as_="span"), "gray"),
            _badge(rx.text("Rencana: ", m["planned"], as_="span"), "gray"),
            _badge(rx.text("Butuh data: ", m["needs_data"], as_="span"), "gray"),
            _badge(rx.text("Blocked: ", m["blocked"], as_="span"), "gray"),
            spacing="2",
            wrap="wrap",
        ),
        _note(
            "Cara baca: satu baris = satu metode. Status menyatakan keadaan KODE, bukan mutu hasil: TERSEDIA = "
            "kodenya ada di repo dan punya tes (tidak berarti menguntungkan dan tidak berarti sudah dinilai pada "
            "data asli); RENCANA = data sudah ada, kode belum ditulis; BUTUH DATA = perlu data publik yang belum "
            "diunduh; BLOCKED = perlu data tick, order book, atau opsi yang tidak dimiliki proyek. Putusan uji "
            "hanya ada untuk metode yang berupa strategi dan berasal dari catatan pengujian, sama seperti di "
            'sub-tab Daftar; "Bukan strategi" berarti metode itu alat bantu (label, validasi, tebakan '
            "volatilitas) yang tidak menghasilkan trade sendiri. Klik nama metode untuk membaca kegunaan, cara "
            "baca, dan batasannya di bawah tabel."
        ),
        rx.box(rx.foreach(S.Method_Tiers, tier), display="flex", flex_direction="column", gap="2px", width="100%"),
        _table(
            ["Tier", "Metode", "Kelompok", "Status", "Putusan uji", "Kegunaan"],
            S.Method_Rows,
            line,
            "Katalog metode kosong.",
            max_height="460px",
        ),
        rx.cond(
            S.Method_Found,
            rx.vstack(
                rx.flex(
                    rx.text(d["name"], size="2", weight="bold"),
                    _method_status(d["status"]),
                    rx.text(d["tier"], size="1", color_scheme="gray"),
                    align="center",
                    spacing="2",
                    wrap="wrap",
                ),
                rx.cond(
                    d["blocker"] != "",
                    rx.callout(d["blocker"], icon="lock", color_scheme="amber", size="1", width="100%"),
                ),
                rx.box(
                    _card(
                        "Kegunaan dan cara baca",
                        "book-open",
                        _block("Untuk apa", d["purpose"]),
                        _block("Cara membaca keluarannya", d["reading"]),
                    ),
                    _card(
                        "Batasan dan data",
                        "triangle-alert",
                        _block("Batasan", d["limits"]),
                        _block("Data yang dibutuhkan", d["data"]),
                    ),
                    _card(
                        "Kode, uji, dan rujukan",
                        "file-code",
                        _row("Kelompok", d["category"]),
                        _row("Nama strategi", d["strategy"], "Nama di registry strategi; dipakai di --strategy"),
                        rx.flex(
                            rx.text("Putusan uji", size="1", color_scheme="gray"),
                            _method_verdict(d["verdict"]),
                            justify="between",
                            align="center",
                            width="100%",
                        ),
                        _row("Dokumen", d["doc"]),
                        _path_list("Letak kode", S.Method_Modules),
                        _path_list("Letak tes", S.Method_Tests),
                        rx.cond(
                            S.Method_Refs.length() > 0,
                            rx.box(
                                rx.text("Rujukan utama", size="1", color_scheme="gray"),
                                rx.foreach(S.Method_Refs, reference),
                                display="flex",
                                flex_direction="column",
                                gap="4px",
                                width="100%",
                            ),
                            _note("Rujukan: lihat dokumen di atas."),
                        ),
                    ),
                    display="grid",
                    grid_template_columns="repeat(auto-fit, minmax(300px, 1fr))",
                    gap="12px",
                    width="100%",
                ),
                spacing="3",
                width="100%",
                align="stretch",
            ),
        ),
        spacing="3",
        width="100%",
        align="stretch",
    )


# ---------------------------------------------------------------------- panel
def _usage() -> rx.Component:
    def line(label: str, *content) -> rx.Component:
        return rx.box(rx.text(label, size="1", weight="bold", color_scheme="green"), *content)

    return rx.card(
        rx.vstack(
            rx.flex(
                rx.icon("info", size=14),
                rx.text("Tentang halaman ini", size="2", weight="bold"),
                align="center",
                spacing="2",
            ),
            line(
                "Apa ini",
                _note(
                    "Penampil strategi terdaftar dan hasil pengujian yang sudah tersimpan di "
                    "research/test_tracker.jsonl. Membuka halaman ini tidak menjalankan pengujian dan tidak "
                    "menambah jumlah pengujian."
                ),
            ),
            line(
                "Kegunaan",
                _note(
                    "Melihat strategi apa saja yang ada, sudah diuji berapa kali, dengan kondisi apa, berapa "
                    "biayanya, dan apakah lolos checklist metode."
                ),
            ),
            line(
                "Batasan",
                _note(
                    "Angka diambil dari ringkasan yang tersimpan. Kurva modal di Detail hanya ada bila catatannya "
                    "punya arsip (titik harian, bukan per candle). Hasil sesi paper dan testnet ada di halaman "
                    "Execution dan tidak dicampur ke sini; replay hanya muncul di Riwayat. Catatan yang menyentuh "
                    "holdout tidak ditampilkan. Angka masa lalu bukan janji hasil ke depan."
                ),
            ),
            line(
                "Menambah hasil",
                _note(
                    "Jalankan pengujian di terminal, lalu tekan Muat ulang. Setiap kali dijalankan, jumlah pengujian "
                    "bertambah dan p terkoreksi makin berat, jadi tulis hipotesisnya dulu:"
                ),
                rx.code(BACKTEST_COMMAND, size="1", style={"white_space": "pre-wrap", "overflow_wrap": "anywhere"}),
            ),
            spacing="2",
            width="100%",
            align="stretch",
        ),
        width="100%",
    )


def _portfolio_tab() -> rx.Component:
    """Pisahkan alasan tidak ikut dari hasil gabungan. Jangan isi keadaan kosong dengan angka contoh."""

    def excluded(row: Any) -> rx.Component:
        return rx.table.row(rx.table.cell(row["name"]), rx.table.cell(row["verdict"]), rx.table.cell(row["reason"]))

    def allocation(row: Any) -> rx.Component:
        return rx.table.row(
            rx.table.cell(row["name"]),
            rx.table.cell(row["id"]),
            rx.table.cell(_share(row["weight"], row["weight_opacity"])),
            rx.table.cell(_share(row["risk"], row["risk_opacity"])),
            rx.table.cell(row["trades"]),
            rx.table.cell(row["cost"]),
        )

    summary = S.Portfolio_Summary
    return rx.vstack(
        _card(
            "Portofolio",
            "layers",
            rx.cond(S.Portfolio_Message != "", rx.text(S.Portfolio_Message, size="2", weight="medium")),
            rx.cond(
                S.Portfolio_Choices,
                rx.segmented_control.root(
                    *[rx.segmented_control.item(label, value=key) for key, label in METHODS.items()],
                    value=S.Portfolio_Method,
                    size="1",
                    on_change=lambda v: S.set_portfolio_method(v),
                ),
            ),
            _note(
                "Bobot adalah bagian modal untuk tiap strategi. Sama rata membagi modal sama besar. HRP "
                "mengelompokkan strategi yang bergerak mirip, lalu memberi bagian lebih kecil ke kelompok "
                "yang lebih berisiko. Varians minimum mencari pembagian dengan gejolak gabungan terendah."
            ),
            _note(
                "Bobot memakai masa lalu. Korelasi bisa berubah dan pembagian modal tidak membuat strategi "
                "yang rugi menjadi untung."
            ),
        ),
        rx.cond(
            S.Portfolio_Ready,
            rx.vstack(
                _card(
                    "Pembagian modal dan risiko",
                    "scale",
                    _note(
                        "Bobot dan kontribusi risiko memakai 30 hari pertama yang lengkap untuk semua strategi. "
                        "Kontribusi negatif berarti strategi meredam gejolak gabungan. Teks makin pekat berarti "
                        "angka makin besar di kolomnya. Tanda - berarti tidak bisa dihitung."
                    ),
                    _note(
                        "Jumlah trade dan biaya berasal dari seluruh catatan masing-masing, bukan transaksi "
                        "portofolio. Hanya tanggal bersama yang dipakai untuk kurva."
                    ),
                    _table(
                        ["Strategi", "Catatan", "Bobot", "Kontribusi risiko", "Trade", "Biaya (USDT)"],
                        S.Portfolio_Rows,
                        allocation,
                        "Tidak ada pembobotan.",
                    ),
                    _row("Jumlah pengujian di tracker", summary["tests"]),
                ),
                _card(
                    "Risiko dan kurva gabungan",
                    "chart-line",
                    rx.foreach(S.Portfolio_Warnings, lambda w: rx.text(w, size="2", color_scheme="amber")),
                    _row("Periode setelah pembobotan", summary["period"]),
                    _row("Hari yang dihitung", summary["days"]),
                    _row("Volatilitas tahunan", summary["volatility"]),
                    _row("Penurunan terdalam", summary["drawdown"]),
                    _note(
                        "Indeks mulai dari 100 setelah bobot ditetapkan. Volatilitas mengukur besar perubahan "
                        "harian dalam skala setahun. Penurunan dihitung dari puncak sebelumnya, bukan dari 100."
                    ),
                    _note(
                        "Strategi dipilih dengan putusan saat ini, bukan putusan di masa lalu. Ini ilustrasi "
                        "historis dengan bobot dikembalikan setiap hari, tanpa biaya tambahan penyesuaian bobot."
                    ),
                    _plot(S.Portfolio_Figure),
                ),
                align="stretch",
                width="100%",
                spacing="3",
            ),
        ),
        rx.cond(
            S.Portfolio_Excluded.length() > 0,
            _card(
                "Strategi yang belum ikut",
                "list-checks",
                _note(
                    "Baca alasan di kolom terakhir. Hanya hasil historis terbaru yang diperiksa, bukan yang "
                    "terbaik. Tanda - berarti putusan tidak tersedia atau hasil tidak boleh ditampilkan."
                ),
                _table(["Strategi", "Putusan", "Alasan tidak ikut"], S.Portfolio_Excluded, excluded, "Tidak ada."),
            ),
        ),
        align="stretch",
        width="100%",
        spacing="3",
    )


def _panel_strategy() -> rx.Component:
    return rx.vstack(
        rx.cond(
            S.Error != "", rx.callout(S.Error, icon="triangle-alert", color_scheme="orange", size="1", width="100%")
        ),
        rx.box(
            rx.flex(
                rx.flex(
                    rx.icon("list-checks", size=14),
                    rx.text("Strategi", size="2", weight="bold"),
                    align="center",
                    spacing="2",
                ),
                rx.flex(
                    rx.segmented_control.root(
                        *[rx.segmented_control.item(name, value=name) for name in SUB_TABS],
                        value=S.Sub_Tab,
                        size="1",
                        on_change=lambda v: Strategy_State.set_sub_tab(v),
                        flex_shrink="0",
                    ),
                    rx.icon_button(
                        rx.icon("refresh-cw", size=13),
                        size="1",
                        variant="soft",
                        title="Muat ulang: baca lagi daftar strategi dan catatan pengujian",
                        on_click=S.reload,
                    ),
                    align="center",
                    spacing="2",
                    max_width="100%",
                    overflow_x="auto",
                ),
                justify="between",
                align="center",
                wrap="wrap",
                spacing="2",
                padding="8px 10px",
                border_bottom=BORDER,
            ),
            rx.box(
                rx.match(
                    S.Sub_Tab,
                    (SUB_TABS[1], _detail_tab()),
                    (SUB_TABS[2], _compare_tab()),
                    (SUB_TABS[3], _method_tab()),
                    (SUB_TABS[4], _portfolio_tab()),
                    _list_tab(),
                ),
                padding="12px",
            ),
            background=PANEL,
            border=BORDER,
            border_radius="10px",
            width="100%",
        ),
        _usage(),
        spacing="3",
        width="100%",
        padding="4px 16px 32px 0",
    )


def _plot(figure: Any, height: str = "370px") -> rx.Component:
    """Roda mouse tetap menggulir halaman, bukan memperbesar gambar."""
    return rx.box(
        rx.plotly(data=figure, width="100%", height=height, config=PLOT_CONFIG),
        min_height=height,
        width="100%",
        min_width="0",
        overflow="hidden",
    )


def _risk_input(label: str, key: str, value: Any) -> rx.Component:
    """Isian bilangan bulat bebas; batas sebenarnya diperiksa sebelum hitungan."""
    return rx.vstack(
        rx.text(label, size="1", color_scheme="gray"),
        rx.input(
            type="number",
            value=value,
            aria_label=label,
            size="2",
            width="100%",
            disabled=S.Risk_Busy,
            on_change=lambda v: S.set_risk(key, v),
        ),
        spacing="1",
        align="stretch",
        min_width="0",
        flex="1 1 120px",
    )


def _risk_field(label: str, control: rx.Component, flex: str) -> rx.Component:
    """Label kecil di atas satu kendali, supaya semua kendali sejajar dalam satu baris."""
    return rx.vstack(
        rx.text(label, size="1", color_scheme="gray"),
        control,
        spacing="1",
        align="stretch",
        min_width="0",
        flex=flex,
    )


def _risk_controls() -> rx.Component:
    """Selebar halaman, di atas grafik. Hanya tampilkan pilihan yang memiliki arsip catatan terakhir."""
    return _card(
        "Pengaturan simulasi",
        "sliders-horizontal",
        rx.cond(
            S.Risk_Names.length() > 0,
            rx.vstack(
                rx.flex(
                    _risk_field(
                        "Strategi (yang punya arsip hasil historis terakhir)",
                        rx.select(
                            S.Risk_Names,
                            value=S.Risk_Name,
                            disabled=S.Risk_Busy,
                            width="100%",
                            on_change=lambda v: S.set_risk("name", v),
                        ),
                        "2 1 240px",
                    ),
                    _risk_field(
                        "Metode",
                        rx.segmented_control.root(
                            rx.segmented_control.item("Per trade (iid)", value="iid"),
                            rx.segmented_control.item("Blok", value="block"),
                            value=S.Risk_Method,
                            size="2",
                            disabled=S.Risk_Busy,
                            on_change=lambda v: S.set_risk("method", v),
                        ),
                        "0 1 auto",
                    ),
                    _risk_input("Jumlah jalur", "paths", S.Risk_Paths),
                    rx.cond(S.Risk_Method == "block", _risk_input("Panjang blok (trade)", "block", S.Risk_Block)),
                    _risk_input("Seed", "seed", S.Risk_Seed),
                    rx.button(
                        rx.cond(S.Risk_Busy, "Menghitung...", "Jalankan simulasi"),
                        on_click=S.simulate,
                        disabled=S.Risk_Busy,
                        size="2",
                        flex="0 0 auto",
                    ),
                    wrap="wrap",
                    spacing="3",
                    align="end",
                    width="100%",
                ),
                _note(
                    "100 sampai 100.000 jalur, maksimal 20 juta trade simulasi. Seed yang sama mengulang acakan "
                    "yang sama. Blok minimal satu trade."
                ),
                rx.cond(S.Risk_Error != "", rx.callout(S.Risk_Error, icon="info", color_scheme="orange", size="1")),
                align="stretch",
                spacing="3",
                width="100%",
            ),
            _note(
                "Belum ada arsip untuk hasil terakhir. Buka Strategy › Detail › Kurva modal untuk melihat "
                "cara membuat arsip, lalu tekan Muat ulang."
            ),
        ),
        rx.flex(
            rx.button("Muat ulang", variant="soft", on_click=S.reload, disabled=S.Risk_Busy, size="1"),
            justify="start",
        ),
    )


def _risk_conclusion() -> rx.Component:
    """Kalimat inti lalu satu baris per topik. Disusun dari angka tabel Ringkasan dengan aturan tetap."""

    def line(row: Any) -> rx.Component:
        return rx.flex(
            rx.text(row["topik"], size="1", color_scheme="gray", flex="0 0 130px"),
            rx.text(row["isi"], size="2", flex="1 1 260px", min_width="0", style={"overflow_wrap": "anywhere"}),
            wrap="wrap",
            spacing="2",
            width="100%",
            padding="6px 0",
            border_top=BORDER,
        )

    return _card(
        "Kesimpulan",
        "lightbulb",
        _note(
            "Kegunaan: membaca hasil simulasi dalam beberapa kalimat. Disusun otomatis dari angka tabel Ringkasan "
            "dengan aturan tetap, jadi berubah mengikuti strategi dan pengaturan. P5 = batas 5% jalur terendah, "
            "P95 = batas 5% jalur tertinggi. Bukan rekomendasi dan bukan bukti strategi untung."
        ),
        rx.text(S.Risk_Headline, size="3", weight="medium", style={"overflow_wrap": "anywhere"}),
        rx.box(rx.foreach(S.Risk_Conclusion, line), width="100%"),
    )


AREA_COLORS = {"hijau": "#26a69a", "merah": "#ef5350"}  # sama dengan batang sebaran di gambar


def _risk_analysis() -> rx.Component:
    """Analisis batang hijau dan merah, satu baris per topik, dengan tanda warna areanya."""

    def line(row: Any) -> rx.Component:
        dot = rx.match(
            row["area"],
            *[
                (area, rx.box(width="9px", height="9px", border_radius="2px", background=color, flex="0 0 auto"))
                for area, color in AREA_COLORS.items()
            ],
            rx.box(width="9px", height="9px", flex="0 0 auto"),
        )
        return rx.flex(
            rx.flex(
                dot, rx.text(row["topik"], size="1", color_scheme="gray"), align="center", gap="6px", flex="0 0 130px"
            ),
            rx.text(row["isi"], size="2", flex="1 1 260px", min_width="0", style={"overflow_wrap": "anywhere"}),
            wrap="wrap",
            spacing="2",
            width="100%",
            padding="6px 0",
            border_top=BORDER,
        )

    return rx.vstack(
        rx.text("Analisis sebaran hasil akhir", size="2", weight="bold"),
        _note(
            "Kegunaan: membaca batang hijau dan merah di kanan gambar. Hijau = jalur berakhir untung, merah = "
            "berakhir rugi atau impas. Disusun otomatis dari semua jalur dengan aturan tetap. Batasan: ini "
            "peluang bila trade yang SAMA datang dalam urutan lain, bukan peluang untung ke depan."
        ),
        rx.box(rx.foreach(S.Risk_Analysis, line), width="100%"),
        align="stretch",
        width="100%",
        spacing="2",
    )


def _risk_summary() -> rx.Component:
    """Dua tabel dengan petunjuk untuk membaca persentil dan peluang."""

    def metric(row: Any) -> rx.Component:
        return rx.table.row(
            rx.table.cell(row["ukuran"]),
            *[
                rx.table.cell(_share(row[key], row[f"{key}_opacity"]))
                for key in ("p5", "p25", "p50", "p75", "p95", "asli")
            ],
        )

    def probability(row: Any) -> rx.Component:
        return rx.table.row(rx.table.cell(row["peristiwa"]), rx.table.cell(_share(row["peluang"], row["opacity"])))

    return _card(
        "Ringkasan",
        "table",
        _note(S.Risk_Settings),
        _note(
            "P50 adalah nilai tengah. Untuk melihat jalur yang buruk, baca P5 hasil akhir dan P95 penurunan "
            "terdalam. Kolom Asli menempatkan urutan historis di antara simulasi. Makin pekat, makin besar "
            "angkanya dalam satu baris."
        ),
        _table(["Ukuran", "P5", "P25", "P50", "P75", "P95", "Asli"], S.Risk_Rows, metric, "Belum ada simulasi."),
        _note(
            "Peluang adalah bagian jalur yang mengalami kejadian tersebut. Angka lebih pekat berarti lebih "
            "sering terjadi. Tanda - berarti batas tidak tercatat, bukan peluang nol."
        ),
        _table(["Kejadian", "Peluang"], S.Risk_Probabilities, probability, "Belum ada simulasi."),
    )


def _panel_risk() -> rx.Component:
    """Simulasi jalur dari arsip, tanpa mengubah peringkat atau putusan kelayakan."""
    return rx.vstack(
        rx.heading("Risiko urutan trade", size="5"),
        _note(
            "Monte Carlo mengacak ulang trade setelah biaya dari arsip terakhir. Simulasi ini tidak menjalankan "
            "backtest, tidak menulis ke tracker dan tidak menambah jumlah pengujian."
        ),
        rx.cond(S.Error != "", rx.callout(S.Error, icon="info", color_scheme="orange", size="1")),
        _risk_controls(),
        rx.box(
            _card(
                "Sebaran kurva modal",
                "chart-line",
                rx.cond(
                    S.Risk_Settings != "",
                    rx.vstack(
                        rx.text(S.Risk_Source, size="2", weight="medium"),
                        rx.foreach(S.Risk_Warnings, lambda w: rx.text(w, size="2", color_scheme="orange")),
                        _note(
                            "Garis putih menunjukkan urutan asli. Garis biru adalah nilai tengah di tiap nomor trade. "
                            "Pita pekat memuat 50% tengah jalur dan pita tipis 90%. P50 bukan satu jalur nyata."
                        ),
                        _note(
                            "Garis tipis adalah jalur contoh: hijau berakhir untung, merah berakhir rugi atau impas. "
                            "Batang di kanan menunjukkan sebaran hasil akhir semua jalur pada sumbu tegak yang sama: "
                            "makin panjang batang, makin banyak jalur yang berakhir di rentang itu. Garis putus-putus "
                            "merah = 0% (modal awal), batas antara area hijau dan merah."
                        ),
                        _plot(S.Risk_Figure, "440px"),
                        _risk_analysis(),
                        align="stretch",
                        width="100%",
                        spacing="2",
                    ),
                    _note(
                        rx.cond(
                            S.Risk_Busy, "Menghitung...", "Jalankan simulasi untuk melihat rentang perubahan modal."
                        )
                    ),
                ),
            ),
            width="100%",
            min_width="0",
        ),
        rx.cond(S.Risk_Settings != "", _risk_conclusion()),
        rx.cond(S.Risk_Settings != "", _risk_summary()),
        _card(
            "Kegunaan, cara baca, batasan",
            "book-open",
            _note(
                "Seberapa dalam modal bisa turun jika rangkaian trade berbeda? Tiap jalur mengambil sampel "
                "sebanyak trade asli. Trade yang sama bisa muncul berulang kali atau tidak terambil."
            ),
            _note(
                "Per trade (iid) mengacak satu per satu dan memutus kaitan antartrade. Blok mengambil beberapa "
                "trade berurutan sekaligus, kembali ke awal bila melewati akhir arsip. Rentetan rugi di dalam "
                "blok tetap utuh."
            ),
            _note(
                "Drawdown adalah jarak dari puncak modal. Di sini modal hanya dilihat saat trade selesai. "
                "Penurunan biasanya lebih dangkal daripada backtest per candle karena rugi saat posisi masih "
                "terbuka tidak terlihat."
            ),
            _note(
                "Jalur terus berjalan meski melewati batas penghentian (kill switch). Aturan risiko tidak "
                "diterapkan ulang. Simulasi tidak memperhitungkan perubahan pasar di masa depan dan tidak "
                "membuktikan strategi akan untung."
            ),
        ),
        align="stretch",
        width="100%",
        spacing="3",
        padding="4px 16px 32px 0",
    )


@rx.page(route="/terminal/strategy_n_risk", title="Numora | Strategy & Risk Management", on_load=Strategy_State.on_load)
@terminal_template
def index() -> rx.Component:
    return rx.cond(terminal_template_state.tab_params == "risk", _panel_risk(), _panel_strategy())
