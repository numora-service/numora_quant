"""Panel Setting chart Simulasi: dock kaca enam kartu, tata letaknya menyalin panel setting chart di tab Research.

Kartunya sama dengan Research: Footprint, TPO, Volume Profile, Volume Delta, CVD, Umum. Empat kartu pertama mengatur
profil session (indikator `session` di `chart_indicators.py`); kartu CVD memasang candle CVD; kartu Umum berisi garis
level, garis open session, simpan setting profil (di browser, seperti Research), dan setting indikator BERNAMA.

Hanya pilihan yang benar-benar digambar chart Simulasi yang ditampilkan. Pilihan Research yang belum ada di sini
(garis developing, zona imbalance di chart, warna kustom, footprint dari aggTrades) ditulis di kartu Umum sebagai
"belum tersedia", supaya tidak ada saklar yang tidak berbuat apa-apa.

Mengubah setting di sini hanya mengubah gambar: trade arsip tidak berubah dan ini bukan pengujian.
"""

import reflex as rx

from numora_quant._quant_core_calculation._2_strategy import chart_indicators as ci
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.chart_settings_panel import (
    _DOCK_STYLE,
)

from ._parts import BORDER, PANEL, _note, _section
from ._sim_states import Sim_State

S = Sim_State
_SPECS = {spec.key: spec for spec in ci.get("session").params}
NOT_YET = (
    "Belum tersedia di chart Simulasi (ada di tab Research): bentuk kotak TPO, warna dan gaya garis kustom, serta "
    "zona imbalance per segment."
)
_SIDES = (
    "Bull dan Bear = pembeli agresif dan penjual agresif bila berkas transaksi (aggTrades) tanggal itu ada dan "
    "saklar Data transaksi (kartu Umum) nyala; selain itu arah candle 1 menit. Legenda menulis sumber yang dipakai."
)


def settings_bar() -> rx.Component:
    """Tombol pembuka dock dan lencana bagian yang sedang tampil (seperti `settings_bar` di tab Research)."""
    return rx.flex(
        rx.button(
            rx.icon("settings-2", size=13),
            "Indikator profil",
            size="1",
            variant=rx.cond(S.Dock_Open, "solid", "surface"),
            title="Indikator profil: Footprint, TPO, Volume Profile, Delta, CVD, dan simpanan bernama",
            on_click=S.toggle_dock,
        ),
        rx.foreach(S.Badges, lambda text: rx.badge(text, color_scheme="green", variant="soft", size="1")),
        align="center",
        spacing="2",
        wrap="wrap",
    )


def _line(text: str, control: rx.Component, hint: str = "", title: str = "") -> rx.Component:
    return rx.flex(
        rx.vstack(
            rx.text(text, size="2", weight="medium"),
            rx.text(hint, size="1", color_scheme="gray") if hint else rx.fragment(),
            spacing="0",
            min_width="0",
        ),
        control,
        justify="between",
        align="center",
        width="100%",
        spacing="3",
        title=title,
    )


def _switch(text: str, key: str, hint: str = "") -> rx.Component:
    """Saklar satu pilihan profil session. Berlaku seketika."""
    return _line(
        text,
        rx.switch(
            checked=S.Profile[key] == "1",
            size="1",
            aria_label=f"{text} ({_SPECS[key].label})",
            on_change=lambda v: S.set_profile_switch(key, v),
        ),
        hint,
        _SPECS[key].hint,
    )


def _choice(text: str, key: str, labels: tuple[str, str], hint: str = "") -> rx.Component:
    """Pilihan dua keadaan untuk satu saklar profil session: `labels` = (teks saat mati, teks saat nyala)."""
    return _line(
        text,
        rx.segmented_control.root(
            *[rx.segmented_control.item(name, value=name) for name in labels],
            value=rx.cond(S.Profile[key] == "1", labels[1], labels[0]),
            size="1",
            on_change=lambda v: S.set_profile_choice(key, v),
        ),
        hint,
        _SPECS[key].hint,
    )


