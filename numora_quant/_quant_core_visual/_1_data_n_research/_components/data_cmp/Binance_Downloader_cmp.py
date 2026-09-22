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

class binance_downloader(rx.ComponentState):
    symbol: str = "BTCUSDT"
    
    selected_from_month: str = (date.today() - timedelta(weeks=4)).strftime("%Y-%m")
    selected_to_month:  str = (date.today() - timedelta(days=1)).strftime("%Y-%m")
    
    selected_from_date: str = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
    selected_to_date: str = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
    
    is_downloading: bool = False
    status_message: str = "Siap mengirim instruksi ke API."
    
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
    def set_selected_to_month(self, value:str):
        self.selected_to_month = value
        yield
        
    @rx.event
    def set_selected_from_date(self, value:str):
        self.selected_from_date = value
        yield
        
    @rx.event
    def set_selected_to_date(self, value:str):
        self.selected_to_date = value
        yield
        

        
    
    @rx.event
    async def fetch_monthly_data(self):
        self.is_downloading = True
        self.status_message = f"🔄 Mengirim instruksi Bulanan ke FastAPI..."
        yield 
        
        start_date = f"{self.selected_from_month}-01"
        end_date = f"{self.selected_to_month}-01"
        url = _backend_url("/fast_api/download_vision")
        
        async with httpx.AsyncClient() as client:
            try:
                response = await client.post(
                    url,
                    json={
                        "symbol": self.symbol,
                        "interval": "1m",
                        "start_date": start_date,
                        "end_date": start_date,
                        "download_type": "monthly",
                        "DATA_DIR": self.DATA_DIR_BASE,
                        "derivative": "spot" if self.isSpot else "futures",
                        "data_type": self.data_type # 💡 INJEKSI PARAMETER
                    },
                    timeout=10.0 
                )
                if response.status_code == 200:
                    self.status_message = "✅ Instruksi sukses dikirim! Cek terminal backend."
                else:
                    self.status_message = "❌ Gagal diproses API."
            except Exception as e:
                self.status_message = f"❌ Gagal koneksi: {str(e)}"

        self.is_downloading = False
        yield
        
    @rx.event
    async def fetch_monthly_dataSession(self):
        self.is_downloading = True
        self.status_message = f"🔄 Mengirim instruksi Bulanan ke FastAPI..."
        yield 
        
        start_date = f"{self.selected_from_month}-01"
        end_date = f"{self.selected_to_month}-01"
        url = _backend_url("/fast_api/download_vision")
        
        async with httpx.AsyncClient() as client:
            try:
                response = await client.post(
                    url,
                    json={
                        "symbol": self.symbol,
                        "interval": "1d",
                        "start_date": start_date,
                        "end_date": start_date,
                        "download_type": "monthly",
                        "DATA_DIR": self.DATA_DIR_BASE,
                        "derivative": "spot" if self.isSpot else "futures",
                        "data_type": self.data_type # 💡 INJEKSI PARAMETER
                    },
                    timeout=10.0 
                )
                if response.status_code == 200:
                    self.status_message = "✅ Instruksi sukses dikirim! Cek terminal backend."
                else:
                    self.status_message = "❌ Gagal diproses API."
            except Exception as e:
                self.status_message = f"❌ Gagal koneksi: {str(e)}"

        self.is_downloading = False
        yield

    # --- FUNGSI TEMBAK API (DAILY) ---
    @rx.event
    async def fetch_daily_data(self):
        self.is_downloading = True
        self.status_message = f"🔄 Mengirim instruksi Harian ke FastAPI..."
        yield
        
        url = _backend_url("/fast_api/download_vision")
        
        async with httpx.AsyncClient() as client:
            try:
                response = await client.post(
                    url, 
                    json={ 
                        "symbol"        : self.symbol,
                        "interval"      : "1m",
                        "start_date"    : self.selected_from_date,
                        "end_date"      : self.selected_from_date,
                        "download_type" : "daily",
                        "DATA_DIR"      : self.DATA_DIR_BASE,
                        "derivative"    : "spot" if self.isSpot else "futures",
                        "data_type"     : self.data_type # 💡 INJEKSI PARAMETER
                    },
                    timeout=10.0
                )
                if response.status_code == 200:
                    self.status_message = "✅ Instruksi sukses dikirim! API sedang mengunduh."
                else:
                    self.status_message = "❌ Gagal diproses API."
            except Exception as e:
                self.status_message = f"❌ Gagal koneksi: {str(e)}"

        self.is_downloading = False
        yield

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
                        rx.input(type="month", default_value=cls.selected_from_month, on_blur=cls.set_selected_from_month),
                        spacing="0"
                    ),
                    rx.vstack(
                        rx.text("to", size="1", color="gray"),
                        rx.input(type="month", default_value=cls.selected_to_month, on_blur=cls.set_selected_to_month),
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
                    color=rx.cond(cls.is_downloading, "yellow", "green"),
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