import asyncio
import os
import reflex as rx
import httpx 
from datetime import date, timedelta


def _backend_url(path: str) -> str:
    """Build URL ke FastAPI internal lewat env var (Tahap 5).

    Default ke localhost:8000 untuk dev. Set FASTAPI_INTERNAL_BASE_URL
    pada deployment production.
    """
    base = os.environ.get("FASTAPI_INTERNAL_BASE_URL", "http://localhost:8000")
    return f"{base.rstrip('/')}/{path.lstrip('/')}"

POLL_SECONDS = 1.0
MAX_POLL_SECONDS = 3 * 60 * 60


async def _send_download(state, interval: str, period: str, start_date: str, end_date: str):
    """Kirim instruksi unduh ke FastAPI, lalu pantau sampai selesai dan tampilkan hasilnya.

    Dipanggil dari event latar (`background=True`), jadi state hanya diubah di dalam `async with state`
    dan tampilan tetap bisa dipakai selama unduhan berjalan.
    """
    async with state:
        if state.is_downloading:
            return
        state.is_downloading = True
        state.download_state = "running"
        state.status_message = f"🔄 Mengirim instruksi {interval} ({period}) ke FastAPI..."
        payload = {
            "symbol": state.symbol,
            "interval": interval,
            "start_date": start_date,
            "end_date": end_date,
            "download_type": period,
            "DATA_DIR": state.DATA_DIR_BASE,
            "derivative": "spot" if state.isSpot else "futures",
            "data_type": state.data_type,  # 💡 INJEKSI PARAMETER
        }

    result_state, message = "failed", "❌ Gagal diproses API."
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(_backend_url("/fast_api/download_vision"), json=payload, timeout=10.0)
            body = response.json() if response.status_code == 200 else {}
            job = body.get("job")
            if response.status_code != 200:
                message = f"❌ Gagal diproses API (HTTP {response.status_code})."
            elif body.get("status") != "success":
                message = f"❌ {body.get('message', 'Instruksi ditolak.')}"
            elif not job:
                # aggTrades masih lewat jalur lama yang tidak melaporkan hasil.
                result_state, message = "done", "✅ Instruksi sukses dikirim! Cek terminal backend."
            else:
                result_state, message = await _wait_for_job(state, client, job)
    except Exception as e:
        message = f"❌ Gagal koneksi: {str(e)}"

    async with state:
        state.is_downloading = False
        state.download_state = result_state
        state.status_message = message


async def _wait_for_job(state, client: httpx.AsyncClient, job: str) -> tuple[str, str]:
    """Tanya status unduhan tiap detik. Mengembalikan (keadaan akhir, pesan untuk ditampilkan)."""
    waited = 0.0
    last_message = ""
    while waited < MAX_POLL_SECONDS:
        response = await client.get(_backend_url("/fast_api/download_status"), params={"job": job}, timeout=10.0)
        status = response.json() if response.status_code == 200 else {}
        current, text = status.get("state"), status.get("message", "")
        if current == "running":
            if text != last_message:
                last_message = text
                async with state:
                    state.status_message = f"🔄 {text}"
            await asyncio.sleep(POLL_SECONDS)
            waited += POLL_SECONDS
            continue
        if current == "done":
            return ("done", f"✅ {text}") if status.get("ok") else ("warning", f"⚠️ {text}")
        return "failed", f"❌ {text or 'Status unduhan tidak bisa dibaca.'}"
    return "warning", f"⚠️ Unduhan {job} masih berjalan di backend. Pantau lewat terminal backend."


