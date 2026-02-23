# reflex run
import reflex as rx

config = rx.Config(
    app_name="numora_quant",
    plugins=[
        rx.plugins.SitemapPlugin(),
        rx.plugins.TailwindV4Plugin(),
    ]
)