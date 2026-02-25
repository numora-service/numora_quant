import reflex as rx
from .base_state import State
from .terminal_state import TerminalState

@rx.page(route="/exchange/[terminal]/", title="Terminal | Numora Quant")
def terminal_page() -> rx.Component:
    return rx.box(
        rx.vstack(
            # --- HEADER ---
            rx.hstack(
                rx.heading(f"Terminal: {rx.State.terminal}", size="6", color="cyan"),
                rx.spacer(),
                rx.button("Switch Exchange", on_click=rx.redirect("/exchange"), variant="ghost"),
                width="100%", padding="1em", border_bottom="1px solid #131722"
            ),
            
            # --- AREA CHART ---
            rx.center(
                rx.vstack(
                    rx.hstack(
                        rx.heading(f"Chart {TerminalState.ticker}", color="white"),
                        rx.badge("1H", color_scheme="cyan"),
                    ),
                    
                    # --- FITUR KALENDER DINAMIS ---
                    rx.hstack(
                        rx.input(
                            type="date",
                            value=TerminalState.selected_date,
                            on_change=TerminalState.set_selected_date, # Otomatis update tanggal ke state
                            color="white",
                            background_color="#1e222d",
                            border_color="#2a2e39"
                        ),
                        rx.button("Tarik Data", on_click=TerminalState.fetch_data, color_scheme="cyan"),
                        align="center"
                    ),
                    # ------------------------------
                    
                    # GRAFIK PLOTLY
                    rx.plotly(
                        data=TerminalState.candlestick_chart, 
                        width="1000px", 
                        height="450px", # Saya kurangi sedikit tinggi 1H agar 5M muat di layar
                        on_click=TerminalState.handle_click # <--- Ajaibnya Reflex ada di sini
                    ),
                    
                    # Garis pemisah
                    rx.divider(border_color="#2a2e39", margin_y="1em", width="1000px"),
                    
                    # 2. GRAFIK 5 MENIT DI BAWAHNYA
                    rx.plotly(
                        data=TerminalState.candlestick_chart_5m, 
                        width="1000px", 
                        height="350px"
                    ),
                    
                    padding="2em", align="center",
                ),
                width="100%", 
            ),
        ),
        background_color="#0b0e14",
        min_height="100vh",
    )