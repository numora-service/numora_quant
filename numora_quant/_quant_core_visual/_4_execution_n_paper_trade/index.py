"""Halaman Execution: chart live sesi paper (TradingView Lightweight Charts) beserta status akun dan risiko.

Halaman ini penampil. Tombol "Pantau pasar live" memulai sesi yang hanya menampilkan pasar saat ini (tanpa
strategi, tanpa order). Sesi paper dan testnet dijalankan `scripts/run_live.py` di terminal; lihat `docs/LIVE_UI.md`.
"""

import reflex as rx

from numora_quant._components.template.terminal_template import terminal_template
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import live_profile as lp
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import ml_view as mv
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import session_view as sv
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import trade_flow as tf
from numora_quant._quant_core_visual._2_strategy._sim_tab import indicator_legend, indicator_picker, indicator_settings

from ._states import (
    CHART_ID,
    FOOTPRINT_VISIBLE_BARS,
    INDICATOR_NOTE,
    INDICATOR_TABS,
    TABLE_TABS,
    WATCH_SESSION,
    Execution_State,
)

S = Execution_State
BG = "#131722"
BORDER = "1px solid rgba(255,255,255,0.12)"
DEMO_COMMAND = "python scripts/run_live.py --mode demo --strategy random_entry --tf 5 --session demo"
PAPER_COMMAND = (
    "python scripts/run_live.py --mode paper --strategy donchian_breakout --tf 15 --session coba1 "
    '--step 0.001 --min-qty 0.001 --min-notional 50 --hypothesis "..."'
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
    """Kartu panel, serupa kartu Setting chart di tab Research."""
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
        flex="1 1 260px",
        min_width="0",
        background="rgba(19, 23, 34, 0.82)",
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


def _note(text) -> rx.Component:
    return rx.text(text, size="1", color_scheme="gray")


def _badge(text, scheme: str, **props) -> rx.Component:
    return rx.badge(text, color_scheme=scheme, variant="soft", radius="full", **props)


def _health_badge() -> rx.Component:
    return rx.match(
        S.Health,
        (sv.HEALTH_RUNNING, _badge("Berjalan", "green")),
        (sv.HEALTH_STALE, _badge("Diam: proses kemungkinan mati", "orange")),
        (sv.HEALTH_STOPPED, _badge("Berhenti", "gray")),
        _badge("Tidak diketahui", "gray"),
    )


# ---------------------------------------------------------------------- baris atas dan chart
def _watch_button() -> rx.Component:
    """Satu klik untuk melihat pasar saat ini. Tidak ada strategi dan tidak ada order di sesi ini."""
    return rx.cond(
        S.Watch_Running,
        rx.button(
            rx.icon("square", size=13),
            "Hentikan pantau",
            size="1",
            variant="soft",
            color_scheme="orange",
            title="Hentikan proses pantau pasar. Sesi lain tidak disentuh.",
            on_click=S.stop_watch,
        ),
        rx.button(
            rx.icon("radio", size=13),
            "Pantau pasar live",
            size="1",
            variant="solid",
            color_scheme="green",
            title="Tampilkan candle dan transaksi BTCUSDT futures yang sedang berjalan. Data publik Binance; tanpa "
            "strategi, tanpa posisi, tanpa order, dan tidak dihitung sebagai pengujian.",
            on_click=S.start_watch,
        ),
    )


def _watch_note() -> rx.Component:
    return rx.cond(
        S.Watch_Note != "",
        rx.callout(
            S.Watch_Note,
            icon="info",
            color_scheme=rx.cond(S.Watch_Starting, "green", "gray"),
            size="1",
            width="100%",
        ),
    )


def _toolbar() -> rx.Component:
    return rx.flex(
        rx.flex(
            rx.text("Sesi", size="2", color_scheme="gray"),
            rx.select(
                S.Sessions,
                value=S.Session,
                placeholder="Belum ada sesi",
                size="1",
                on_change=lambda v: Execution_State.set_session(v),
            ),
            rx.icon_button(
                rx.icon("refresh-cw", size=13),
                size="1",
                variant="soft",
                title="Baca ulang daftar sesi",
                on_click=S.rescan,
            ),
            _watch_button(),
            align="center",
            spacing="2",
            wrap="wrap",
        ),
        rx.cond(
            S.Has_View,
            rx.flex(
                _health_badge(),
                rx.cond(S.Synthetic, _badge("Candle BUATAN (demo), bukan data pasar", "orange")),
                rx.cond(S.Session == WATCH_SESSION, _badge("Pantau pasar: tanpa strategi, tanpa order", "green")),
                rx.cond(
                    S.Account["testnet"] == "1",
                    _badge("Testnet: order uang mainan ke Binance Demo Trading", "amber"),
                    _badge("Akun tiruan: tidak ada order ke bursa", "gray"),
                ),
                rx.cond(S.Kill_File, _badge("KILL aktif: order baru ditolak", "orange")),
                align="center",
                spacing="2",
                wrap="wrap",
            ),
        ),
        justify="between",
        align="center",
        spacing="3",
        wrap="wrap",
        width="100%",
    )


def _zoom_button(icon: str, title: str, script: str) -> rx.Component:
    return rx.icon_button(
        rx.icon(icon, size=14),
        size="1",
        variant="soft",
        color_scheme="gray",
        title=title,
        on_click=rx.call_script(script),
    )


def _chart() -> rx.Component:
    """Kotak chart. Zoom lewat roda mouse (bisa dimatikan di Setting chart) atau tombol di pojok kanan atas."""
    call = f"window.NumoraLive && window.NumoraLive.{{}}('{CHART_ID}'{{}})"
    return rx.box(
        rx.box(id=CHART_ID, width="100%", height="100%"),
        rx.text(
            id=f"{CHART_ID}-legend",
            size="1",
            color_scheme="gray",
            position="absolute",
            top="6px",
            left="10px",
            z_index="3",
            pointer_events="none",
            style={"font_variant_numeric": "tabular-nums"},
        ),
        rx.text(
            id=f"{CHART_ID}-profile",
            size="1",
            color_scheme="gray",
            position="absolute",
            top="50px",
            left="10px",
            z_index="3",
            pointer_events="none",
            style={"font_variant_numeric": "tabular-nums"},
        ),
        rx.text(
            id=f"{CHART_ID}-footprint",
            size="1",
            color_scheme="gray",
            position="absolute",
            top="66px",
            left="10px",
            z_index="3",
            pointer_events="none",
            style={"font_variant_numeric": "tabular-nums"},
        ),
        rx.flex(
            _zoom_button("zoom-in", "Perbesar", call.format("zoom", ", 0.7")),
            _zoom_button("zoom-out", "Perkecil", call.format("zoom", ", 1.4")),
            _zoom_button("chevrons-right", "Ke candle terakhir", call.format("latest", "")),
            _zoom_button("maximize-2", "Tampilkan semua", call.format("fit", "")),
            rx.button(
                rx.icon("chart-line", size=13),
                "Indikator",
                size="1",
                variant="soft",
                color_scheme="gray",
                title="Pasang indikator di chart live (daftar yang sama dengan chart Simulasi)",
                on_click=S.set_picker(True),
                custom_attrs={"data-numora-live-indicators": "1"},
            ),
            spacing="1",
            position="absolute",
            top="26px",
            left="10px",
            z_index="3",
        ),
        # Legenda indikator terpasang, di bawah keterangan profil dan footprint.
        rx.vstack(
            indicator_legend(S, CHART_ID),
            rx.cond(S.Indicator_Error != "", rx.text(S.Indicator_Error, size="1", color_scheme="orange")),
            position="absolute",
            top="84px",
            left="10px",
            max_width="calc(100% - 90px)",
            z_index="3",
            spacing="0",
            pointer_events="none",
        ),
        indicator_settings(S, CHART_ID, INDICATOR_NOTE),
        indicator_picker(S),
        position="relative",
        width="100%",
        # Footprint butuh ruang tegak, dan tiap indikator berpanel sendiri menambah tinggi (dihitung di state).
        height=S.Chart_Height,
        background=BG,
        border=BORDER,
        border_radius="10px",
        overflow="hidden",
    )


# ---------------------------------------------------------------------- kartu
def _session_card() -> rx.Component:
    h = S.Head
    return _card(
        "Sesi & koneksi",
        "radio",
        _section("Sesi"),
        _row("Strategi", h["strategy"]),
        _row("Simbol", h["symbol"]),
        _row("Timeframe", h["timeframe"], "Sinyal dihitung di timeframe ini; stop diperiksa di candle dasar."),
        _row("Parameter", h["params"]),
        _row("Sumber candle", h["source"]),
        _row("Mulai (WITA)", h["started"]),
        _row("Catatan tracker", h["tracker_id"], "Nomor catatan pengujian sesi ini di test tracker."),
        _section("Koneksi"),
        _row("Keadaan", h["health"]),
        _note(h["health_detail"]),
        _row("Stream", h["connection"]),
        _row("Sambung ulang", h["reconnects"]),
        _row("Candle dasar terakhir (WITA)", h["last_bar"]),
        _row("Candle diproses", h["bars"]),
    )


def _account_card() -> rx.Component:
    a = S.Account
    return _card(
        "Akun & posisi",
        "wallet",
        _section("Akun tiruan"),
        _row("Ekuitas", a["equity"], "Saldo ditambah untung rugi posisi terbuka di harga terakhir."),
        _row("Berubah dari saldo awal", a["equity_change"]),
        _row("Saldo awal", a["initial"]),
        _row("Harga terakhir", a["price"]),
        _section("Posisi terbuka"),
        _row("Posisi", a["position"]),
        _row("Harga masuk", a["entry"]),
        _row("Stop", a["stop"]),
        _row("Take profit", a["take_profit"]),
        _row("Belum direalisasi", a["unrealized"], "Berubah mengikuti harga; belum termasuk biaya keluar."),
        _section("Ringkasan sesi"),
        _row("Trade tertutup", a["n_trades"]),
        _row("Biaya (fee + slippage)", a["costs"]),
        _row("Hasil bersih trade", a["net_pnl"], "Jumlah untung rugi trade tertutup setelah biaya."),
        _row("Order ditolak", a["rejections"]),
        _note("Angka akun tiruan. Belum tentu sama dengan hasil nyata dan bukan bukti strategi menguntungkan."),
        rx.cond(
            a["testnet"] == "1",
            rx.fragment(
                _section("Order testnet (uang mainan)"),
                _row(
                    "Keadaan",
                    a["exchange_state"],
                    "Kegunaan: menguji pipa order (tanda tangan, kirim, isi, cocokkan posisi) di Binance Demo "
                    "Trading. Bila berhenti, order pembuka tidak dikirim lagi; order penutup tetap dikirim.",
                ),
                _row(
                    "Posisi",
                    a["exchange_position"],
                    "Catatan sesi = posisi akibat order sesi ini. Harus sama dengan posisi di akun testnet. Bila "
                    "tidak cocok, sesi berhenti membuka posisi dan file KILL dibuat.",
                ),
                _row("Order", a["exchange_orders"], "Tidak dikirim = kejadian basi atau cermin sedang berhenti."),
                _row(
                    "Stop di bursa",
                    a["exchange_stop"],
                    "Order stop yang hidup di bursa, dipasang di harga stop akun tiruan setelah order masuk terisi. "
                    "Tetap menjaga posisi saat program mati. Terpicu oleh harga testnet saat itu juga, jadi bisa "
                    "keluar lebih dulu daripada akun tiruan.",
                ),
                _row(
                    "Selisih harga isi",
                    a["exchange_slip"],
                    "Rata-rata selisih harga isi testnet dari harga acuan akun tiruan; positif = lebih buruk. "
                    "Memuat pergerakan harga selama jeda kirim, jadi bukan ukuran kualitas eksekusi.",
                ),
                _note(
                    "Order dikirim setelah candle dasar tutup, jadi terlambat sekitar satu candle dasar dari harga "
                    "akun tiruan. Take profit tidak dipasang di bursa: ia hanya jalan selama program hidup."
                ),
            ),
        ),
    )


def _risk_card() -> rx.Component:
    r = S.Risk
    return _card(
        "Risiko & tombol darurat",
        "shield-alert",
        _section("Keadaan"),
        _row("Order pembuka posisi", r["can_open"]),
        _row("Pemblokir", r["blocks"]),
        _row("Untung rugi session ini", r["session_pnl"], "Session risiko berganti tiap 00.00 UTC (08.00 WITA)."),
        _row("Sisa jatah rugi session", r["daily_loss_room"]),
        _row("Turun dari puncak", r["drawdown"]),
        _row("Trade di session ini", r["trades_in_session"]),
        _row("Rugi beruntun", r["consecutive_losses"]),
        _section("Aturan"),
        _row("Risiko per trade", r["risk_per_trade"]),
        _row("Batas rugi harian", r["daily_loss_limit"]),
        _row("Leverage maksimum", r["max_leverage"]),
        _section("Tombol darurat"),
        _row("Kill switch", r["kill"]),
        rx.button(
            rx.cond(S.Kill_File, "Hapus file KILL (izinkan order lagi)", "Buat file KILL (tolak order baru)"),
            size="1",
            variant="soft",
            color_scheme="orange",
            on_click=S.toggle_kill,
        ),
        _note(
            "Tombol ini hanya membuat atau menghapus file KILL di folder sesi. Selama file ada, engine menolak "
            "order pembuka posisi mulai candle berikutnya. Posisi yang sudah terbuka TIDAK ditutup; stop-nya "
            "tetap berlaku."
        ),
    )


def _switch(text: str, name: str, hint: str) -> rx.Component:
    return rx.flex(
        rx.text(text, size="1", title=hint),
        rx.switch(checked=getattr(S, name), size="1", on_change=lambda v: Execution_State.set_flag(name, v)),
        justify="between",
        align="center",
        width="100%",
    )


def _number(text: str, name: str, placeholder: str, hint: str) -> rx.Component:
    return rx.flex(
        rx.text(text, size="1", title=hint),
        rx.input(
            value=getattr(S, name),
            placeholder=placeholder,
            size="1",
            width="88px",
            on_change=lambda v: Execution_State.set_value(name, v),
        ),
        justify="between",
        align="center",
        width="100%",
    )


def _settings_card() -> rx.Component:
    return _card(
        "Setting chart",
        "settings-2",
        _section("Waktu"),
        _number(
            "Timeframe chart (menit)",
            "Chart_Minutes",
            "ikut sesi",
            "Angka bebas mulai 1 menit, mis. 1, 5, 20, 45. Kosong = timeframe sesi.",
        ),
        _number(
            "Jumlah candle", "Max_Bars", "500", f"Candle terakhir yang dimuat ke chart, 10 sampai {sv.MAX_BARS_LIMIT}."
        ),
        _section("Yang ditampilkan"),
        _switch("Volume", "Show_Volume", "Batang volume di bawah candle."),
        _switch("Ekuitas", "Show_Equity", "Garis ekuitas akun tiruan di panel bawah."),
        _switch("Penanda trade", "Show_Markers", "Panah masuk, titik keluar, kotak order ditolak."),
        _switch(
            "Garis posisi",
            "Show_Lines",
            "Garis harga masuk, stop, dan take profit posisi terbuka, berikut area merah dan hijau serta label PnL.",
        ),
        _switch(
            "Hitung mundur candle",
            "Show_Countdown",
            "Sisa waktu sampai candle berjalan tutup, di bawah label harga terakhir. Mengikuti timeframe chart.",
        ),
        _section("Cara pakai"),
        _switch(
            "Zoom roda mouse",
            "Wheel_Zoom",
            "Roda mouse di atas chart melebarkan dan menyempitkan candle. Dimatikan: roda mouse menggulir halaman.",
        ),
        _note(
            "Zoom roda mouse menyala: gulir roda mouse di atas chart untuk melebarkan atau menyempitkan candle, "
            "seperti TradingView; halaman tetap bisa digulir saat kursor di luar chart. Dimatikan: roda mouse "
            "selalu menggulir halaman. Geser chart dengan menyeret; zoom juga bisa dengan tombol + dan - di "
            "pojok chart atau dengan menyeret sumbu waktu. Waktu di chart WITA."
        ),
        rx.cond(S.Chart_Note != "", _note(S.Chart_Note)),
    )


def _ml_status_badge() -> rx.Component:
    return rx.match(
        S.ML["status"],
        (mv.STATUS_OK, _badge("Tersedia", "green")),
        (mv.STATUS_STALE, _badge("Perkiraan usang", "orange")),
        (mv.STATUS_NO_OPEN, _badge("Awal session tidak ada", "orange")),
        (mv.STATUS_HOLDOUT, _badge("Rentang holdout", "orange")),
        (mv.STATUS_CORRUPT, _badge("Berkas rusak", "orange")),
        _badge("Belum ada berkas", "gray"),
    )


def _indicator_card() -> rx.Component:
    profiles_tab = rx.vstack(
        _section("Profil harian"),
        _switch("Volume Profile", "Show_VP", "Batang mendatar: volume yang terjadi di tiap baris harga, per hari."),
        _switch("TPO", "Show_TPO", "Batang mendatar: berapa blok 30 menit yang menyentuh tiap baris harga."),
        _switch("Garis POC, VAH, VAL", "Show_Levels", "Garis level profil yang sedang ditampilkan."),
        _number(
            "Tick per baris",
            "Profile_Ticks",
            str(lp.DEFAULT_TICKS_PER_ROW),
            "Angka bebas. Tinggi satu baris harga = tick dasar x angka ini (BTCUSDT: 200 = 20 USDT).",
        ),
        _number("Value area (%)", "VA_Percent", str(lp.DEFAULT_VA_PERCENT), "Angka bebas 1 sampai 100. Bawaan 70."),
        _section("Cara baca singkat"),
        _note(
            "Satu profil = satu hari (mulai 08.00 WITA), menempel di tepi kiri harinya. Oranye = TPO, hijau dan "
            "merah = Volume Profile (candle naik dan turun). Baris paling pekat = POC, agak pekat = value area. "
            "Penjelasan lengkap ada di kartu paling bawah."
        ),
        rx.cond(S.Profile_Note != "", _note(S.Profile_Note)),
        spacing="2",
        width="100%",
        align="stretch",
    )
    ml_tab = rx.vstack(
        rx.flex(
            rx.text("Prediksi volatilitas sesi ini", size="1", weight="bold", color_scheme="green"),
            _ml_status_badge(),
            justify="between",
            align="center",
            spacing="2",
            width="100%",
        ),
        _row("Sesi", S.ML["session_date"], "Satu sesi = 08.00 WITA sampai 08.00 WITA esok hari (00.00 UTC)."),
        _row(
            "Tebakan range",
            S.ML["range_text"],
            "Perkiraan besar gerak (tinggi - rendah) gabungan HAR-X + LightGBM, bukan arah harga.",
        ),
        _row(
            "Terjadi di sesi ini",
            S.ML["progress_text"],
            "Perbandingan range yang sudah terjadi di sesi ini terhadap tebakan.",
        ),
        _row(
            "Batas atas gerak (90%)",
            S.ML["bound_text"],
            "Batas awal 90% dari harga buka sesi (conformal gagal lolos uji M5, jadi batas awal yang dipakai).",
        ),
        _row(
            "Batas conformal",
            S.ML["conformal_text"],
            "Hanya catatan; tidak dipakai untuk garis karena gagal lulus penilaian M5.",
        ),
        _row(
            "Rezim HMM",
            S.ML["regime_text"],
            "Tenang atau ramai beserta peluangnya bila tersimpan di berkas.",
        ),
        _row("Berkas", S.ML["source"]),
        _row("Dibuat", S.ML["created"]),
        rx.cond(S.ML["message"] != "", _note(S.ML["message"])),
        _section("Garis di chart"),
        _switch(
            "Garis batas gerak (bukan target)",
            "Show_ML_Bounds",
            "Dua garis putus-putus mendatar (harga buka +/- batas atas gerak 90%). Hanya aktif bila perkiraan "
            "cocok dengan sesi berjalan. Ini batas besar gerak, bukan target harga.",
        ),
        _section("Panduan & batasan"),
        _note(f"Kegunaan: {mv.USAGE_TEXT['kegunaan']}"),
        _note(f"Cara baca: {mv.USAGE_TEXT['cara_baca']}"),
        _note(f"Batasan: {mv.USAGE_TEXT['batasan']}"),
        spacing="2",
        width="100%",
        align="stretch",
    )
    return _card(
        "Indikator chart",
        "chart-bar-big",
        rx.segmented_control.root(
            *[rx.segmented_control.item(name, value=name) for name in INDICATOR_TABS],
            value=S.Indicator_Tab,
            size="1",
            on_change=lambda v: Execution_State.set_indicator_tab(v),
        ),
        rx.match(S.Indicator_Tab, (INDICATOR_TABS[1], ml_tab), profiles_tab),
    )


def _flow_card() -> rx.Component:
    return _card(
        "Order flow",
        "arrow-left-right",
        _section("Per candle"),
        _switch("Volume delta", "Show_Delta", "Beli agresif dikurangi jual agresif per candle, di panel sendiri."),
        _switch(
            "Footprint",
            "Show_Footprint",
            "Isi tiap candle per baris harga: jual agresif di kiri, beli agresif di kanan. Dari tiap transaksi.",
        ),
        _section("Setting Footprint"),
        _number(
            "Tick per baris",
            "FP_Ticks",
            str(tf.DEFAULT_TICKS_PER_ROW),
            "Angka bebas. Tinggi satu baris harga = tick dasar x angka ini (BTCUSDT: 100 = 10 USDT, minimal 10).",
        ),
        _number(
            "Imbalance (banding)",
            "FP_Ratio",
            f"{tf.DEFAULT_RATIO:g}",
            "Angka bebas minimal 1. 3 = satu sisi minimal 3 kali sisi lawannya di baris sebelah (diagonal).",
        ),
        _section("Cara baca singkat"),
        _note(
            "Delta di atas nol = pembeli lebih agresif. Footprint: kiri merah = jual agresif, kanan hijau = beli "
            "agresif; makin pekat makin besar volumenya dibanding sel terbesar di candle itu. Kotak kuning = baris "
            "bervolume terbesar (POC candle). Garis terang di tepi sel dan angka tebal = imbalance. Saat "
            f"Footprint dinyalakan chart ditinggikan dan menampilkan {FOOTPRINT_VISIBLE_BARS} candle terakhir "
            "supaya selnya terbaca. Angka muncul bila selnya cukup besar; bila belum, baris Footprint di pojok "
            "kiri atas chart menyebut angka Tick per baris yang perlu diisi."
        ),
        rx.cond(S.Show_Footprint & (S.Footprint_Note != ""), _note(S.Footprint_Note)),
    )


# ---------------------------------------------------------------------- tabel
def _table(headers: list[str], rows, keys: list[str], empty: str) -> rx.Component:
    def line(row) -> rx.Component:
        return rx.table.row(*[rx.table.cell(row[key]) for key in keys])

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
            max_height="360px",
            overflow_y="auto",
            width="100%",
        ),
        _note(empty),
    )


