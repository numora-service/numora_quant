# 1. Hapus memori UI yang rusak
# rm -rf .web

# 2. Bunuh port yang nyangkut (jaga-jaga)
# kill -9 $(lsof -ti:8000)

# reflex run

import reflex as rx
from fastapi import FastAPI

from numora_quant.exchange import exchange

from numora_quant._quant_core_visual._1_data_n_research         import index
from numora_quant._quant_core_visual._2_strategy                import index
from numora_quant._quant_core_visual._3_backtest_n_optimizing   import index
from numora_quant._quant_core_visual._4_execution_n_paper_trade import index
from numora_quant._quant_core_visual._5_evaluation              import index

from app.data.hype_api.user import user_filled_position 
from app.data.hype_api.candle import historical_candles_snapshot_1D, all_mids


# from hyperliquid.utils import constants
# from app.data.hype_api._hype_utils import setup
# import json

# import pandas as pd

# address, info, exchange = setup(base_url=constants.MAINNET_API_URL, skip_ws=True)


fast_api = FastAPI()

# Fast API External
@fast_api.get("/exchange/HYPE/user")
async def get_user():
    Data = user_filled_position()
    
    return Data

@fast_api.get("/exchange/HYPE/analytic/HYPE/Session/{date}")
async def get_candle(date: str):
    Data = historical_candles_snapshot_1D("HYPE", "1m", date)
    return Data

@fast_api.get("/exchange/HYPE/mids")
async def get_mids():
    Data = all_mids()
    return Data

@fast_api.post("/fast_api/upload_reciever")
async def upload_reciever():
    Data = all_mids()
    return Data

# @fast_api.get("/exchange/HYPE/Get_m_candle")
# async def TestCandle():
#     Data = info.candles_snapshot(symbol, timeframe, start, end)
#     return Data

# PENTING
# jumat, kita pakai Fast API Internal untuk mengambil data dari upload / api exchange yang sudah di-cache di disk (Parquet) lalu kita kirim ke UI untuk ditampilkan.



app = rx.App(
    theme=rx.theme(
        appearance="dark", 
        accent_color="indigo",
        panel_background="solid",
        radius="full"
        ), 
    
    api_transformer=fast_api,
    head_components=[
        # rx.script(src=rx.asset("chart.js")), 
        # rx.script(src=rx.asset("lightweight_chart.js")),
        # rx.script(src="https://unpkg.com/lightweight-charts/dist/lightweight-charts.standalone.production.js"),
        # https://app.unpkg.com/lightweight-charts@5.1.0/files/dist/lightweight-charts.standalone.development.js
        ],
    style={
        "*:focus":{
            "outline": "none"
        },
    },
)
    

# app.api.include_router(hype_router)