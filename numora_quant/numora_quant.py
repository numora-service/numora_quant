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

from app.data.hype_api.user import user_packed_information 

fast_api = FastAPI()

# Fast API External
@fast_api.get("/exchange/HYPE/user")
async def get_user():
    Data = user_packed_information()
    
    return Data

app = rx.App(
    theme=rx.theme(
        appearance="dark", 
        accent_color="indigo",
        panel_background="solid",
        radius="full"
        ), 
    
    api_transformer=fast_api,
    head_components=[
        rx.script(src=rx.asset("chart.js")), 
        rx.script(src=rx.asset("lightweight_chart.js")),
        ],
    style={
        "*:focus":{
            "outline": "none"
        },
    },
)
    

# app.api.include_router(hype_router)