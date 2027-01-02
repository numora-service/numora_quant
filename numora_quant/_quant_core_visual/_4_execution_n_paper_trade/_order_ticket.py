"""Panel tiket order manual di halaman Execution: kirim Long/Short sendiri, seperti panel order Binance.

Tiga kartu: Tiket order (isian, stop loss/take profit, tinjau, kirim), Posisi & saldo (dibaca dari bursa, stop
loss/take profit posisi, tutup posisi, tombol KILL), dan Order (order terbuka, SL / TP, riwayat tiket). Aturan dan
teks penjelasnya dari `manual_orders`.
"""

import reflex as rx

from numora_quant._quant_core_calculation._4_execution_n_paper_trade import manual_orders as mo

from ._order_states import KIND_LABELS, ORDER_TABS, UNIT_LABELS, Order_Ticket_State

T = Order_Ticket_State
BORDER = "1px solid rgba(255,255,255,0.12)"
REAL_WARNING = (
    "AKUN ASLI: order dari panel ini memakai uang sungguhan dan langsung masuk pasar. Tidak ada strategi Numora "
    "yang sudah layak, jadi order di sini sepenuhnya keputusanmu sendiri."
)


def _note(text) -> rx.Component:
    return rx.text(text, size="1", color_scheme="gray")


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
        background="rgba(19, 23, 34, 0.82)",
        border=BORDER,
        border_radius="10px",
    )


def _row(label: str, value, hint: str = "") -> rx.Component:
    return rx.flex(
        rx.text(label, size="1", color_scheme="gray", title=hint, flex_shrink="0"),
        rx.text(value, size="1", weight="medium", text_align="right", style={"overflow_wrap": "anywhere"}),
        justify="between",
        spacing="3",
        width="100%",
    )


def _line(label: str, control: rx.Component, hint: str = "") -> rx.Component:
    return rx.flex(
        rx.text(label, size="1", color_scheme="gray", title=hint, flex_shrink="0"),
        control,
        justify="between",
        align="center",
        spacing="3",
        width="100%",
        title=hint,
    )


def _input(label: str, name: str, placeholder: str, hint: str, width: str = "120px") -> rx.Component:
    return _line(
        label,
        rx.input(
            value=getattr(T, name),
            placeholder=placeholder,
            aria_label=label,
            size="1",
            width=width,
            disabled=T.Busy,
            on_change=lambda v: Order_Ticket_State.set_field(name, v),
        ),
        hint,
    )


def _switch(label: str, name: str, hint: str) -> rx.Component:
    return _line(
        label,
        rx.switch(
            checked=getattr(T, name),
            size="1",
            aria_label=label,
            disabled=T.Busy,
            on_change=lambda v: Order_Ticket_State.set_flag(name, v),
        ),
        hint,
    )


def _account_button(account: str) -> rx.Component:
    real = account == mo.ACCOUNT_REAL
    return rx.button(
        mo.ACCOUNT_LABELS[account],
        size="1",
        variant=rx.cond(T.Account == account, "solid", "soft"),
        color_scheme="red" if real else "gray",
        disabled=T.Busy,
        on_click=Order_Ticket_State.set_account(account),
    )


GUARD_NOTE = (
    "Kegunaan: stop loss membatasi rugi, take profit mengunci untung. Keduanya order bersyarat di Binance yang menutup "
    "SELURUH posisi simbol ini saat harga terakhir menyentuh pemicu, walau Numora atau komputer mati. Batasan: "
    "penutupannya order market, jadi harga isi bisa meleset dari pemicu saat pasar bergerak cepat."
)


