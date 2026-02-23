import reflex as rx
from .state import State # Wajib nyala agar otaknya terhubung!

@rx.page(route="/exchange", title="Select Exchange")
def exchange_page() -> rx.Component:
    return rx.center(
        rx.vstack(
            rx.heading("Select Your Exchange", color="white", size="8"),
            rx.hstack(
                # Card 1: Hyperliquid (Aktif)
                rx.card(
                    rx.vstack(
                        rx.text("Hyperliquid", size="6", weight="bold"),
                        rx.badge("Active", color_scheme="green"),
                        rx.button("Connect", on_click=State.select_exchange("Hyperliquid"), width="100%"),
                        align="center",
                    ),
                    style={"width": "250px", "border": "1px solid #00FFFF"}
                ),
                # Card 2: Binance (Belum Aktif)
                rx.card(
                    rx.vstack(
                        rx.text("Binance", size="6", color="gray"),
                        rx.badge("Coming Soon", color_scheme="gray"),
                        align="center",
                    ),
                    style={"width": "250px", "opacity": "0.5"}
                ),
                spacing="4",
            ),
            spacing="6",
            align="center",
        ),
        background_color="#0b0e14",
        min_height="100vh",
    )