def _tables() -> rx.Component:
    trade = rx.vstack(
        _note(
            "Cara baca: satu baris = satu trade yang sudah ditutup, terbaru di atas. Waktu WITA. Biaya = fee + "
            "slippage. Bersih = untung rugi setelah biaya, dalam USDT. R = bersih dibagi risiko yang dipasang "
            "(-1 berarti rugi tepat sebesar risiko)."
        ),
        _table(
            [
                "No",
                "Masuk",
                "Keluar",
                "Sisi",
                "Qty",
                "Harga masuk",
                "Harga keluar",
                "Alasan keluar",
                "Candle",
                "Biaya",
                "Bersih",
                "R",
            ],
            S.Trade_Rows,
            [
                "no",
                "entry_time",
                "exit_time",
                "side",
                "qty",
                "entry_price",
                "exit_price",
                "exit_reason",
                "bars_held",
                "costs",
                "net_pnl",
                "r_multiple",
            ],
            "Belum ada trade yang ditutup di sesi ini.",
        ),
        spacing="2",
        width="100%",
    )
    rejected = rx.vstack(
        _note(
            "Cara baca: order yang diminta strategi tetapi ditolak risk engine, terbaru di atas. Kolom Alasan "
            "menjelaskan aturan mana yang menolak. Order yang ditolak tidak pernah menjadi posisi."
        ),
        _table(
            ["Waktu", "Sisi", "Harga", "Stop", "Kode", "Alasan"],
            S.Rejection_Rows,
            ["time", "side", "price", "stop", "codes", "reasons"],
            "Belum ada order yang ditolak di sesi ini.",
        ),
        spacing="2",
        width="100%",
    )
    journal = rx.vstack(
        _note(
            f"Cara baca: catatan kejadian sesi, terbaru di atas, paling banyak {sv.MAX_JOURNAL_ROWS} baris. "
            "Waktu WITA. Sinyal dicatat saat candle strategi tutup; order dieksekusi di candle berikutnya."
        ),
        _table(["Waktu", "Jenis", "Kejadian"], S.Journal_Rows, ["time", "kind", "text"], "Jurnal masih kosong."),
        spacing="2",
        width="100%",
    )
    return rx.box(
        rx.vstack(
            rx.segmented_control.root(
                *[rx.segmented_control.item(name, value=name) for name in TABLE_TABS],
                value=S.Table_Tab,
                size="1",
                on_change=lambda v: Execution_State.set_table_tab(v),
            ),
            rx.match(S.Table_Tab, (TABLE_TABS[1], rejected), (TABLE_TABS[2], journal), trade),
            spacing="3",
            width="100%",
            align="start",
        ),
        padding="12px",
        background="rgba(19, 23, 34, 0.82)",
        border=BORDER,
        border_radius="10px",
        width="100%",
    )


