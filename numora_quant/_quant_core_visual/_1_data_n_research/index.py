import reflex as rx
from numora_quant._components.template._state import terminal_template_state
from numora_quant._components.template.terminal_template import terminal_template

# Component
from ._components.data_cmp.Upload_cmp           import upload_cmp
# from ._components.research_cmp.charting1        import research_cmp
# from ._components.research_cmp.composite_chart  import numora_composite_chart
from ._components.research_cmp.research_calendar_cmp         import research_calendar
from ._components.research_cmp.research_chart_cmp import research_chart_cmp

from ._research_states import Research_State
# from ._data_states import Data_State_Parquete_Getter


def Tab_Research_BTC():
    return rx.fragment()


def Tab_Data()->rx.Component:
    return rx.fragment(
        upload_cmp(),
        
        key="Tab_Data"
    )

def Tab_Research()->rx.Component:
    
  
    
    return rx.fragment( 
        
        rx.text(Research_State.research_date),
        
        rx.grid (
            research_calendar(),
            research_chart_cmp(),
            
            
            grid_template_columns   = "0.2fr 1fr", 
            columns="2",
            spacing="2",
            # width="100%", 
        ),
        
        
        
        key="Tab_Research"
    )
    

@rx.page(
    route="/terminal/data_n_research", 
    title="Numora | Data & Research",
    # on_load=numora_charting_state.Get_Session_Data_Snapshot()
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