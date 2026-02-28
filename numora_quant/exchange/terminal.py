import reflex as rx
from ._state.terminal_state import TerminalState
from numora_quant._components.template.terminal_template import terminal_template



@rx.page(route="/exchange/[terminal]/", title="Terminal | Numora Quant")
@terminal_template
def index() -> rx.Component:
    return rx.fragment(
        
        rx.card(
            "Balance",
            size="2",
            # background = 
        ),
        # rx.theme_panel()
        # rx.heading("Ringkasan Pasar", size="7"),
        # rx.text("Pantau metrik utama dan sinyal algoritma Anda di sini."),
        
        # # Contoh grid untuk metrik
        # rx.grid(
        #     rx.card(rx.text("BTC/USDT", weight="bold"), rx.text("$64,200")),
        #     rx.card(rx.text("ETH/USDT", weight="bold"), rx.text("$3,450")),
        #     columns="2",
        #     spacing="4",
        #     width="100%",
        #     margin_top="1em"
        # ),
        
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