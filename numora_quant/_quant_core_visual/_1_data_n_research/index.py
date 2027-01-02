import reflex as rx
from numora_quant._components.template._state import terminal_template_state
from numora_quant._components.template.terminal_template import terminal_template
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_chart_opt import Chart_State, Monthly_Chart, Session_Chart


from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.test_chart import plotly_event_test

# Component
from ._components.data_cmp.Upload_cmp               import upload_cmp
# from ._components.research_cmp.charting1        import research_cmp
# from ._components.research_cmp.composite_chart  import numora_composite_chart
from ._components.research_cmp.date_navigator           import date_navigator
from ._components.research_cmp.research_calendar_cmp   import CalendarViewState
from ._components.research_cmp.tutorial_cmp             import tutorial_section
from ._components.research_cmp.research_lab             import research_lab_section
# from ._components.research_cmp.research_chart_cmp       import research_chart_cmp, render_monthly_btc_chart
# from ._components.research_cmp.research_BTC_chart_cmp   import research_BTC_chart_cmp

from ._research_states import Research_State
from ._components.research_cmp.seasonal_research        import seasonal_research
from ._components.research_cmp.ml_vol                  import machine_learning_tab
# from ._data_states import Data_State_Parquete_Getter


def Tab_Research_BTC():
    return rx.fragment( 
        rx.heading("Monthly"),
        # research_BTC_chart_cmp()
    )


def Tab_Data()->rx.Component:
    return rx.fragment(
        upload_cmp(),
        
        key="Tab_Data"
    )
    

def Tab_Research()->rx.Component:
    
  
     
    return rx.fragment(  
        
        # rx.text(Research_State.research_date),
        
        # Tab_Research_BTC(),
        
        rx.grid (
            
            date_navigator(),
            
            
            
            
            grid_template_columns   = "1fr", 
            columns="2",
            spacing="2",
            # width="100%", 
        ),
        # plotly_event_test(),

        Session_Chart(),

        # ===== Research Lab — pengantar workspace (di atas tutorial) =====
        research_lab_section(),

        # ===== Tutorial UI Pilar 1 (Data → Feature → Resample → Label → Analytics) =====
        tutorial_section(),
        
        key="Tab_Research"
    )
    
    
    
    

@rx.page(
    route="/terminal/data_n_research", 
    title="Numora | Data & Research",
    on_load=[
        Chart_State.sync_coin,  # coin aktif dari pemilih coin di kepala halaman
        Chart_State.resume_figures,  # Simulasi menjeda chart Research saat memakai navigator tanggal yang sama
        CalendarViewState.restore_view,  # bulan terakhir di navigator; belum disentuh = Research_State.set_date()
        Chart_State.set_session_selection,
        Chart_State.set_Monthly_DF,
        # TestPlotlyState.init_chart
        ]
)
@terminal_template
def index() -> rx.Component:
   
    
   
    return rx.fragment(
        
        
        
        rx.match(
            terminal_template_state.tab_params,
            ("data",        Tab_Data()),
            ("research",    Tab_Research()),
            ("seasonal",    seasonal_research()),
            ("machine_learning", machine_learning_tab()),
           
            rx.text("Not Found"),
        ),
       
        
        width="100%",
        max_width="1200px",
        padding="2em",
        background_color="#0b0e14",
        min_height="100vh",
        key="Data & Research"
    )