# ---------------------------------------------------------------------- penjelasan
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
                    "Penampil sesi paper. Sesi dijalankan `scripts/run_live.py` di terminal dan menulis folder "
                    "runtime/live/<sesi>/. Halaman ini membaca folder itu sekali per detik."
                ),
            ),
            line(
                "Pantau pasar live",
                _note(
                    "Apa: tombol di baris atas yang menampilkan candle dan transaksi BTCUSDT futures yang sedang "
                    "berjalan (sesi bernama 'pasar'). Guna: melihat pasar saat ini dengan Volume Profile, TPO, "
                    "volume delta, dan Footprint tanpa mengetik perintah. Cara baca: sama dengan sesi lain; kartu "
                    "Akun tidak berubah karena tidak ada posisi. Batasan: tanpa strategi, tanpa posisi, tanpa order, "
                    "bukan pengujian; riwayat 3 hari terakhir diunduh ulang tiap mulai, dan Footprint baru terisi "
                    "sejak tombol ditekan. Butuh internet ke Binance (data publik, tanpa API key)."
                ),
            ),
            line(
                "Kegunaan",
                _note(
                    "Melihat candle yang sedang berjalan, di mana engine masuk dan keluar, letak stop, keadaan "
                    "akun tiruan, dan apakah aturan risiko sedang memblokir order."
                ),
            ),
            line(
                "Cara baca",
                _note(
                    "Panah = masuk (ke atas LONG, ke bawah SHORT), titik = keluar, kotak = order ditolak. Garis "
                    "putus-putus = stop atau take profit posisi terbuka. Selama ada posisi: area merah = jarak "
                    "dari harga masuk ke stop, area hijau = jarak dari harga masuk ke take profit (hanya bila "
                    "strateginya memasang take profit). Label di garis masuk = untung rugi berjalan (hijau untung, "
                    "merah rugi), sama dengan baris belum direalisasi di kartu Akun; label Stop dan Target = hasil "
                    "bila posisi keluar tepat di harga itu, sebelum biaya keluar. Candle paling kanan masih "
                    "berjalan dan bisa berubah sampai tutup; engine tidak pernah mengambil keputusan darinya."
                ),
            ),
            line(
                "Batasan",
                _note(
                    "Akun tiruan: tanpa antrean, funding tidak dihitung. Tidak ada order ke bursa, kecuali sesi "
                    "`--mode testnet` yang mengirim order uang mainan ke Binance Demo Trading. Timeframe "
                    "chart di bawah timeframe sesi disusun dari candle 1 menit yang disimpan sesi, jadi riwayatnya "
                    "sepanjang simpanan itu. Halaman ini tidak memulai atau menghentikan sesi."
                ),
            ),
            line(
                "Volume Profile",
                _note(
                    "Apa: jumlah volume yang terjadi di tiap baris harga selama satu hari. Guna: melihat harga yang "
                    "paling ramai diperdagangkan (POC) dan rentang tempat sebagian besar volume terjadi (value area, "
                    "dari VAL sampai VAH). Batasan: dihitung dari candle 1 menit, volume tiap candle dibagi rata ke "
                    "baris yang dilewatinya, jadi ini perkiraan, bukan data tiap transaksi. Hijau dan merah "
                    "mengikuti arah candle 1 menit, bukan pembeli atau penjual agresif."
                ),
            ),
            line(
                "TPO",
                _note(
                    "Apa: berapa blok 30 menit yang harganya menyentuh tiap baris harga dalam satu hari. Guna: "
                    "melihat harga yang paling lama diterima pasar, tanpa melihat volume. Rumusnya sama dengan TPO "
                    "di tab Research. Batasan: hari yang candle 1 menitnya tidak lengkap ditandai 'sebagian'; "
                    "profil hari berjalan masih berubah sampai hari tutup."
                ),
            ),
            line(
                "Volume delta",
                _note(
                    "Apa: volume beli agresif dikurangi volume jual agresif dalam satu candle. Guna: melihat sisi "
                    "mana yang lebih mendesak. Cara baca: batang hijau di atas nol = pembeli lebih agresif, merah di "
                    "bawah nol = penjual. Batasan: diambil dari angka taker buy pada candle Binance (jumlahnya "
                    "sama dengan delta Footprint bila transaksinya lengkap); delta besar tidak menjamin harga ikut "
                    "bergerak."
                ),
            ),
            line(
                "Footprint",
                _note(
                    "Apa: isi satu candle dipecah per baris harga. Tiap baris punya dua angka: volume jual agresif "
                    "(kiri) dan volume beli agresif (kanan). Guna: melihat di harga mana pembeli atau penjual "
                    "menyerang di dalam candle, yang tidak terlihat dari bentuk candle maupun delta totalnya. Cara "
                    "baca: sel makin pekat = volumenya makin besar; kotak kuning = baris teramai; garis terang di "
                    "tepi sel dan angka tebal = imbalance diagonal (beli di satu baris minimal sekian kali jual di "
                    "baris bawahnya, atau jual minimal sekian kali beli di baris atasnya), rumus yang sama dengan "
                    "Footprint tab Research; "
                    "angka di bawah candle = delta candle itu. Batasan: dihitung dari stream transaksi (aggTrade) "
                    "Binance, jadi hanya terisi selama proses sesi hidup; candle sebelum sesi dijalankan tidak "
                    "punya footprint. Candle yang transaksinya tidak lengkap ditandai 'sebagian'. Hanya tampilan: "
                    "strategi tidak membaca footprint, dan imbalance bukan sinyal yang sudah teruji."
                ),
            ),
            line(
                "Prediksi volatilitas sesi ini (ML M5)",
                _note(
                    f"Kegunaan: {mv.USAGE_TEXT['kegunaan']} Cara baca: {mv.USAGE_TEXT['cara_baca']} "
                    f"Batasan: {mv.USAGE_TEXT['batasan']}"
                ),
            ),
            line(
                "Memulai sesi (di terminal)",
                rx.code(DEMO_COMMAND, size="1"),
                _note("Demo memakai candle buatan, berhenti sendiri setelah 10 menit, dan tidak masuk test tracker."),
                rx.code(PAPER_COMMAND, size="1"),
                _note("Paper memakai data pasar Binance dan dicatat sebagai 1 pengujian. Lihat docs/LIVE_ENGINE.md."),
            ),
            rx.text(
                "Chart: TradingView Lightweight Charts™, Copyright (c) 2026 TradingView, Inc. ",
                rx.link("https://www.tradingview.com/", href="https://www.tradingview.com/", is_external=True),
                size="1",
                color_scheme="gray",
            ),
            spacing="2",
            width="100%",
        ),
        width="100%",
    )


