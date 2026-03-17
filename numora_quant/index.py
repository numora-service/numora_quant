"""Welcome to Reflex! This file outlines the steps to create a basic app."""





import reflex as rx
from rxconfig import config



@rx.page(route="/", title="Numora Quant")

def index() -> rx.Component:
    return rx.center(
        rx.vstack(
            rx.heading("Numora Quant", size="9", color="white", letter_spacing="2px"),
            rx.text("Professional Algorithmic Trading Terminal", color="gray", size="5"),
            rx.button("Launch App", on_click=rx.redirect("/login"), size="4", color_scheme="cyan"),
            spacing="5",
            align="center",
        ),
        background_color="#0b0e14",
        min_height="100vh",
    )


app = rx.App()
# app.add_page(index)