def _ticket_card() -> rx.Component:
    is_limit = T.Kind == "Limit"
    can_guard = (T.Kind == "Market") & ~T.Reduce_Only
    return _card(
        "Tiket order",
        "send",
        _section("Akun tujuan"),
        rx.flex(
            _account_button(mo.ACCOUNT_DEMO),
            rx.cond(T.Real_Enabled, _account_button(mo.ACCOUNT_REAL)),
            spacing="2",
            wrap="wrap",
        ),
        rx.cond(
            T.Account == mo.ACCOUNT_REAL,
            rx.callout(REAL_WARNING, icon="triangle-alert", color_scheme="red", size="1", width="100%"),
        ),
        rx.cond(T.Account_Ready, _note(T.Account_Note), rx.text(T.Account_Note, size="1", color_scheme="orange")),
        rx.cond(T.Real_Hint != "", _note(T.Real_Hint)),
        _section("Order"),
        _input("Simbol", "Symbol", "BTCUSDT", "Simbol futures USD-M; bawaan mengikuti sesi yang sedang dibuka."),
        _line(
            "Jenis",
            rx.segmented_control.root(
                *[rx.segmented_control.item(name, value=name) for name in KIND_LABELS],
                value=T.Kind,
                size="1",
                on_change=Order_Ticket_State.set_kind,
            ),
            "Market: langsung terisi di harga pasar. Limit: menunggu di harga yang kamu tentukan.",
        ),
        rx.cond(
            is_limit,
            rx.fragment(
                _input(
                    "Harga limit",
                    "Price",
                    "harga",
                    "Dibulatkan ke kelipatan harga bursa (Long ke bawah, Short ke atas).",
                ),
                _switch(
                    "Post only",
                    "Post_Only",
                    "Order hanya boleh menunggu di buku order (biaya maker). Bila akan langsung terisi, bursa "
                    "membatalkannya.",
                ),
            ),
        ),
        _line(
            "Satuan ukuran",
            rx.segmented_control.root(
                *[rx.segmented_control.item(name, value=name) for name in UNIT_LABELS],
                value=T.Unit,
                size="1",
                on_change=Order_Ticket_State.set_unit,
            ),
            "Koin: jumlah aset dasar (mis. 0.002 BTC). USDT: nilai order, diubah ke jumlah koin lalu dibulatkan ke "
            "bawah.",
        ),
        _input("Ukuran", "Size", "0.002", "Pakai titik untuk desimal, tanpa pemisah ribuan."),
        _switch(
            "Reduce only",
            "Reduce_Only",
            "Order hanya boleh mengurangi posisi yang ada, tidak bisa membuka posisi baru atau membalik arah.",
        ),
        _section("Stop loss & take profit"),
        rx.cond(
            can_guard,
            rx.fragment(
                _input(
                    "Stop loss (harga)",
                    "Stop_Price",
                    "kosong = tanpa",
                    "Long: di bawah harga sekarang. Short: di atas harga sekarang. Kosongkan bila tidak dipakai.",
                ),
                _input(
                    "Take profit (harga)",
                    "Take_Price",
                    "kosong = tanpa",
                    "Long: di atas harga sekarang. Short: di bawah harga sekarang. Kosongkan bila tidak dipakai.",
                ),
                _note("Dipasang otomatis setelah order market terisi, dan menutup seluruh posisi saat terpicu."),
            ),
            _note(
                "Untuk order Limit atau reduce only, pasang stop loss dan take profit dari kartu Posisi setelah "
                "posisinya ada."
            ),
        ),
        _section("Pagar"),
        _input(
            "Batas nilai per order (USDT)",
            "Max_Notional",
            "500",
            "Pagar salah ketik: order pembuka dengan nilai di atas angka ini ditolak sebelum dikirim. Bawaan dari "
            f"{mo.ENV_MAX_NOTIONAL} atau 500.",
            width="90px",
        ),
        rx.flex(
            rx.button(
                "Tinjau Long",
                size="2",
                color_scheme="green",
                flex="1",
                disabled=T.Busy | ~T.Account_Ready,
                on_click=Order_Ticket_State.review("BUY"),
            ),
            rx.button(
                "Tinjau Short",
                size="2",
                color_scheme="red",
                flex="1",
                disabled=T.Busy | ~T.Account_Ready,
                on_click=Order_Ticket_State.review("SELL"),
            ),
            spacing="2",
            width="100%",
        ),
        rx.cond(T.Busy, _note(T.Busy_Text)),
        rx.cond(T.Error != "", rx.callout(T.Error, icon="triangle-alert", color_scheme="orange", size="1")),
        rx.cond(
            T.Has_Review,
            rx.vstack(
                _section("Tinjau sebelum kirim"),
                _row("Akun", T.Review["account"]),
                rx.text(T.Review["summary"], size="2", weight="bold"),
                rx.foreach(T.Review_Notes, _note),
                _row("Nomor order", T.Review["client_id"], "Dipakai menanyakan nasib order ke bursa."),
                rx.flex(
                    rx.button(
                        rx.cond(T.Review["real"] == "1", "Kirim order ke AKUN ASLI", "Kirim order ke Demo Trading"),
                        size="2",
                        color_scheme=rx.cond(T.Review["side"] == "BUY", "green", "red"),
                        flex="1",
                        disabled=T.Busy,
                        on_click=Order_Ticket_State.send,
                    ),
                    rx.button(
                        "Batal",
                        size="2",
                        variant="soft",
                        color_scheme="gray",
                        disabled=T.Busy,
                        on_click=Order_Ticket_State.drop_review,
                    ),
                    spacing="2",
                    width="100%",
                ),
                _note(
                    f"Tinjauan berlaku {mo.REVIEW_TTL_S:.0f} detik. Mengubah isian apa pun membatalkan tinjauan. Order "
                    "dikirim satu kali dan tidak pernah diulang otomatis."
                ),
                spacing="2",
                width="100%",
                align="stretch",
            ),
        ),
        rx.cond(
            T.Result_Text != "",
            rx.callout(
                T.Result_Text,
                icon="info",
                color_scheme=rx.match(
                    T.Result_State, ("sent", "green"), ("unknown", "red"), ("partial", "red"), "orange"
                ),
                size="1",
                width="100%",
            ),
        ),
    )


