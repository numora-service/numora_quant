import reflex as rx
# from ._state.terminal_state import TerminalState
# Template
from numora_quant._components.template.terminal_template import terminal_template

# Global State
from ._state.user_state import User_State

# Component
from numora_quant._components.card.portofolio_card_cmp import Portofolio_Card
# from numora_quant.exchange._state.user_state import get_data_chosed_terminal
# from app.data.hype_api.user import user_packed_information 

# tentative
# class User_State(rx.State):
#     Portofolio_Summaries:dict = {}
#     Selected_Porto_Segment:str ="day"
    
     
#     @rx.event
#     def get_data_chosed_terminal(self):
#         if(len(self.Portofolio_Summaries) == 0):
#             self.Portofolio_Summaries   = user_packed_information()
#             print(self.Portofolio_Summaries)
   
        
#     @rx.var
#     def Selected_Porto_ChartData(self)->list:
#         if(len(self.Portofolio_Summaries) == 0):
#             return[]
#         try:
#             return self.Portofolio_Summaries[self.Selected_Porto_Segment]['accountValueHistory_raw']
#         except(KeyError, TypeError):
#             return []
    
#     @rx.var
#     def Selected_Porto_EndValue(self)->str:
#         if(len(self.Portofolio_Summaries) == 0):
#             return "0"
#         try:
#             return self.Portofolio_Summaries[self.Selected_Porto_Segment]['accountValueHistory']
#         except(KeyError, TypeError):
#             return "0"
        
Portofolio_Card_CMP = Portofolio_Card.create

# print(User_State.Selected_Porto_EndValue )

@rx.page(
    route="/exchange/[terminal]/", 
    title="Terminal | Numora Quant", 
    on_load=User_State.get_data_chosed_terminal
    )
@terminal_template
def index() -> rx.Component:
    return rx.fragment( 
        rx.grid(
            
            # rx.card(
            #         rx.grid(
            #             rx.heading(
            #                 "Balance",
            #                 as_ = "h2",
            #                 size="5"
            #             ),
            #             rx.text(
            #                 User_State.Selected_Porto_EndValue,
            #                 size="8",
            #                 align="right",
            #             ),
                        
            #             grid_template_columns   = "1fr 1fr", 
            #             spacing="1",
            #             padding="19px",
            #             position="relative"
            #         ),

               
               
            #     rx.box(
            #         rx.recharts.area_chart(
            #             rx.recharts.area(
            #                 data_key    = "value",
            #                 type_       = "natural",
            #                 hide        = True,
            #                 animation_duration=800,
            #                 stroke_width=3,
            #                 base_line=0
            #             ),
            #             rx.recharts.x_axis(
            #                 data_key="time", 
            #                 hide=True
            #             ),
            #             rx.recharts.y_axis(
            #                 hide=True
            #             ),
            #             rx.recharts.graphing_tooltip(),
                        
            #             data=User_State.Selected_Porto_ChartData,
            #             width="100%",
            #             height=250,
            #             # fill="#00FFFF",         # Warna isian area bawahnya
            #             # fill_opacity=0.2,       # Transparansi 20% agar tidak norak (Elegan!)
                        
                        
                        
            #             margin={"top": 0, "right": 0, "bottom": 0, "left": 0},
            #         ),
            #         # background = "white"
                     
            #     ),
                
            #      rx.box(
            #         rx.segmented_control.root(
            #             rx.segmented_control.item("1D", value="day"),
            #             rx.segmented_control.item("1W", value="week"),
            #             rx.segmented_control.item("1M", value="month"),
            #             rx.segmented_control.item("All", value="all"),
            #             on_change=User_State.setvar("Selected_Porto_Segment"),
            #             default_value="day",
            #             value=User_State.Selected_Porto_Segment
            #         ),

            #         position="absolute", # ganti ke Grid
            #         bottom = "0",
            #         left="0",
            #         padding="15px",
            #     ),
                
                
            #     size="2",
            #     padding="0",
            # ),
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
            # rx.card(
            #     rx.heading(
            #         "Future PNL",
            #         as_ = "h2",
            #         size="5"
            #     ),
            #     size="2",
            # ),
                        
            rx.card(
                rx.heading(
                    "Volume",
                    as_ = "h2",
                    size="5"
                ),
                size="2",
            ),
            columns="3",
            spacing="6",
            # background="blue"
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