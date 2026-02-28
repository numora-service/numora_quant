import reflex as rx
from typing import Callable
from ..Navigation.SideNav_cmp import SideNav_Menu

SideMenu = SideNav_Menu.create
current_path = rx.State.router.page.full_raw_path
segments = current_path.split("/") 
Terimnal = rx.State.router.page.params.get("terminal", "No slug found")

def terminal_template( page: Callable[[], rx.Component] ) -> rx.components:
 
    return rx.grid(
        rx.vstack(
        
            SideMenu(icon="layout_grid",            to="",           ),
            SideMenu(icon="chart_candlestick",      to="analytic",   ),
            SideMenu(icon="user",                   to="user",       ),
            SideMenu(icon="arrow_left_from_line",   to="",          ),
            
            align="center",
            justify="center",
            spacing="6"
        ),
        
        rx.box(
            rx.heading(
                    rx.cond( segments[-1] == "", "Dashboard", f'{segments[-1].title()}'),
                    as_ = "h1",
                    size="8",
                    weight="bold",
                    spacing="3",
                    color_scheme="indigo",
                    high_contrast=True,
                    padding="25px 0 16px, 0",
                ),
            rx.box(page()), # <- Content
            
            # background= "red"
        ), 
        
        columns                 ="2",
        grid_template_columns   = "200px 1fr", 
        background_color        ="#000000",
        min_height              ="100vh",
    )
   