def _position_card() -> rx.Component:
    s = T.Summary
    return _card(
        "Posisi & saldo",
        "wallet",
        rx.flex(
            rx.button(
                rx.icon("refresh-cw", size=12),
                "Muat ulang",
                size="1",
                variant="soft",
                disabled=T.Busy | ~T.Account_Ready,
                on_click=Order_Ticket_State.refresh,
            ),
            rx.cond(T.Read_At != "", _note("Dibaca " + T.Read_At + " WITA")),
            align="center",
            spacing="2",
            wrap="wrap",
        ),
        rx.cond(T.Read_Error != "", rx.callout(T.Read_Error, icon="triangle-alert", color_scheme="orange", size="1")),
        rx.cond(
            T.Read_At != "",
            rx.fragment(
                _section("Posisi " + T.Symbol),
                _row("Posisi", s["position"]),
                _row("Harga masuk", s["entry"]),
                _row("Mark price", s["mark"]),
                _row("Nilai posisi", s["notional"]),
                _row("Belum direalisasi", s["unrealized"], "Angka dari bursa; belum termasuk biaya keluar."),
                _row("Harga likuidasi", s["liquidation"]),
                _row("Stop loss", s["stop"], "Pemicu stop loss yang sedang terpasang di bursa."),
                _row("Take profit", s["take"], "Pemicu take profit yang sedang terpasang di bursa."),
                rx.cond(
                    s["stale_stops"] == "1",
                    rx.callout(
                        "Tidak ada posisi, tetapi masih ada stop loss/take profit terbuka. Order itu akan menutup "
                        "posisi berikutnya begitu harganya tersentuh. Batalkan di tab SL / TP bila tidak disengaja.",
                        icon="triangle-alert",
                        color_scheme="orange",
                        size="1",
                    ),
                ),
                rx.cond(
                    s["has_position"] == "1",
                    rx.fragment(
                        _section("Stop loss & take profit posisi"),
                        _input(
                            "Stop loss (harga)",
                            "Pos_Stop",
                            "kosong = tidak diubah",
                            "Mengganti stop loss yang ada. Long: di bawah harga sekarang. Short: di atas.",
                        ),
                        _input(
                            "Take profit (harga)",
                            "Pos_Take",
                            "kosong = tidak diubah",
                            "Mengganti take profit yang ada. Long: di atas harga sekarang. Short: di bawah.",
                        ),
                        rx.button(
                            "Pasang / ganti SL & TP",
                            size="1",
                            variant="soft",
                            disabled=T.Busy,
                            on_click=Order_Ticket_State.protect,
                        ),
                        _note(GUARD_NOTE),
                    ),
                ),
                _section("Akun"),
                _row("Saldo bisa dipakai", s["balance"]),
                _row("Mode posisi", s["mode"]),
                rx.cond(
                    s["has_position"] == "1",
                    rx.cond(
                        T.Confirm_Close,
                        rx.flex(
                            rx.button(
                                "Ya, tutup seluruh posisi (market)",
                                size="1",
                                color_scheme="orange",
                                disabled=T.Busy,
                                on_click=Order_Ticket_State.close_all,
                            ),
                            rx.button(
                                "Batal",
                                size="1",
                                variant="soft",
                                color_scheme="gray",
                                disabled=T.Busy,
                                on_click=Order_Ticket_State.ask_close,
                            ),
                            spacing="2",
                            wrap="wrap",
                        ),
                        rx.button(
                            "Tutup posisi (market)",
                            size="1",
                            variant="soft",
                            color_scheme="orange",
                            disabled=T.Busy,
                            on_click=Order_Ticket_State.ask_close,
                        ),
                    ),
                ),
            ),
            _note("Klik Muat ulang untuk membaca posisi, saldo, dan order terbuka dari bursa."),
        ),
        _section("Tombol darurat"),
        rx.button(
            rx.cond(T.Kill, "Hapus file KILL (izinkan order lagi)", "Buat file KILL (tahan order pembuka)"),
            size="1",
            variant="soft",
            color_scheme="orange",
            on_click=Order_Ticket_State.toggle_kill,
        ),
        _note(
            "Selama file KILL ada, tiket ini menolak order pembuka posisi. Order reduce only, tutup posisi, dan "
            "batalkan order tetap bisa. Posisi yang terbuka TIDAK ditutup otomatis."
        ),
    )


