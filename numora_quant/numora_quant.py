# 1. Hapus memori UI yang rusak
# rm -rf .web

# 2. Hapus Cache Parquete Lama
# rm -rf numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data/_cache/*.parquet

# 3. Bunuh port yang nyangkut (jaga-jaga)
# kill -9 $(lsof -ti:8000)

# reflex run

# git checkout main
# git pull origin main
# git fetch --prune

import reflex as rx
from fastapi import FastAPI, BackgroundTasks
from pydantic import BaseModel

from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.parquete_manager import process_from_api_path, download_and_process_binance_vision, download_and_process_binance_vision_daily

# from numora_quant.exchange import exchange

from numora_quant._quant_core_visual._1_data_n_research         import index
from numora_quant._quant_core_visual._2_strategy                import index
from numora_quant._quant_core_visual._3_backtest_n_optimizing   import index
from numora_quant._quant_core_visual._4_execution_n_paper_trade import index
from numora_quant._quant_core_visual._5_evaluation              import index

# from app.data.hype_api.user import user_filled_position 
# from app.data.hype_api.candle import historical_candles_snapshot_1D, all_mids


# from hyperliquid.utils import constants
# from app.data.hype_api._hype_utils import setup
# import json

# import pandas as pd

# address, info, exchange = setup(base_url=constants.MAINNET_API_URL, skip_ws=True)


fast_api = FastAPI()

# Fast API External
# @fast_api.get("/exchange/HYPE/user")
# async def get_user():
#     Data = user_filled_position()
    
#     return Data

# @fast_api.get("/exchange/HYPE/analytic/HYPE/Session/{date}")
# async def get_candle(date: str):
#     Data = historical_candles_snapshot_1D("HYPE", "1m", date)
#     return Data

# @fast_api.get("/exchange/HYPE/mids")
# async def get_mids():
#     Data = all_mids()
#     return Data

DATA_DIR = "numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data"

# Skema penangkap JSON dari Reflex
class UploadReceiverRequest(BaseModel):
    file_path: str
    symbol: str = "HYPEUSDT"
    exchange: str = "Binance"
    
@fast_api.post("/fast_api/upload_reciever")
async def upload_reciever(request: UploadReceiverRequest, background_tasks: BackgroundTasks):
    
    # Lempar path file DAN lokasi direktori tujuan ke background worker
    background_tasks.add_task(
        process_from_api_path, 
        request.file_path, 
        request.symbol, 
        request.exchange,
        DATA_DIR # Lempar dari root ke worker
        
    )
    
    return {"status": "success", "message": "Proses berjalan di background"}



# 1. Schema khusus penangkap instruksi Download
class DownloadVisionRequest(BaseModel):
    symbol: str
    interval: str = "1m"
    start_date: str
    end_date: str
    download_type: str  # Isinya "monthly" atau "daily"
    DATA_DIR:str
    derivative:str
    data_type:str


@fast_api.post("/fast_api/download_vision")
async def download_vision(request: DownloadVisionRequest, background_tasks: BackgroundTasks):
    """
    Menerima instruksi dari Reflex dan menjalankan download di Background Tasks FastAPI.
    """
    if request.download_type == "monthly":
        background_tasks.add_task(
            download_and_process_binance_vision,
            request.symbol, 
            request.interval, 
            request.start_date, 
            request.end_date, 
            request.DATA_DIR,
            request.derivative,
            request.data_type
        )
    else:
        background_tasks.add_task(
            download_and_process_binance_vision_daily,
            request.symbol, 
            request.interval, 
            request.start_date, 
            request.end_date, 
            request.DATA_DIR,
            request.derivative,
            request.data_type
        )
        
    return {
        "status": "success", 
        "message": f"Instruksi diterima! Sedang mengunduh data {request.download_type} untuk {request.symbol} di latar belakang."
    }

# @fast_api.get("/exchange/HYPE/Get_m_candle")
# async def TestCandle():
#     Data = info.candles_snapshot(symbol, timeframe, start, end)
#     return Data

# PENTING

# 2  kita tidak memilih terminal pada exchange, eksekusi exchange dilakukan pada page execution yang dapat dipilih user seperti Binance, Hyperliquid, atau lainnya.
# Jadi Fast API Internal ini sifatnya hanya sebagai "jembatan" untuk mengirim data dari backend ke frontend, bukan untuk mengeksekusi perintah trading.


app = rx.App(
    theme=rx.theme(
        appearance="dark", 
        accent_color="jade",
        panel_background="solid",
        radius="full"
        ), 
    
    api_transformer=fast_api,
    head_components=[
        rx.script(src="/plotly_events_fix.js"),   # tanpa ini klik pada grafik bisa diam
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