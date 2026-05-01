import reflex as rx
from numora_quant._components.template.terminal_template import terminal_template


class State(rx.State):
    """The app state."""


@rx.page(route="/terminal/strategy_n_risk", title="Numora | Strategy & Risk Management")
@terminal_template
def index() -> rx.Component:
    return rx.grid(
        rx.vstack(
            rx.heading("Risk Management", size="9", color="white", letter_spacing="2px"),
            rx.text(
                """" Value At Risk \n 
                Sharpe Ratio \n 
                Sortino Ratio \n 
                Maximum Drawdown \n 
                Monte Carlo Simulation 
                """""
            )
        ),
        columns="1",
        # background_color="red",
        # min_height="100vh",
    )