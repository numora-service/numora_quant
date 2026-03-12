import reflex as rx
from numora_quant._components.template._state import terminal_template_state

# terminal = rx.State.router.page.params.get("terminal", "")
# segments = rx.State.router.page.full_raw_path.split("/")
# segment = segments[-1]

class SideNav_Menu(rx.ComponentState):
    icon    :str    = "layout_grid"
    to      :str    = ""
    tooltip :str    = "" 
    segment :str    = ""

    
    @classmethod
    def get_component(cls, **props):
        
        # segment=props.pop("segment",  cls.segment)
        icon                = props.pop("icon"      , cls.icon)
        target_page         = props.pop("to"        , cls.to)
        tooltip_page        = props.pop("tooltip"   , cls.to)
        tab_page            = props.pop("tab"       , "")   

        RedirButton = rx.link(
            rx.tooltip(
                rx.button(
                    rx.icon(icon, size=35, stroke_width=1),
                    variant =rx.cond(terminal_template_state.segment_params == target_page, "solid", "ghost"),
                    width   ="65px",
                    height  ="65px",
                    padding ="0",
                    size    ="1",
                    
                ),
                content = tooltip_page,
                side    = "right"
            ),
            
            on_click=terminal_template_state.set_Header(tooltip_page),
            href=f"/exchange/{terminal_template_state.terminal_params}/{target_page}{tab_page}",
            
        ),
        return RedirButton
  