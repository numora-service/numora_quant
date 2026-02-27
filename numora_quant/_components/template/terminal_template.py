import reflex as rx
from typing import Callable
from ..Navigation.SideNav_cmp import SideNav_Menu

SideMenu = SideNav_Menu.create
current_path = rx.State.router.page.raw_path
Terimnal = rx.State.router.page.params.get("terminal", "No slug found")

def terminal_template( page: Callable[[], rx.Component] ) -> rx.components:
 
    return rx.grid(
        rx.vstack(
        
            SideMenu(icon="layout_grid",            to="",         path=""),
            SideMenu(icon="chart_candlestick",      to="/analytic", path=""),
            SideMenu(icon="user",                   to="/user",     path=""),
            SideMenu(icon="arrow_left_from_line",   to="" ,         path=""),
            
            align="center",
            justify="center",
            spacing="6"
        ),
        rx.box(
            rx.text(f'{current_path} and {Terimnal}'),
            rx.container(page()), # <- Content
            
            background= "red"
        ),
        columns                 ="2",
        grid_template_columns   = "200px 1fr", 
        background_color        ="#0b0e14",
        min_height              ="100vh",
    )
   