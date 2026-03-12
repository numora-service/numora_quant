import reflex as rx
from ._state.exchange_state import Exchange_State # Wajib nyala agar otaknya terhubung!

current_path = rx.State.router.page.raw_path

@rx.page(route="/exchange", title="Select Exchange")
def exchange_page() -> rx.Component:
    return rx.center(
        rx.vstack(
            rx.heading("Select Your Exchange", color="white", size="8"),
            rx.hstack( 
                # Card 1: Hyperliquid (Aktif)
                rx.card(
                    rx.vstack(
                        # rx.text(current_path),
                        rx.text(f"Hyperliquid" , size="6", weight="bold"),
                        rx.badge("Active", color_scheme="green"),
                        rx.button("Connect", on_click=Exchange_State.select_exchange(current_path,"HYPE/"), width="100%"),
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