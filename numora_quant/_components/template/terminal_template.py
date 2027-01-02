import reflex as rx
from typing import Callable
from numora_quant._components.navigation.SideNav_cmp import SideNav_Menu
from numora_quant._components.navigation.TabNav_cmp import Terminal_Tab
from ._state import terminal_template_state
from numora_quant._components.coin.coin_picker import coin_picker

SideMenu        = SideNav_Menu.create 

current_path    = rx.State.router.page.full_raw_path
segments = current_path.split("/") 
Terminal = rx.State.router.page.params.get("terminal", "No slug found")

Params = rx.State.router.page.params.get("tab", "No slug found")


def terminal_template( page: Callable[[], rx.Component] ) -> rx.components:
    
    Terminal_Name   = "Numora"
    Terminal_Theme  = "jade"
 
    return rx.theme(
        rx.grid(
            rx.container(
                
                rx.vstack(
                    # Lambang sementara (inisial Numora Quant), pengganti logo exchange.
                    rx.center(
                        rx.text("NQ", size="6", weight="bold", color=rx.color("accent", 11)),
                        width="75px",
                        height="75px",
                        border_radius="100%",
                        background=rx.color("accent", 3),
                    ),
                
                     # rx.spacer(spacing='0'),
                
                    SideMenu(icon="layout_grid",            to="",                      tab="",                 tooltip="Dashboard"), 
                    SideMenu(icon="chart_candlestick",      to="data_n_research",       tab="?tab=data",        tooltip="Data Engineering & Research"),
                    SideMenu(icon="shield_check",           to="strategy_n_risk",       tab="?tab=strategy",    tooltip="Strategy & Risk Management"),
                    SideMenu(icon="flask_conical",          to="backtest_n_optimize",   tab="?tab=backtest",    tooltip="Backtesting & Optimization"),
                    SideMenu(icon="zap",                    to="execution",             tab="",                 tooltip="Paper Trading & Execution"),
                    SideMenu(icon="activity",               to="evaluation",            tab="",                 tooltip="Trade Evaluation"),
                    SideMenu(icon="user",                   to="user",                  tab="", tooltip="User Info"),
                    
                    align="center",
                    justify="start",
                    spacing="6",
                ),
               
                top="25px",
                position="sticky",
                padding="0",
            ),
        
            rx.grid(
                rx.grid(
                    rx.heading(
                        rx.cond( terminal_template_state.segment_params[-1] == "", Terminal_Name + " Terminal", f'{terminal_template_state.Heading}'),
                        as_ = "h1",
                        size="8",
                        weight="bold",
                        
                        
                    ),
                    coin_picker(),  # satu pilihan coin untuk Research, Simulasi, Backtest, dan Execution
                    grid_template_columns="1fr auto",
                    # rx.text(terminal_template_state.segment_params, color="white"),
                    # height="75px",
                    align="center",
                    # background="red"
                    
                ),
                rx.cond(
                    terminal_template_state.tab_params != "", # <-- mungkin dependen ini perlu di evaluasi
                    Terminal_Tab(), 
                    rx.fragment(key="no-tabs-placeholder") # Placeholder untuk menjaga jarak saat tidak ada tab
                ),
                rx.box(page()), # <- Content
                spacing="2",
                rows="2",
                grid_template_rows   = "75px 1fr", 
            
            ), 
        
        columns                 ="2",
        grid_template_columns   = "200px 1fr", 
        background_color        ="#000000", 
        min_height              ="100vh",
        padding="25px 25px 0 0",
        align_items="start"
        # position="relative",
    ),
 
    
        accent_color=Terminal_Theme,    
    )