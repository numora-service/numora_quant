# 1. Hapus memori UI yang rusak
# rm -rf .web

# 2. Bunuh port yang nyangkut (jaga-jaga)
# kill -9 $(lsof -ti:8000)

# reflex run

import reflex as rx
from fastapi import FastAPI

from numora_quant.exchange import  exchange, terminal, user, analytic

# from app.data.hype_api._hype_routers import router as hype_router
from . import index, canvas_chart

fast_api = FastAPI()


app = rx.App(
    theme=rx.theme(
        appearance="dark", 
        accent_color="indigo",
        panel_background="solid",
        radius="large"
        ), 
    
    api_transformer=fast_api,
    head_components=[
        rx.script(src=rx.asset("chart.js")), 
        rx.script(src=rx.asset("lightweight_chart.js")),
        ]
    )

# app.api.include_router(hype_router)