import reflex as rx
from numora_quant._components.template._state import terminal_template_state

# terminal = rx.State.router.page.params.get("terminal", "")
# segments = rx.State.router.page.full_raw_path.split("/")
# segment = segments[-1]

def Terminal_Tab():
    return rx.fragment(
      
            rx.hstack(
                rx.foreach(
                    terminal_template_state.show_segment_tabs,
                    lambda tab: rx.link(
                        rx.button(
                            rx.icon(terminal_template_state.Tab_Segment_icon.get(tab, "circle")),
                            tab.capitalize(),
                            
                            variant=rx.cond(terminal_template_state.tab_params == tab, "soft", "outline"),
                            radius="none",
                            size="4",
                            cursor="pointer",
                            border_radius="20px 20px 0 0",
                            opacity=rx.cond(terminal_template_state.tab_params == tab, "1", "0.5"),
                            
                        ),
                        href=f"/exchange/{terminal_template_state.terminal_slug}/{terminal_template_state.segment_params}?tab={tab}",
                    
                    )
                ),
                spacing="4",
                border_bottom=f"0.5px solid {rx.color('accent', 7)}",
                margin_bottom="25px",
            ),
       
    )
  