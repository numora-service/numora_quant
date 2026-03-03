import reflex as rx
from numora_quant._components.template.terminal_template import terminal_template


class State(rx.State):
    """The app state."""


@rx.page(route="/exchange/[terminal]/user", title="Numora Quant User")
@terminal_template
def index() -> rx.Component:
    return rx.grid(
        rx.vstack(
            rx.heading("Numora Quant User", size="9", color="white", letter_spacing="2px"),
            # rx.text("Professional Algorithmic Trading Terminal", color="gray", size="5"),
            # rx.button("Launch App", on_click=rx.redirect("/exchange"), size="4", color_scheme="cyan"),
            # spacing="5",
            # align="center",
        ),
        columns="1",
        background_color="red",
        # min_height="100vh",
    )