@rx.page(route="/terminal/execution", title="Numora | Paper Trading & Execution", on_load=Execution_State.on_load)
@terminal_template
def index() -> rx.Component:
    return rx.vstack(
        # Denyut satu detik: memicu pembacaan ulang folder sesi. Tidak terlihat.
        rx.box(rx.moment(interval=1000, on_change=Execution_State.tick), display="none"),
        _toolbar(),
        _watch_note(),
        rx.cond(
            S.Error != "", rx.callout(S.Error, icon="triangle-alert", color_scheme="orange", size="1", width="100%")
        ),
        _chart(),
        rx.cond(
            S.Has_View,
            rx.vstack(
                # Kisi 3 kolom: enam kartu menjadi dua baris berisi tiga, sama lebar (layar sempit: 2 lalu 1 kolom).
                rx.box(
                    _session_card(),
                    _account_card(),
                    _risk_card(),
                    _settings_card(),
                    _indicator_card(),
                    _flow_card(),
                    display="grid",
                    grid_template_columns=rx.breakpoints(
                        initial="minmax(0, 1fr)", sm="repeat(2, minmax(0, 1fr))", lg="repeat(3, minmax(0, 1fr))"
                    ),
                    gap="12px",
                    width="100%",
                ),
                _tables(),
                spacing="3",
                width="100%",
            ),
        ),
        _usage(),
        spacing="3",
        width="100%",
        padding="4px 16px 32px 0",
    )
