"""Panel setting chart: dock kaca horizontal, satu kolom per indikator, tiap kolom scroll sendiri.

State diterima sebagai argumen (menghindari import melingkar dengan research_chart_opt).
"""
import reflex as rx

_DASHES = ["solid", "dot", "dash", "longdash", "dashdot", "longdashdot"]
_TITLES = {"Day": "chart hari", "Hr": "chart per jam", "Mn": "chart per menit"}

# Efek kaca senada dengan drawer kalender (dict sendiri, style kalender tidak disentuh)
_DOCK_STYLE = dict(
    position="fixed", bottom="12px", left="50%", transform="translateX(-50%)",
    width="min(97vw, 1500px)", height="min(470px, 72vh)", z_index="200",
    display="flex", flex_direction="column", gap="8px", padding="10px",
    border_radius="15px", background="rgba(255, 255, 255, 0.1)", backdrop_filter="blur(8px)",
    border="1px solid rgba(255, 255, 255, 0.3)", box_shadow="0 4px 30px rgba(0, 0, 0, 0.35)",
)


def settings_bar(State, prefix: str, label: str = "") -> rx.Component:
    """Tombol pembuka panel + badge indikator yang aktif."""
    def badge(text: str, opt: str) -> rx.Component:
        return rx.cond(getattr(State, f"{prefix}_{opt}"),
                       rx.badge(text, color_scheme="green", variant="soft", size="1"), rx.fragment())

    return rx.flex(
        rx.button(
            rx.icon("settings-2", size=14), f"Indikator profil {label}" if label else "Indikator profil",
            size="2", variant=rx.cond(State.Settings_Open == prefix, "solid", "surface"),
            on_click=State.toggle_Settings(prefix),
        ),
        badge("Footprint", "Sub_Footprint" if prefix == "Day" else "Show_Footprint"),
        badge("TPO", "Show_TPO"), badge("VP", "Show_VP"), badge("Delta", "Show_Delta"), badge("CVD", "Show_CVD"),
        badge("Sess TPO", "Sub_TPO"), badge("Sess VP", "Sub_VP"), badge("Sess Delta", "Sub_Delta"),
        spacing="2", padding="10px", wrap="wrap", align="center",
    )