def _number(text: str, key: str, hint: str = "") -> rx.Component:
    """Angka bebas, diterapkan saat kotaknya ditinggalkan. `key` kotak memuat nilainya supaya ikut berganti."""
    return _line(
        text,
        rx.input(
            default_value=S.Profile[key],
            key=key + "_" + S.Profile[key] + "_" + S.Profile_Rev.to_string(),
            aria_label=_SPECS[key].label,
            size="1",
            width="84px",
            on_blur=lambda v: S.set_profile_number(key, v),
        ),
        hint,
        _SPECS[key].hint,
    )


def _drill_number(text: str, name: str, value, hint: str = "") -> rx.Component:
    """Timeframe panel per jam atau per menit: angka bebas, diterapkan saat kotaknya ditinggalkan."""
    return _line(
        text,
        rx.input(
            default_value=value,
            key="drill_" + name + "_" + value + "_" + S.Profile_Rev.to_string(),
            aria_label=f"Timeframe panel {text}",
            size="1",
            width="84px",
            on_blur=lambda v: S.set_drill_tf(name, v),
        ),
        hint,
    )


def _plain_switch(text: str, checked, on_change, hint: str = "") -> rx.Component:
    return _line(text, rx.switch(checked=checked, size="1", aria_label=text, on_change=on_change), hint)


def _card(title: str, icon: str, *children: rx.Component) -> rx.Component:
    """Satu kartu dock; isinya menggulir sendiri (ukuran dan warna sama dengan kartu panel setting Research)."""
    return rx.box(
        rx.flex(
            rx.icon(icon, size=14),
            rx.text(title, size="2", weight="bold"),
            align="center",
            spacing="2",
            padding="8px 10px",
            border_bottom=BORDER,
            flex_shrink="0",
        ),
        rx.box(
            rx.vstack(*children, spacing="2", width="100%", align="stretch"),
            flex="1",
            min_height="0",
            overflow_y="auto",
            padding="8px 12px 12px 10px",
            overscroll_behavior="contain",
        ),
        display="flex",
        flex_direction="column",
        height="100%",
        flex="1 0 214px",
        max_width="340px",
        background=PANEL,
        border=BORDER,
        border_radius="10px",
    )


def _set_chip(name) -> rx.Component:
    return rx.flex(
        rx.button(name, size="1", variant="soft", title="Muat setting ini", on_click=S.load_set(name)),
        rx.icon_button(
            rx.icon("x", size=12),
            size="1",
            variant="ghost",
            color_scheme="gray",
            title="Hapus setting ini",
            on_click=S.delete_set(name),
        ),
        align="center",
        spacing="2",
    )


def _footprint() -> rx.Component:
    return _card(
        "Footprint",
        "columns-2",
        _section("Tampil"),
        _switch("Show Segment", "fp_segment", "Di tiap candle; perbesar chart"),
        _switch("Show Session", "fp_session", "Tabel di kanan session"),
        _section("Visual"),
        _choice("Gaya", "fp_dynamic", ci.SESSION_CHOICES["fp_dynamic"], "Segment dan session"),
        _note(ci.FP_STYLE_NOTE),
        _section("Tick per baris"),
        _number("Segment", "fp_ticks", "Baris tiap candle"),
        _number("Session", "fp_session_ticks", "Baris tabel session"),
        _section("Imbalance"),
        _number("Threshold (%)", "imb_pct", "300 = tiga kali lipat"),
        _switch("Area di chart", "imb_zone", "Zona imbalance per session"),
        _section("Cara baca"),
        _note(
            "Kiri = Bear, kanan = Bull; makin pekat makin besar; kuning = POC; tepi terang atau bintang = imbalance. "
            "Area di chart: kotak merah (Bear) atau hijau (Bull) selama baris harga itu imbalance, memakai tick "
            "Session. " + _SIDES
        ),
    )


def _tpo() -> rx.Component:
    return _card(
        "TPO",
        "layers",
        _section("Tampil"),
        _switch("Show Session", "tpo", "Di sisi kanan session"),
        _switch("Developing", "dev_tpo", "POC, VAH, VAL berjalan"),
        _switch("Median", "median", "(High - Low) / 2 + Low"),
        _switch("Developing Median", "dev_median", "Median berjalan"),
        _section("Tick per baris"),
        _number("Session", "tpo_ticks", "Boleh beda dari VP"),
        _section("Cara baca"),
        _note(
            "Berapa blok 30 menit yang menyentuh tiap baris harga. Batang terpanjang = POC (harga paling lama "
            "dikunjungi); yang lebih pekat = value area. Garis developing = garis berundak berisi nilai yang sudah "
            "terbentuk sampai tiap candle ditutup: lama datar = level bertahan, melompat = nilai pindah."
        ),
    )


