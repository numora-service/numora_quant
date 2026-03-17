import reflex as rx
from numora_quant._components.template._state import terminal_template_state
from numora_quant._components.template.terminal_template import terminal_template

from ._components.Upload_cmp import upload_cmp
from ._research_states import Research_State

def Tab_Data()->rx.Component:
    return rx.fragment(
        upload_cmp(),
        
    )

def Tab_Research()->rx.Component:
    return rx.vstack( # Menggunakan vstack agar tombol dan chart tersusun rapi atas-bawah
        
        # --- BARIS TOMBOL KENDALI ---
        rx.hstack(
            rx.button(
                rx.icon("refresh-cw", size=16),
                "Refresh Data (12 Mar)", 
                # 👈 Tombol ini sekarang aktif! Memanggil data lokal Parquet
                on_click=Research_State.Get_Session_Data_Snapshot("2026-01-30"),
                variant="surface",
                color_scheme="cyan",
                cursor="pointer",
            ),
            rx.button(
                rx.icon("zap", size=16),
                "Test Klik Chart", 
                on_click=Research_State.PlotlyPrint,
                variant="surface",
            ),
            width="100%",
            spacing="3",
            padding_bottom="1em"
        ),
        
        rx.hstack(
             rx.input(
                type="text",
                placeholder="Masukkan simbol (contoh: HYPEUSDT)",
                default_value=Research_State.Selected_Coin,
                on_blur=Research_State.set_Selected_Coin,
                margin_bottom="1em"
            ),          
        
            rx.input(
                type="date",
                on_blur=Research_State.set_Selected_date,
                margin_bottom="1em"
            ),          
            
            rx.button(
                rx.icon("zap", size=16),
                "Proses",
                on_click=Research_State.Get_Session_Data_Snapshot(Research_State.Selected_date),
                variant="surface",
            ),
        ),
        
        rx.hstack(
            rx.text(
                Research_State.Selected_Coin
            ),          
            rx.text(
                Research_State.Selected_date
            ),    
        
          
        ),
       
        
        # --- AREA CHART PLOTLY ---
        rx.box(
            rx.cond(
                Research_State.is_loading_history,
                
                # Jika True: Tampilkan Animasi Loading
                rx.center(rx.spinner(color="cyan", size="3"), height="400px"),
                
                # Jika False: Tampilkan Chart Plotly
                rx.plotly(
                    # 👈 Cukup panggil state-nya! 
                    # Layout (warna, margin, clickmode) otomatis terbawa dari go.Figure di backend
                    data=Research_State.plotly_candle_chart, 
                    height="400px", 
                    width="100%",
                    on_click=Research_State.handle_candle_click # Menangkap titik X/Y yang diklik
                    
                )
            ),
            
            width="100%",
            border="1px solid #2b2b43",
            border_radius="8px",
            overflow="hidden"
        ),
        
        width="100%"
    )
    
    
    
    


@rx.page(
    route="/terminal/data_n_research", 
    title="Numora | Data & Research",
    # on_load=Research_State.Get_Session_Data_Snapshot("2026-03-12")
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