def _panel(State, prefix: str) -> rx.Component:
    def get(opt: str):
        return getattr(State, f"{prefix}_{opt}")

    def row(text: str, control, hint: str = "") -> rx.Component:
        return rx.flex(
            rx.vstack(
                rx.text(text, size="2", weight="medium"),
                rx.text(hint, size="1", color_scheme="gray") if hint else rx.fragment(),
                spacing="0",
            ),
            control,
            justify="between", align="center", width="100%", gap="3",
        )

    def switch(text: str, opt: str, hint: str = "") -> rx.Component:
        return row(text, rx.switch(checked=get(opt), size="1",
                                   on_change=lambda v: State.set_Opt_Bool(f"{prefix}_{opt}", v)), hint)

    def session_switch(opt: str) -> rx.Component:
        return row("Show Session", rx.switch(checked=get(opt), size="1",
                                             on_change=lambda v: State.set_Session_Show(f"{prefix}_{opt}", v)),
                   "Panel kanan")

    def number(text: str, opt: str, lo: int = 1, hi: int = 100000, hint: str = "") -> rx.Component:
        return row(text, rx.input(
            default_value=get(opt).to_string(), key=f"{prefix}_{opt}_" + get(opt).to_string(),
            type="number", min=str(lo), max=str(hi), size="1", width="84px",
            on_blur=lambda v: State.set_Opt_Int(f"{prefix}_{opt}", v),
        ), hint)

    def segmented(text: str, opt: str, items: list) -> rx.Component:
        return rx.vstack(
            rx.text(text, size="1", color_scheme="gray"),
            rx.segmented_control.root(
                *[rx.segmented_control.item(t, value=v) for t, v in items],
                value=get(opt), size="1", width="100%",
                on_change=lambda v: State.set_Opt(f"{prefix}_{opt}", v),
            ),
            spacing="1", width="100%",
        )

    def color_input(opt: str) -> rx.Component:
        return rx.el.input(
            type="color", value=get(opt),
            on_change=lambda v: State.set_Opt_Color(f"{prefix}_{opt}", v),
            style={"width": "30px", "height": "22px", "padding": "0", "border": "none", "background": "none", "cursor": "pointer"},
        )

    def native_select(opt: str, choices: list, handler) -> rx.Component:
        # select bawaan browser: daftar pilihannya tidak tertutup dock
        return rx.el.select(
            *[rx.el.option(c, value=c) for c in choices],
            value=get(opt).to_string() if handler is State.set_Opt_Float else get(opt),
            on_change=lambda v: handler(f"{prefix}_{opt}", v),
            style={"background": "#1c2030", "color": "#e5e7eb", "border": "1px solid rgba(255,255,255,0.2)",
                   "borderRadius": "4px", "fontSize": "12px", "padding": "1px 2px", "minWidth": "0"},
        )

    def line_style(flag: str, pre: str) -> list:
        def line(kind: str) -> rx.Component:
            return rx.flex(
                rx.text(kind, size="1", width="28px"),
                color_input(f"{pre}{kind}_Color"),
                native_select(f"{pre}{kind}_Opacity", ["0.2", "0.4", "0.6", "0.8", "1"], State.set_Opt_Float),
                native_select(f"{pre}{kind}_Width", ["1", "1.5", "2", "3", "4"], State.set_Opt_Float),
                native_select(f"{pre}{kind}_Dash", _DASHES, State.set_Opt),
                align="center", gap="2", width="100%",
            )
        return [
            switch("Garis kustom", flag, "Warna, opacity, tebal, bentuk"),
            rx.cond(get(flag), rx.vstack(line("POC"), line("VAH"), line("VAL"), spacing="2", width="100%"), rx.fragment()),
        ]

    def colors(flag: str, *pairs) -> list:
        return [
            switch("Warna kustom", flag),
            rx.cond(get(flag), rx.vstack(*[row(t, color_input(o)) for t, o in pairs], spacing="2", width="100%"), rx.fragment()),
        ]

    def section(title: str) -> rx.Component:
        return rx.flex(
            rx.text(title, size="1", weight="bold", color_scheme="green"),
            rx.box(height="1px", flex="1", background="rgba(255,255,255,0.15)"),
            align="center", gap="2", width="100%", padding_top="4px",
        )

    def card(title: str, icon: str, *children) -> rx.Component:
        return rx.box(
            rx.flex(rx.icon(icon, size=14), rx.text(title, size="2", weight="bold"), align="center", gap="2",
                    padding="8px 10px", border_bottom="1px solid rgba(255,255,255,0.12)", flex_shrink="0"),
            rx.box(
                rx.vstack(*children, spacing="2", width="100%", align="stretch"),
                flex="1", min_height="0", overflow_y="auto", padding="8px 12px 12px 10px",
                overscroll_behavior="contain",
            ),
            display="flex", flex_direction="column", height="100%", flex="1 0 214px", max_width="340px",
            background="rgba(19, 23, 34, 0.82)", border="1px solid rgba(255,255,255,0.12)", border_radius="10px",
        )

    def candle_rows(pre: str = "Candle", body: str = "{side}_Body", choices=("0", "0.2", "0.4", "0.6", "0.8", "1")) -> list:
        head = rx.flex(rx.spacer(), rx.text("Naik", size="1", width="34px", white_space="nowrap"), rx.text("Turun", size="1", width="34px", white_space="nowrap"),
                       rx.text("Opacity", size="1", width="52px"), gap="2", width="100%", align="center")
        return [head] + [
            rx.flex(
                rx.text(part, size="2", weight="medium"), rx.spacer(),
                *[color_input(f"{pre}_" + (body.format(side=side) if part == "Body" else f"{side}_{part}"))
                  for side in ("Up", "Down")],
                rx.box(native_select(f"{pre}_{part}_Opacity", list(choices), State.set_Opt_Float), width="52px"),
                align="center", gap="2", width="100%",
            )
            for part in ("Body", "Border", "Wick")
        ]

    drill = prefix in ("Hr", "Mn")

    footprint = card(
        "Footprint", "columns-2",
        section("Tampil"),
        switch("Show Segment", "Show_Footprint", "Di tiap candle") if drill else
        rx.text("Footprint per candle hanya ada di chart jam dan menit", size="1", color_scheme="gray"),
        session_switch("Sub_Footprint"),
        section("Tick per baris"),
        number("Segment", "FP_Ticks", hint="Juga area per segment"),
        number("Session", "FP_Sub_Ticks", hint="Juga area 1 session"),
        section("Imbalance"),
        number("Threshold (%)", "Imb_Pct", 100, 2000),
        switch("Area di chart", "Show_Imb_Zone"),
        *([segmented("Cakupan area", "Imb_Scope", [("Per segment", "segment"), ("1 session", "session")])] if drill else []),
        switch("Bintang di panel", "Sub_Imbalance"),
        section("Styling"),
        segmented("Visual", "FP_Style", [("Dinamis", "dynamic"), ("Statis", "static")]),
        number("Ukuran angka", "FP_Text_Size", 7, 18),
        *colors("FP_Color_Custom", ("Bull", "FP_Bull_Color"), ("Bear", "FP_Bear_Color"), ("POC", "FP_POC_Color")),
    )

    tpo = card(
        "TPO", "layers",
        section("Tampil"),
        switch("Show Segment", "Show_TPO", "Di chart utama"),
        session_switch("Sub_TPO"),
        section("Tick per baris"),
        number("Segment", "TPO_Ticks"),
        number("Session", "TPO_Sub_Ticks"),
        section("Opsi"),
        segmented("Bentuk segment", "TPO_Scope", [("Per segment", "segment"), ("Digabung", "session")]),
        segmented("Bentuk TPO", "TPO_Form", [("Histogram", "bars"), ("Kotak TPO", "boxes")]),
        switch("TPO + Volume", "Combine", "Angka Bear|Bull"),
        switch("Developing", "Dev_TPO"),
        switch("Median", "Show_Median"),
        switch("Developing Median", "Dev_Median"),
        section("Styling"),
        *line_style("Line_Custom", ""),
    )

    volume = card(
        "Volume Profile", "bar-chart-horizontal",
        section("Tampil"),
        switch("Show Segment", "Show_VP", "Di chart utama"),
        session_switch("Sub_VP"),
        section("Tick per baris"),
        number("Segment", "VP_Ticks"),
        number("Session", "VP_Sub_Ticks"),
        section("Opsi"),
        segmented("Bentuk segment", "VP_Scope", [("Per segment", "segment"), ("Digabung", "session")]),
        segmented("Gaya", "VP_Style", [("Histogram", "bars"), ("Garis", "lines")]),
        segmented("Versi", "VP_Mode", [("Biasa", "total"), ("Bull/Bear", "split"), ("Delta", "delta")]),
        segmented("Sumber volume", "VP_Source", [("Candle", "candle"), ("Aggressor", "aggressor")]),
        switch("Developing", "Dev_VP"),
        switch("Developing Bullish", "Dev_VP_Bull"),
        switch("Developing Bearish", "Dev_VP_Bear"),
        section("Styling"),
        *line_style("VP_Line_Custom", "VP_"),
        *colors("VP_Color_Custom", ("Bull", "VP_Bull_Color"), ("Bear", "VP_Bear_Color")),
        rx.text("Warna Bull/Bear berlaku di versi Bull/Bear dan Delta", size="1", color_scheme="gray"),
    )

    delta = card(
        "Volume Delta", "diff",
        section("Tampil"),
        switch("Show Segment", "Show_Delta", "Di chart utama"),
        session_switch("Sub_Delta"),
        section("Tick per baris"),
        number("Segment", "Delta_Ticks"),
        number("Session", "Delta_Sub_Ticks"),
        section("Opsi"),
        segmented("Sumber volume", "Delta_Source", [("Candle", "candle"), ("Aggressor", "aggressor")]),
        section("Styling"),
        *colors("Delta_Color_Custom", ("Delta positif", "Delta_Bull_Color"), ("Delta negatif", "Delta_Bear_Color")),
    )

    cvd = card(
        "CVD", "activity",
        section("Tampil"),
        switch("Tampilkan CVD", "Show_CVD", "Subplot bawah"),
        segmented("Reset", "CVD_Scope", [("Per session", "session"), ("Per segment", "segment")]),
        section("Styling"),
        switch("Warna kustom", "CVD_Color_Custom", "Body, border, wick"),
        rx.cond(get("CVD_Color_Custom"),
                rx.vstack(*candle_rows("CVD", "{side}_Color", ("0", "0.2", "0.4", "0.55", "0.6", "0.8", "1")),
                          spacing="2", width="100%"),
                rx.fragment()),
    )

    general = card(
        "Umum", "sliders-horizontal",
        *([section("Timeframe"), number("Candle (menit)", "TF_Min", 1, 1440, "Bebas 1-1440"),
           number("Candle tampil", "View_Candles", 0, 1440, "0 = semua, geser chart untuk lainnya")] if drill else []),
        *([section("Banyak nomor"),
           segmented("Indikator", "Multi_Mode", [("Gabung", "aggregate"), ("Pisah per nomor", "separate")]),
           segmented("Panel session", "Sub_Multi_Mode", [("Gabung", "aggregate"), ("Pisah per nomor", "separate")])]
          if prefix == "Mn" else []),
        section("Tata letak"),
        switch("Jarak dari candle", "Gap_Candle", "VP dan delta di kiri, TPO di kanan"),
        switch("Gabung VP + Delta", "Merge_VP_Delta", "Show Segment keduanya harus aktif"),
        section("Candle"),
        switch("Warna kustom", "Candle_Custom", "Body, border, wick"),
        rx.cond(get("Candle_Custom"), rx.vstack(*candle_rows(), spacing="2", width="100%"), rx.fragment()),
        section("Panel"),
        switch("Panel kanan", "Show_Subplot", "Candle 1D + session"),
        section("Simpan"),
        row("Simpan otomatis", rx.switch(checked=State.Auto_Save == "True", on_change=State.set_Auto_Save, size="1")),
        rx.flex(
            rx.button(rx.icon("save", size=14), "Simpan", size="1", variant="soft", on_click=State.save_Settings),
            rx.button(rx.icon("rotate-ccw", size=14), "Reset", size="1", variant="outline", color_scheme="gray",
                      on_click=State.reset_Settings),
            gap="2",
        ),
        rx.cond(State.Settings_Notice != "", rx.text(State.Settings_Notice, size="1", color_scheme="green"), rx.fragment()),
        rx.text("Angka diterapkan saat kolom ditinggalkan (Tab atau klik di luar)", size="1", color_scheme="gray"),
    )

    return rx.box(
        rx.flex(
            rx.text(f"Indikator profil {_TITLES[prefix]}", size="3", weight="bold"),
            rx.spacer(),
            *[rx.button(t.replace("chart ", "").capitalize(), size="1", variant="solid") if p == prefix else
              rx.button(t.replace("chart ", "").capitalize(), size="1", variant="soft", on_click=State.toggle_Settings(p))
              for p, t in _TITLES.items()],
            rx.icon_button(rx.icon("x", size=14), size="1", variant="ghost", on_click=State.toggle_Settings(prefix)),
            align="center", gap="2", width="100%", flex_shrink="0",
        ),
        rx.flex(
            footprint, tpo, volume, delta, cvd, general,
            direction="row", gap="8px", flex="1", min_height="0", width="100%",
            overflow_x="auto", overflow_y="hidden", align="stretch",
        ),
        **_DOCK_STYLE,
    )


def settings_dock(State) -> rx.Component:
    """Satu dock untuk ketiga chart; hanya panel yang terbuka yang dirender."""
    return rx.fragment(
        *[rx.cond(State.Settings_Open == p, _panel(State, p), rx.fragment()) for p in _TITLES]
    )
