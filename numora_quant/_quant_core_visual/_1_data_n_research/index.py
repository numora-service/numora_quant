import reflex as rx
from numora_quant._components.template._state import terminal_template_state
from numora_quant._components.template.terminal_template import terminal_template

from ._components.Upload_cmp import Tab_Data
from ._states import Analytic_State


def Tab_Research():
    return rx.fragment(
         rx.button(
            rx.icon("refresh-cw", size=16),
            "Refresh Data", 
            on_click=Analytic_State.Get_Session_Data_Snapshot("2026-03-07"),
            variant="surface",
            color_scheme="cyan",
            cursor="pointer",
        ),
        rx.button(
            rx.icon("zap", size=16),
            "Test Klik Chart", 
            on_click=Analytic_State.PlotlyPrint,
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
    )
    
    
    
    


@rx.page(
    route="/exchange/[terminal]/data_n_research", 
    title="Numora | Data & Research",
    on_load=Analytic_State.Get_Session_Data_Snapshot("2026-03-07")
)
@terminal_template
def index() -> rx.Component:
   
    
   
    return rx.fragment(
        
        
        rx.match(
            terminal_template_state.tab_params,
            ("data",        Tab_Data()),
            ("research",    Tab_Research()),
           
            rx.text("Not Found"),
        ),
       
        
        width="100%",
        max_width="1200px",
        padding="2em",
        background_color="#0b0e14",
        min_height="100vh",
        key="Data & Research"
    )