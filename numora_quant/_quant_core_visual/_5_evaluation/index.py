import reflex as rx
from numora_quant._components.template.terminal_template import terminal_template


class State(rx.State):
    """The app state."""


@rx.page(route="/exchange/[terminal]/evaluation", title="Numora | Trade Evaluation")
@terminal_template
def index() -> rx.Component:
    return rx.grid(
        rx.vstack(
            rx.heading("Trade Evaluation", size="9", color="white", letter_spacing="2px"),
    
        ),
        columns="1",
        background_color="red",
        # min_height="100vh",
    )