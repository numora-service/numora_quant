import reflex as rx

current_path = rx.State.router.page.full_raw_path
current_only_path = rx.State.router.page.path

class SideNav_Menu(rx.ComponentState):
    icon:str = "layout_grid"
    to: str = "/"
    
    @rx.event
    def redirect(self, to):
        self.to = to
        
     
    @classmethod
    def get_component(cls, **props):
        
        icon = props.pop("icon", cls.icon)
        to = props.pop("to", cls.to)
        
        RedirButton = rx.button(
            rx.icon(icon, size=40, stroke_width=1),
            size="4",
            variant="soft",
            style={
                "padding": "30px 15px",
            },
            on_click= rx.redirect(f"/{current_path}/{to}")
        ),
        return RedirButton
    
   
        
        
# SideMenu = SideNav_Menu.create