def _orders_table() -> rx.Component:
    def line(row) -> rx.Component:
        return rx.table.row(
            rx.table.cell(row["time"]),
            rx.table.cell(row["side"]),
            rx.table.cell(row["kind"]),
            rx.table.cell(row["price"]),
            rx.table.cell(row["quantity"]),
            rx.table.cell(row["filled"]),
            rx.table.cell(
                rx.button(
                    "Batalkan",
                    size="1",
                    variant="soft",
                    color_scheme="orange",
                    disabled=T.Busy,
                    on_click=Order_Ticket_State.cancel(row["id"]),
                )
            ),
        )

    headers = ["Waktu (WITA)", "Sisi", "Jenis", "Harga", "Ukuran", "Terisi", ""]
    return rx.cond(
        T.Orders.length() > 0,
        rx.box(
            rx.table.root(
                rx.table.header(rx.table.row(*[rx.table.column_header_cell(text) for text in headers])),
                rx.table.body(rx.foreach(T.Orders, line)),
                size="1",
                variant="surface",
                width="100%",
            ),
            max_height="320px",
            overflow="auto",
            width="100%",
        ),
        _note("Tidak ada order terbuka untuk simbol ini (atau belum dimuat)."),
    )


def _stops_table() -> rx.Component:
    def line(row) -> rx.Component:
        return rx.table.row(
            rx.table.cell(row["time"]),
            rx.table.cell(row["kind"]),
            rx.table.cell(row["side"]),
            rx.table.cell(row["trigger"]),
            rx.table.cell(row["scope"]),
            rx.table.cell(
                rx.button(
                    "Batalkan",
                    size="1",
                    variant="soft",
                    color_scheme="orange",
                    disabled=T.Busy,
                    on_click=Order_Ticket_State.cancel_stop(row["id"]),
                )
            ),
        )

    headers = ["Waktu (WITA)", "Jenis", "Arah", "Pemicu", "Ukuran", ""]
    return rx.cond(
        T.Stops.length() > 0,
        rx.vstack(
            rx.box(
                rx.table.root(
                    rx.table.header(rx.table.row(*[rx.table.column_header_cell(text) for text in headers])),
                    rx.table.body(rx.foreach(T.Stops, line)),
                    size="1",
                    variant="surface",
                    width="100%",
                ),
                max_height="320px",
                overflow="auto",
                width="100%",
            ),
            rx.button(
                "Batalkan semua SL / TP",
                size="1",
                variant="soft",
                color_scheme="orange",
                disabled=T.Busy,
                on_click=Order_Ticket_State.cancel_stops,
            ),
            spacing="2",
            width="100%",
            align="start",
        ),
        _note("Tidak ada stop loss atau take profit terbuka untuk simbol ini (atau belum dimuat)."),
    )


