"""Navigator tanggal kaca (drawer bawah): tahun dan bulan, chart bulanan, lalu tanggal.

Dipindah apa adanya dari `index.py` halaman Research supaya sub-tab Simulasi (halaman Strategy) memakai
navigator yang sama. Isi dan gaya kacanya tidak diubah.
"""

from typing import Any

import reflex as rx

from .research_calendar_cmp import research_calendar, research_calendar_str
from .research_chart_opt import Monthly_Chart


def Triger() -> rx.Component:
    return rx.box(
        research_calendar_str(),
        border_radius="15px 15px 0 0",
        background="rgba(255, 255, 255, 0.1)",
        backdrop_filter="blur(5px)",
        border="1px solid rgba(255, 255, 255, 0.2)",
        box_shadow="0 4px 30px rgba(0, 0, 0, 0.1)",
        padding="10px",
        justify_items="center",
        position="fixed",
        top="100%",
        left="50%",
        transform="translate(-50%, -100%)",
        z_index="99",
    )


def date_navigator(on_pick: Any = None) -> rx.Component:
    """Drawer navigator tanggal.

    Args:
        on_pick: Kejadian tambahan yang dijalankan SESUDAH pilihan tanggal berubah (klik tanggal atau klik candle
            di chart bulanan). None = perilaku halaman Research, tanpa tambahan.
    """
    return rx.drawer.root(
        rx.drawer.trigger(Triger()),
        rx.drawer.overlay(z_index="5"),
        rx.drawer.portal(
            rx.drawer.content(
                # rx.drawer.close(
                #             Triger()
                #         ),
                rx.box(
                    rx.grid(
                        # rx.text("Symbol Info "),
                        # render_monthly_btc_chart(),
                        research_calendar(mode="month", include_header=False),
                        Monthly_Chart(on_pick=on_pick),
                        research_calendar(mode="point_picker", include_header=False, on_pick=on_pick),
                        # research_calendar(mode="day", include_header=False),
                        columns="3",
                        justify_items="center",
                        align_items="stretch",
                        grid_template_areas="symbol year day",
                        grid_template_columns="0.7fr 1fr 0.7fr",
                        spacing="1",
                    ),
                    align_items="center",
                    direction="column",
                    width="100%",
                    # Glass Effect
                    border_radius="15px",
                    background="rgba(255, 255, 255, 0.1)",
                    backdrop_filter="blur(5px)",
                    border="1px solid rgba(255, 255, 255, 0.3)",
                    box_shadow="0 4px 30px rgba(0, 0, 0, 0.1)",
                    padding="10px",
                ),
                top="auto",
                right="auto",
                width="100%",
                padding="0 2em 1em 2em",
                # background_color=rx.color("blue", 3),
            )
        ),
        direction="bottom",
        modal=False,
        handle_only=True,
        prevent_scroll_restoration=False,
    )
