import reflex as rx

config = rx.Config(
    app_name="algotrade",
    plugins=[
        rx.plugins.SitemapPlugin(),
        rx.plugins.TailwindV4Plugin(),
    ]
)