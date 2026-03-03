import reflex as rx
from typing import Callable
from ..Navigation.SideNav_cmp import SideNav_Menu

SideMenu = SideNav_Menu.create
current_path = rx.State.router.page.full_raw_path
segments = current_path.split("/") 
Terminal = rx.State.router.page.params.get("terminal", "No slug found")


class terminal_template_state(rx.State):
    @rx.var
    def terminal_slug(self) -> str:
        return self.router.page.params.get("terminal", "default_image")

def terminal_template( page: Callable[[], rx.Component] ) -> rx.components:
    
    Terminal_Name={
        "HYPE": "Hyperliquid",
        "ASTER": "Aster"
    }
    Terminal_Theme={
        "HYPE": "jade",
        "ASTER": "gold"
    }
 
    return rx.theme(
        rx.grid(
        rx.vstack(
            
            rx.image(
                    src= "/" + terminal_template_state.terminal_slug+'.png',
                    width="auto", 
                    height="75px",
                    border_radius="100%",
                ),
            
            # rx.spacer(spacing='0'),
            
            SideMenu(icon="layout_grid",            to="",              tooltip="Dashboard"),
            SideMenu(icon="chart_candlestick",      to="analytic",      tooltip="Analytic"),
            SideMenu(icon="activity",               to="risk",          tooltip="Risk Management"),
            SideMenu(icon="user",                   to="user",          tooltip="User Info"),
            
            
            align="center",
            justify="start",
            spacing="6",
            backgound= "white"
            
        ),
        
        rx.grid(
            rx.grid(
                 rx.heading(
                    rx.cond( segments[-1] == "", Terminal_Name["HYPE"] + " Terminal", f'{segments[-1].title()}'),
                    as_ = "h1",
                    size="8",
                    weight="bold",
                    
                    
                ),
                # height="75px",
                align="center",
                # background="red"
                
            ),
           
            rx.box(page()), # <- Content
            spacing="6",
            rows="2",
            grid_template_rows   = "75px 1fr", 
          
        ), 
        
        columns                 ="2",
        grid_template_columns   = "200px 1fr", 
        background_color        ="#000000", 
        min_height              ="100vh",
        padding="25px 25px 0 0",
    ),
 
    
        accent_color=Terminal_Theme["HYPE"],    
    )