import reflex as rx
# from ._state.terminal_state import TerminalState
# Template
from numora_quant._components.template.terminal_template import terminal_template

# Global State
from ._state.user_state import User_State

# Component
from numora_quant._components.card.portofolio_card_cmp import Portofolio_Card
# from numora_quant._components.chart.numora_chart_cmp import Numora_Chart
        
Portofolio_Card_CMP = Portofolio_Card.create



# class CanvasState(rx.State):
#     raw_data: list[dict] = [
#         {"o": 100, "h": 130, "l": 90,  "c": 120},
#         {"o": 120, "h": 140, "l": 110, "c": 115},
#         {"o": 115, "h": 125, "l": 80,  "c": 85},
#         {"o": 85,  "h": 110, "l": 80,  "c": 105},
#         {"o": 105, "h": 150, "l": 100, "c": 140},
#     ] 
     
#     raw_data = candles_snapshot("HYPE", "1h", "2026-02-23")

#     def draw_on_canvas(self):
#         data_list = self.raw_data
#         return rx.call_script(f"renderNumoraChart({data_list})")
    


@rx.page(
    route="/terminal", 
    title="Terminal | Numora Quant", 
    on_load=[
        User_State.get_data_chosed_terminal, 
        # CanvasState.draw_on_canvas
        ]
    )
@terminal_template
def index() -> rx.Component:
    return rx.fragment( 
        rx.grid(
            
            Portofolio_Card_CMP(
                title_data          = "Balance", 
                porto_data          = User_State.Portofolio_Summaries,
                ChartVal_data_Key   = "accountValueHistory_raw"
            ),
            
            
            Portofolio_Card_CMP(
                title_data          = "PNL", 
                porto_data          = User_State.Portofolio_Summaries,
                ChartVal_data_Key   = "pnlHistory_raw"
            ),
                        
            Portofolio_Card_CMP(
                title_data          = "Volume", 
                porto_data          = User_State.Portofolio_Summaries,
                ChartVal_data_Key   = "pnlHistory_raw"
            ),
            

            rx.card(
                rx.vstack(
  
                    # rx.el.div(
                    #     id="chart-container", 
                    #     style={
                    #         "width": "100%",          
                    #         "height": "70vh",         
                    #         "position": "relative",   # <-- SANGAT PENTING!
                    #         "border": "1px solid #2a2e39",
                    #         "border_radius": "8px",
                    #         "overflow": "hidden"      
                    #     }
                    # ),
                    # Numora_Chart(),
                    
                    # rx.button("Render Data", on_click=CanvasState.draw_on_canvas, color_scheme="cyan"),
                    
                    width="100%",                   
                    padding="2em",
                    spacing="4",
                 
                ),
            
                grid_area="chart",
                padding = "0",
            ),
            
            columns="3",
            spacing="6",
            grid_template_columns   = "1fr 1fr 1fr", 
            grid_template_rows      = "auto 1fr",
            grid_template_areas     = """ 
            "Balance PNL Volume" 
            "chart chart chart" 
            """,
        ),
        
        

   
        key="User_Dash"
    )
    
