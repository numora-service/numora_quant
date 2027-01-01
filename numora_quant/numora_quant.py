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
from numora_quant._quant_core_calculation._1_data_n_research.io.sync_service import (
    FUNDING,
    OPEN_INTEREST,
    OPTION_GEX,
    TRADES,
    JobBoard,
    run_download_job,
    run_funding_job,
    run_metrics_job,
    run_option_job,
    run_trades_job,
    supports_timeframe,
    validate_data_request,
    validate_request,
)

from numora_quant._quant_core_visual._1_data_n_research         import index
from numora_quant._quant_core_visual._2_strategy                import index
from numora_quant._quant_core_visual._3_backtest_n_optimizing   import index
from numora_quant._quant_core_visual._4_execution_n_paper_trade import index
from numora_quant._quant_core_visual._5_evaluation              import index


fast_api = FastAPI()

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


# Papan tugas unduh candle. Disimpan di memori proses ini, jadi isinya hilang saat backend dimatikan.
download_jobs = JobBoard()


@fast_api.post("/fast_api/download_vision")
async def download_vision(request: DownloadVisionRequest, background_tasks: BackgroundTasks):
    """
    Menerima instruksi dari Reflex dan menjalankan download di Background Tasks FastAPI.

    Candle (klines) sampai 1d dikerjakan `sync_klines`: checksum arsip dicek, data rusak ditolak,
    dan hasilnya bisa dibaca lewat `/fast_api/download_status`. Transaksi (aggTrades), open interest,
    gamma opsi, dan funding dikerjakan `sync_trades`, `sync_metrics`, `sync_gex`, dan `sync_funding`
    dengan cara yang sama; untuk tiga yang terakhir `download_type` "full" berarti "unduh semua yang
    terbit, di luar holdout". Candle di atas 1d tetap memakai fungsi lama di `parquete_manager`.
    """
    if request.data_type == "klines" and supports_timeframe(request.interval):
        try:
            job = validate_request(
                request.symbol, request.interval, request.start_date, request.end_date,
                request.derivative, request.download_type,
            )
        except ValueError as exc:
            return {"status": "rejected", "message": str(exc)}
        if not download_jobs.start(job):
            return {"status": "busy", "job": job, "message": f"Unduhan {job} masih berjalan. Tunggu sampai selesai."}
        background_tasks.add_task(
            run_download_job,
            download_jobs,
            job,
            request.DATA_DIR,
            request.symbol.strip().upper(),
            request.interval,
            request.start_date,
            request.end_date,
            derivative=request.derivative.lower(),
            period=request.download_type,
        )
        return {"status": "success", "job": job, "message": f"Unduhan {job} dimulai."}

    if request.data_type in (TRADES, OPEN_INTEREST, OPTION_GEX, FUNDING):
        # Per hari UTC (funding: per bulan), checksum dicek, hari yang sudah ada dilewati.
        try:
            job = validate_data_request(
                request.symbol, request.data_type, request.start_date, request.end_date,
                request.derivative, request.download_type,
            )
        except ValueError as exc:
            return {"status": "rejected", "message": str(exc)}
        if not download_jobs.start(job):
            return {"status": "busy", "job": job, "message": f"Unduhan {job} masih berjalan. Tunggu sampai selesai."}
        name = request.symbol.strip().upper()
        if request.data_type == TRADES:
            background_tasks.add_task(
                run_trades_job, download_jobs, job, request.DATA_DIR, name, request.start_date, request.end_date,
                derivative=request.derivative.lower(), period=request.download_type,
            )
        else:
            runner = {OPEN_INTEREST: run_metrics_job, OPTION_GEX: run_option_job, FUNDING: run_funding_job}
            background_tasks.add_task(
                runner[request.data_type], download_jobs, job, request.DATA_DIR, name,
                request.start_date, request.end_date, period=request.download_type,
            )
        return {"status": "success", "job": job, "message": f"Unduhan {job} dimulai."}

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


@fast_api.get("/fast_api/download_status")
async def download_status(job: str):
    """Keadaan satu unduhan candle: running, done, atau failed, beserta ringkasan hasilnya."""
    status = download_jobs.get(job)
    if status is None:
        return {"job": job, "state": "unknown", "ok": False, "message": "Tugas tidak ditemukan (backend mungkin baru dinyalakan ulang)."}
    return status

# PENTING

# 2  kita tidak memilih terminal pada exchange, eksekusi exchange dilakukan pada page execution yang dapat dipilih user seperti Binance atau lainnya.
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
        # Chart live halaman Execution: TradingView Lightweight Charts 5.4.0 (build production, Apache-2.0)
        # dan pembungkusnya. Disimpan di assets/ supaya aplikasi tidak bergantung pada CDN.
        rx.script(src="/lightweight_chart.js"),
        rx.script(src="/numora_live_chart.js"),
        ],
    style={
        "*:focus":{
            "outline": "none"
        },
    },
)
    