def _volume() -> rx.Component:
    return _card(
        "Volume Profile",
        "bar-chart-horizontal",
        _section("Tampil"),
        _switch("Show Session", "vp", "Batang ke kanan"),
        _switch("Developing", "dev_vp", "POC, VAH, VAL berjalan"),
        _switch("Developing Bull", "dev_vp_bull", "Dari volume sisi Bull saja"),
        _switch("Developing Bear", "dev_vp_bear", "Dari volume sisi Bear saja"),
        _section("Tick per baris"),
        _number("Session", "ticks_per_row", "Dipakai juga oleh Delta"),
        _section("Cara baca"),
        _note(
            "Volume di tiap baris harga selama satu session. Kuning = POC (harga paling ramai), hijau tua = value "
            "area. Bila session menjadi terlalu banyak baris, tick diperbesar otomatis dan ditulis di legenda. Garis "
            "developing Volume Profile selalu dihitung dari candle 1 menit."
        ),
        _note(ci.DEV_SIDE_NOTE),
    )


def _delta() -> rx.Component:
    return _card(
        "Volume Delta",
        "diff",
        _section("Tampil"),
        _switch("Show Session", "delta", "Batang ke kiri"),
        _section("Tick per baris"),
        _note("Mengikuti tick Volume Profile, supaya batang delta dan volume sebaris."),
        _section("Cara baca"),
        _note(
            "Volume sisi Bull dikurangi sisi Bear di tiap baris harga. Hijau = Bull lebih besar, merah = Bear lebih "
            "besar. " + _SIDES
        ),
    )


def _cvd() -> rx.Component:
    about = ci.get("cvd")
    return _card(
        "CVD",
        "activity",
        _section("Tampil"),
        _plain_switch("Tampilkan CVD", S.Cvd_On, lambda v: S.set_cvd(v), "Candle di panel bawah"),
        _plain_switch("Reset per session", S.Cvd_Reset, lambda v: S.set_cvd_reset(v), "Nol tiap 08.00 WITA"),
        _section("Kegunaan"),
        _note(about.use),
        _section("Cara baca"),
        _note(about.read),
        _section("Batasan"),
        _note(about.limits),
    )


