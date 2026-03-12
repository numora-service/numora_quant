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
    route="/exchange/[terminal]/", 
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
    
    
# current_path = rx.State.router.page.raw_path
# current_only_path = rx.State.router.page.path

# class SideNav_Menu(rx.ComponentState):
#     icon:str = "layout_grid"
#     to: str = "/"
    
#     @rx.event
#     def redirect(self, to):
#         self.to = to
        
     
#     @classmethod
#     def get_component(cls, **props):
        
#         icon = props.pop("icon", cls.icon)
#         to = props.pop("to", cls.to)
        
#         RedirButton = rx.button(
#             rx.icon(icon, size=40, stroke_width=1),
#             size="4",
#             variant="soft",
#             style={
#                 "padding": "30px 15px",
#             },
#             on_click= rx.redirect(f"{current_path}/{to}")
#         ),
#         return RedirButton
        
        
# SideMenu = SideNav_Menu.create


# @rx.page(route="/exchange/[terminal]/", title="Terminal | Numora Quant")
# def terminal_page() -> rx.Component:
#     return rx.grid(
#         rx.vstack(
       
#             SideMenu(icon="layout_grid", to="/", path=""),
            
#             SideMenu(icon="chart_candlestick", to="/analytic", path=""),

#             SideMenu(icon="user", to="/user", path=""),
#             SideMenu(icon="arrow_left_from_line", to="" , path=""),
            
            
#             # background_color="red",
#             align="center",
#             justify="center",
#             spacing="6"
#         ),
#         rx.box(
#             rx.text(f"{current_only_path}"),
#             # background_color="blue",
           
#         ),
#         columns="2",
#         grid_template_columns= "200px 1fr", 
#         background_color="#0b0e14",
#         min_height="100vh",
#     )
    
     
    #   return rx.box(
    #     rx.vstack(
    #         # --- HEADER ---
    #         rx.hstack(
    #             rx.heading(f"Terminal: {rx.State.terminal}", size="6", color="cyan"),
    #             rx.spacer(),
    #             rx.button("Switch Exchange", on_click=rx.redirect("/exchange"), variant="ghost"),
    #             width="100%", padding="1em", border_bottom="1px solid #131722"
    #         ),
            
    #         # --- AREA CHART ---
    #         rx.center(
    #             rx.vstack(
    #                 rx.hstack(
    #                     rx.heading(f"Chart {TerminalState.ticker}", color="white"),
    #                     rx.badge("1H", color_scheme="cyan"),
    #                 ),
                    
    #                 # --- FITUR KALENDER DINAMIS ---
    #                 rx.hstack(
    #                     rx.input(
    #                         type="date",
    #                         value=TerminalState.selected_date,
    #                         on_change=TerminalState.set_selected_date, # Otomatis update tanggal ke state
    #                         color="white",
    #                         background_color="#1e222d",
    #                         border_color="#2a2e39"
    #                     ),
    #                     rx.button("Tarik Data", on_click=TerminalState.fetch_data, color_scheme="cyan"),
    #                     align="center"
    #                 ),
    #                 # ------------------------------
                    
    #                 # GRAFIK PLOTLY
    #                 rx.plotly(
    #                     data=TerminalState.candlestick_chart, 
    #                     width="1000px", 
    #                     height="450px", # Saya kurangi sedikit tinggi 1H agar 5M muat di layar
    #                     on_click=TerminalState.handle_click # <--- Ajaibnya Reflex ada di sini
    #                 ),
                    
    #                 # Garis pemisah
    #                 rx.divider(border_color="#2a2e39", margin_y="1em", width="1000px"),
                    
    #                 # 2. GRAFIK 5 MENIT DI BAWAHNYA
    #                 rx.plotly(
    #                     data=TerminalState.candlestick_chart_5m, 
    #                     width="1000px",  
    #                     height="350px"
    #                 ),
                    
    #                 padding="2em", align="center",
    #             ),
    #             width="100%", 
    #         ),
    #     ),
    #     background_color="#0b0e14",
    #     min_height="100vh",
    # )