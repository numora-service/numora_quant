import reflex as rx

terminal = rx.State.router.page.params.get("terminal", "")
segments = rx.State.router.page.full_raw_path.split("/")
segment = segments[-1]

class SideNav_Menu(rx.ComponentState):
    icon:str = "layout_grid"
    to: str = ""
    segment:str = ""

    
    @classmethod
    def get_component(cls, **props):
        
        # segment=props.pop("segment",  cls.segment)
        icon = props.pop("icon", cls.icon)
        target_page = props.pop("to", cls.to)

        RedirButton = rx.link(
            rx.button(
                rx.icon(icon, size=40, stroke_width=1),
        
                size="4",
                variant= rx.cond(segment==(target_page), "solid", "soft"),
                style={
                    "padding": "30px 15px",
                },
            ),
            href=f"/exchange/{terminal}/{target_page}"
        ),
        return RedirButton
    
   
        
        
# SideMenu = SideNav_Menu.create