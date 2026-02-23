# 1. Hapus memori UI yang rusak
# rm -rf .web

# 2. Bunuh port yang nyangkut (jaga-jaga)
# kill -9 $(lsof -ti:8000)

# reflex run

import reflex as rx
from app.data.hype_api._hype_routers import router as hype_router
from . import index, exchange, terminal

app = rx.App(theme=rx.theme(appearance="dark", accent_color="cyan"))