def _events_table() -> rx.Component:
    def line(row) -> rx.Component:
        return rx.table.row(rx.table.cell(row["time"]), rx.table.cell(row["event"]), rx.table.cell(row["detail"]))

    headers = ["Waktu (WITA)", "Kejadian", "Rincian"]
    return rx.cond(
        T.Events.length() > 0,
        rx.box(
            rx.table.root(
                rx.table.header(rx.table.row(*[rx.table.column_header_cell(text) for text in headers])),
                rx.table.body(rx.foreach(T.Events, line)),
                size="1",
                variant="surface",
                width="100%",
            ),
            max_height="320px",
            overflow="auto",
            width="100%",
        ),
        _note("Belum ada order dari tiket ini untuk akun yang dipilih."),
    )


def _orders_card() -> rx.Component:
    return _card(
        "Order",
        "list",
        rx.segmented_control.root(
            *[rx.segmented_control.item(name, value=name) for name in ORDER_TABS],
            value=T.Tab,
            size="1",
            on_change=Order_Ticket_State.set_tab,
        ),
        rx.match(
            T.Tab,
            (
                ORDER_TABS[0],
                rx.fragment(
                    _note("Order limit yang masih menunggu di bursa. Daftar ini berubah setelah Muat ulang."),
                    _orders_table(),
                ),
            ),
            (
                ORDER_TABS[1],
                rx.fragment(
                    _note(
                        "Cara baca: stop loss dan take profit yang menunggu di bursa. Bila salah satu terpicu, "
                        "pasangannya bisa masih tertinggal: klik Muat ulang lalu batalkan sisanya."
                    ),
                    _stops_table(),
                ),
            ),
            rx.fragment(
                _note(
                    "Cara baca: tiap order ditulis dua kali, niatnya sebelum dikirim lalu jawaban bursa. Niat tanpa "
                    "jawaban berarti nasibnya tidak jelas: periksa di Binance."
                ),
                _events_table(),
            ),
        ),
    )


def order_ticket() -> rx.Component:
    """Panel tiket order manual: tombol pembuka dan tiga kartu."""
    return rx.vstack(
        rx.flex(
            rx.button(
                rx.icon("send", size=14),
                rx.cond(T.Open, "Tutup tiket order", "Tiket order manual"),
                size="1",
                variant=rx.cond(T.Open, "solid", "soft"),
                on_click=Order_Ticket_State.toggle_open,
            ),
            rx.cond(T.Open & (T.Account == mo.ACCOUNT_REAL), rx.badge("AKUN ASLI", color_scheme="red", radius="full")),
            rx.cond(T.Open & T.Kill, rx.badge("KILL tiket aktif", color_scheme="orange", radius="full")),
            align="center",
            spacing="2",
            wrap="wrap",
        ),
        rx.cond(
            T.Open,
            rx.vstack(
                _note(mo.USAGE_NOTE),
                rx.box(
                    _ticket_card(),
                    _position_card(),
                    _orders_card(),
                    display="grid",
                    grid_template_columns=rx.breakpoints(
                        initial="minmax(0, 1fr)", sm="repeat(2, minmax(0, 1fr))", lg="repeat(3, minmax(0, 1fr))"
                    ),
                    gap="12px",
                    width="100%",
                    align_items="start",
                ),
                spacing="2",
                width="100%",
            ),
        ),
        spacing="2",
        width="100%",
    )
