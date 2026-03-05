import reflex as rx

terminal = rx.State.router.page.params.get("terminal", "")
segments = rx.State.router.page.full_raw_path.split("/")
segment = segments[-1]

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

        RedirButton = rx.link(
            rx.tooltip(
                rx.button(
                    rx.icon(icon, size=35, stroke_width=1),
                    variant =rx.cond(segment==(target_page), "solid", "ghost"),
                    width   ="65px",
                    height  ="65px",
                    padding ="0",
                    size    ="1",
                    
                ),
                content = tooltip_page,
                side    = "right"
            ),
            
            href=f"/exchange/{terminal}/{target_page}"
        ),
        return RedirButton
  