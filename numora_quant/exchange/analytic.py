import reflex as rx
from numora_quant._components.template.terminal_template import terminal_template

from ._state.analytic_state import Analytic_State


@rx.page(
    route="/exchange/[terminal]/Analytic_x", 
    title="Numora Quant Analytic",
    on_load=Analytic_State.Get_Month_Day_Data
)
@terminal_template
def index() -> rx.Component:
    # print("RENDER ANALYTIC PAGE, DATA YANG DITARIK:", Analytic_State.Selected_Month_Day_Data)
    return rx.fragment(
        rx.button(
            rx.icon("refresh-cw", size=16),
            "Refresh Data", 
            on_click=Analytic_State.Get_Month_Day_Data,
            variant="surface",
            color_scheme="cyan",
            cursor="pointer",
        ),
        rx.button(
            rx.icon("zap", size=16),
            "Test Klik Chart", 
            on_click=Analytic_State.PlotlyAnjing,
            variant="surface",
            
        ),
       rx.box(
            rx.cond(
                Analytic_State.is_loading_history,
                rx.center(rx.spinner(color="cyan", size="3"), height="400px"),
                rx.plotly(
                    data=Analytic_State.plotly_candle_chart, # Memanggil data ringan dari @rx.var
                    layout={
                        "template": "plotly_dark",
                        "paper_bgcolor": "#131722",
                        "plot_bgcolor": "#131722",
                        "xaxis": {"rangeslider": {"visible": False}},
                        "yaxis": {"side": "right"}, # Ala TradingView
                        "margin": {"l": 20, "r": 50, "t": 20, "b": 20},
                        "clickmode": "event+select"
                    },
                    height="400px",
                    width="100%",
                    on_click=Analytic_State.handle_candle_click # Menangkap event klik
                )
            ),
            
            width="100%",
            border="1px solid #2b2b43",
            border_radius="8px",
            overflow="hidden"
            
        ),

        # --- HASIL KLIK (UNIX TIME STRING) ---
        rx.box(
            rx.text("Unix Time dari Candle yang diklik:", color="gray"),
            rx.heading(Analytic_State.clicked_unix_time_str, color="#00FFFF"),
            
            width="100%",
            padding="1em",
            border="1px solid #00FFFF",
            border_radius="8px",
            margin_top="2em"
        ),
        
        width="100%",
        max_width="1200px",
        padding="2em",
        background_color="#0b0e14",
        min_height="100vh"
    )