import reflex as rx
from numora_quant._components.template.terminal_template import terminal_template


class State(rx.State):
    """The app state."""


@rx.page(route="/exchange/[terminal]/Analytic", title="Numora Quant Analytic")
@terminal_template
def index() -> rx.Component:
    return rx.center(
        rx.vstack(
            rx.heading("Numora Quant Analytic", size="9", color="white", letter_spacing="2px"),
            # rx.text("Professional Algorithmic Trading Terminal", color="gray", size="5"),
            # rx.button("Launch App", on_click=rx.redirect("/exchange"), size="4", color_scheme="cyan"),
            # spacing="5",
            # align="center",
        ),
        background_color="#0b0e14",
        min_height="100vh",
    )