class binance_downloader(rx.ComponentState):
    symbol: str = "BTCUSDT"
    
    selected_from_month: str = (date.today() - timedelta(weeks=4)).strftime("%Y-%m")
    selected_to_month:  str = (date.today() - timedelta(days=1)).strftime("%Y-%m")
    
    # Baris "Monthly 1D" punya isian sendiri, supaya yang diunduh sama dengan yang tertulis di barisnya.
    selected_from_month_1d: str = (date.today() - timedelta(weeks=4)).strftime("%Y-%m")
    selected_to_month_1d: str = (date.today() - timedelta(days=1)).strftime("%Y-%m")

    selected_from_date: str = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
    selected_to_date: str = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
    
    is_downloading: bool = False
    status_message: str = "Siap mengirim instruksi ke API."
    # running / done / warning / failed: menentukan warna pesan status
    download_state: str = "done"
    
    DATA_DIR_BASE: str = "numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data"

    isSpot: bool = False
    
    # 💡 FITUR BARU: Penentu Jenis Data (Default: klines)
    data_type: str = "klines"

    # --- FUNGSI TEMBAK API (MONTHLY) ---
    
    @rx.event
    def set_symbol(self, value: str):
        self.symbol = value.strip().upper()
        yield
        
    @rx.event
    def set_isSpot(self, value:bool):
        self.isSpot = value
        yield
    
    @rx.event
    def set_data_type(self, value:str):
        self.data_type = value
        yield
    
    @rx.event
    def set_selected_from_month(self, value:str):
        self.selected_from_month = value
        yield
    
    @rx.event
    def set_selected_to_month(self, value:str):
        self.selected_to_month = value
        yield
        
    @rx.event
    def set_selected_from_month_1d(self, value:str):
        self.selected_from_month_1d = value
        yield

    @rx.event
    def set_selected_to_month_1d(self, value:str):
        self.selected_to_month_1d = value
        yield
        
    @rx.event
    def set_selected_from_date(self, value:str):
        self.selected_from_date = value
        yield
        
    @rx.event
    def set_selected_to_date(self, value:str):
        self.selected_to_date = value
        yield
        

        
    
    @rx.event(background=True)
    async def fetch_monthly_data(self):
        async with self:
            start_date = f"{self.selected_from_month}-01"
            end_date = f"{self.selected_to_month}-01"
        await _send_download(self, "1m", "monthly", start_date, end_date)

    @rx.event(background=True)
    async def fetch_monthly_dataSession(self):
        async with self:
            start_date = f"{self.selected_from_month_1d}-01"
            end_date = f"{self.selected_to_month_1d}-01"
        await _send_download(self, "1d", "monthly", start_date, end_date)

    # --- FUNGSI TEMBAK API (DAILY) ---
    @rx.event(background=True)
    async def fetch_daily_data(self):
        async with self:
            start_date = self.selected_from_date
            end_date = self.selected_to_date
        await _send_download(self, "1m", "daily", start_date, end_date)

    @classmethod
    def get_component(cls, **props):
        return rx.box(
            rx.vstack(
                rx.heading("Data Downloader", size="6"),
                
                # --- SYMBOL & MARKET TYPE INPUT ---
                rx.hstack(
                    rx.text("Symbol:", font_weight="bold", width="80px"),
                    rx.input(
                        type="text",
                        default_value=cls.symbol,
                        on_blur=cls.set_symbol,
                        width="150px"
                    ), 
                    
                    # Spacer untuk memisahkan
                    rx.box(width="20px"),
                    
                    # TOGGLE SPOT / FUTURES
                    rx.text("Futures", size="2", color=rx.cond(cls.isSpot, "gray", "white"), font_weight=rx.cond(cls.isSpot, "normal", "bold")),
                    rx.switch(
                        checked=cls.isSpot, 
                        on_change=cls.set_isSpot, 
                        color_scheme="cyan",
                        cursor="pointer"
                    ),
                    rx.text("Spot", size="2", color=rx.cond(cls.isSpot, "white", "gray"), font_weight=rx.cond(cls.isSpot, "bold", "normal")),
                    
                    rx.box(width="20px"),
                    
                    # 💡 FITUR BARU: Dropdown Data Type (Sangat rapi di sebelah Spot/Futures)
                    rx.select(
                        ["klines", "aggTrades"],
                        value=cls.data_type,
                        on_change=cls.set_data_type,
                        width="120px"
                    ),
                    
                    align="center",
                    margin_bottom="4"
                ),
                 
                # --- MONTHLY SECTION ---
                rx.hstack(
                    rx.text("Monthly:", font_weight="bold", width="80px"),
                    rx.vstack(
                        rx.text("from", size="1", color="gray"),
                        rx.input(type="month", default_value=cls.selected_from_month, on_blur=cls.set_selected_from_month),
                        spacing="0"
                    ),
                    rx.vstack(
                        rx.text("to", size="1", color="gray"),
                        rx.input(type="month", default_value=cls.selected_to_month, on_blur=cls.set_selected_to_month),
                        spacing="0"
                    ),
                    rx.button("Get Month Data", on_click=cls.fetch_monthly_data, loading=cls.is_downloading, color_scheme="cyan"),
                    align="end", spacing="3",
                ),
                
                # --- MONTHLY 1D SECTION ---
                rx.hstack(
                    rx.text("Monthly 1D:", font_weight="bold", width="80px"),
                    rx.vstack(
                        rx.text("from", size="1", color="gray"),
                        rx.input(type="month", default_value=cls.selected_from_month_1d, on_blur=cls.set_selected_from_month_1d),
                        spacing="0"
                    ),
                    rx.vstack(
                        rx.text("to", size="1", color="gray"),
                        rx.input(type="month", default_value=cls.selected_to_month_1d, on_blur=cls.set_selected_to_month_1d),
                        spacing="0"
                    ),
                    rx.button("Get Month Data", on_click=cls.fetch_monthly_dataSession, loading=cls.is_downloading, color_scheme="cyan"),
                    align="end", spacing="3",
                ),
                
                # --- DAILY SECTION ---
                rx.hstack(
                    rx.text("Daily:", font_weight="bold", width="80px"),
                    rx.vstack(
                        rx.text("from", size="1", color="gray"),
                        rx.input(type="date", default_value=cls.selected_from_date, on_blur=cls.set_selected_from_date),
                        spacing="0"
                    ),
                    rx.vstack(
                        rx.text("to", size="1", color="gray"),
                        rx.input(type="date", default_value=cls.selected_to_date, on_blur=cls.set_selected_to_date),
                        spacing="0"
                    ),
                    rx.button("Get Date Data", on_click=cls.fetch_daily_data, loading=cls.is_downloading, color_scheme="blue"),
                    align="end", spacing="3"
                ),
                
                # --- STATUS MESSAGE ---
                rx.text(
                    cls.status_message, 
                    color=rx.match(
                        cls.download_state,
                        ("running", "yellow"),
                        ("warning", "orange"),
                        ("failed", "tomato"),
                        "green",
                    ),
                    max_width="520px",
                    font_weight="bold",
                    margin_top="10px"
                ),
                
                spacing="4",
                align_items="start"
            ),
            padding="20px",
            border="1px solid #2b2b43",
            border_radius="10px",
            background="#131722",
            width="fit-content"
        )