def _general() -> rx.Component:
    return _card(
        "Umum",
        "sliders-horizontal",
        _section("Tata letak profil"),
        _choice("Profil", "gap", ci.SESSION_CHOICES["gap"], "Di atas candle atau di ruang sendiri"),
        rx.cond(
            S.Profile["gap"] == "1",
            rx.vstack(
                _number("Lebar jarak (candle)", "gap_bars", "Per bagian; bebas 2-50, bawaan 12"),
                _choice(
                    "Volume Profile + Delta", "gap_lanes_end", ci.SESSION_CHOICES["gap_lanes_end"], "Posisi di session"
                ),
                _choice("TPO", "gap_tpo_end", ci.SESSION_CHOICES["gap_tpo_end"], "Posisi di session"),
                _choice("Footprint session", "gap_fp_end", ci.SESSION_CHOICES["gap_fp_end"], "Posisi di session"),
                spacing="2",
                width="100%",
                align="stretch",
                custom_attrs={"data-numora-gap-positions": "1"},
            ),
        ),
        _note(ci.LAYOUT_NOTE),
        _section("Level"),
        _switch("Garis POC, VAH, VAL", "levels", "Untuk VP dan TPO"),
        _number("Value area (%)", "va_percent", "Bawaan 70"),
        _switch("Garis open session", "open_line", "Putus-putus di harga buka session"),
        _note(
            "Garis open session: hijau = harga penutupan session itu di atas atau sama dengan harga bukanya (08.00 "
            "WITA), merah = di bawahnya. Untuk session terakhir di layar dipakai candle terakhir yang terlihat. "
            "Hanya penanda, bukan sinyal yang teruji."
        ),
        _section("Sumber volume"),
        _switch("Data transaksi", "trades", "aggTrades, bila berkasnya ada"),
        _section("Panel per jam dan per menit"),
        _drill_number("Per jam (menit)", "hour", S.Hour_TF_Text, "Bebas 1-1440; bawaan 60"),
        _drill_number("Per menit (menit)", "minute", S.Minute_TF_Text, "Bebas 1-1440; bawaan 1"),
        _note("Timeframe dua panel di bawah chart utama. Semua setting profil di dock ini berlaku juga di sana."),
        _section("Simpan setting profil"),
        _plain_switch("Simpan otomatis", S.Auto_Save == "True", lambda v: S.set_auto_save(v)),
        rx.flex(
            rx.button(rx.icon("save", size=14), "Simpan", size="1", variant="soft", on_click=S.save_profile),
            rx.button(
                rx.icon("rotate-ccw", size=14),
                "Reset",
                size="1",
                variant="outline",
                color_scheme="gray",
                on_click=S.reset_profile,
            ),
            spacing="2",
        ),
        rx.cond(S.Profile_Notice != "", rx.text(S.Profile_Notice, size="1", color_scheme="green")),
        _note("Disimpan di browser ini, seperti setting chart di tab Research."),
        _section("Setting indikator bernama"),
        rx.flex(
            rx.input(
                value=S.Set_Name,
                placeholder="Nama setting",
                aria_label="Nama setting indikator",
                size="1",
                width="100%",
                on_change=lambda v: S.set_set_name(v),
            ),
            rx.button(rx.icon("save", size=13), "Simpan", size="1", on_click=S.save_set, flex_shrink="0"),
            spacing="2",
            width="100%",
        ),
        rx.cond(
            S.Sets.length() > 0,
            rx.flex(rx.foreach(S.Sets, _set_chip), wrap="wrap", spacing="2", width="100%"),
            _note("Belum ada setting tersimpan."),
        ),
        rx.cond(S.Set_Notice != "", rx.text(S.Set_Notice, size="1", color_scheme="green")),
        rx.cond(S.Set_Error != "", rx.text(S.Set_Error, size="1", color_scheme="orange")),
        _note(
            "Menyimpan indikator yang sedang terpasang beserta angkanya (mis. EMA 20, RSI 14, CVD). Klik namanya "
            "untuk memuat lagi. Profil (TPO, Volume Profile, Delta, Footprint) dan garis strategi tidak ikut: profil "
            "diatur di kartu sebelah dan disimpan lewat tombol Simpan di atas."
        ),
        _section("Catatan"),
        _note("Angka diterapkan saat kotaknya ditinggalkan (Tab atau klik di luar)."),
        _note(NOT_YET),
    )


def settings_dock() -> rx.Component:
    """Dock kaca di tepi bawah layar. Hanya dirender saat terbuka."""
    return rx.cond(
        S.Dock_Open,
        rx.box(
            rx.flex(
                rx.text("Indikator profil chart simulasi", size="3", weight="bold"),
                rx.text("profil session, CVD, dan simpanan bernama", size="1", color_scheme="gray"),
                rx.spacer(),
                rx.cond(S.Profile_Error != "", rx.text(S.Profile_Error, size="1", color_scheme="orange")),
                rx.cond(S.Profile_Notice != "", rx.text(S.Profile_Notice, size="1", color_scheme="green")),
                rx.button(
                    rx.icon("save", size=13),
                    "Simpan",
                    size="1",
                    variant="soft",
                    title="Simpan setting profil di browser (sama dengan tombol Simpan di kartu Umum). Simpan "
                    "otomatis, Reset, dan simpanan bernama ada di kartu Umum.",
                    on_click=S.save_profile,
                ),
                rx.icon_button(
                    rx.icon("x", size=14), size="1", variant="ghost", title="Tutup setting", on_click=S.toggle_dock
                ),
                align="center",
                spacing="2",
                width="100%",
                flex_shrink="0",
            ),
            rx.flex(
                _footprint(),
                _tpo(),
                _volume(),
                _delta(),
                _cvd(),
                _general(),
                direction="row",
                gap="8px",
                flex="1",
                min_height="0",
                width="100%",
                overflow_x="auto",
                overflow_y="hidden",
                align="stretch",
            ),
            id="numora-sim-settings-dock",
            **_DOCK_STYLE,
        ),
    )
