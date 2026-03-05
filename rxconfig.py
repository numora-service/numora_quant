# reflex run
import reflex as rx

config = rx.Config(
    app_name="numora_quant",
    state_auto_setters=True,
    plugins=[
        rx.plugins.SitemapPlugin(),
        rx.plugins.TailwindV4Plugin(),
    ]
)