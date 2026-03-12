import reflex as rx
import httpx
import pandas as pd
import plotly.graph_objects as go # 👈 Pastikan ini di-import
from reflex.components.plotly.plotly import Point # 👈 Tambahkan ini di atas!

class Analytic_State(rx.State):
    Selected_Coin: str = "HYPE"
    target_month: str = "03"
    target_year: str = "2026"
    
    Selected_Month_Day_Data: list[dict] = []
    clicked_unix_time_str: str = "Belum ada candle yang diklik"
    is_loading_history: bool = False

    # --- PERBAIKAN: @rx.var sekarang mereturn go.Figure ---
   

    # --- FUNGSI HTTPX: Menarik data dari FastAPI bawaan Reflex ---
    @rx.event
    async def Get_Session_Data_Snapshot(self, date:str):
        self.is_loading_history = True
        yield

        target_url = f"http://0.0.0.0:8000/exchange/HYPE/analytic/{self.Selected_Coin}/Session/{date}"
        # print(f"Mencoba menarik data dari: {target_url}")

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(target_url)
                response.raise_for_status() 
                
                # 1. Tangkap seluruh JSON dari backend (Bentuknya: dict)
                result:dict = response.json()
                
                # 2. Ekstrak HANYA list candle-nya dari key "data"
                # Jika "data" kosong/tidak ada, gunakan list kosong [] sebagai pengaman
                Get_Data    = result.get("data", [])
                self.Selected_Month_Day_Data = Get_Data
                
                # 3. Ekstrak status Parquet untuk terminal (Opsional tapi sangat keren)
                is_parquet = result.get("isParquet", False)
                sumber_data = "Lokal (Parquet ⚡)" if is_parquet else "Hyperliquid (API 🌐)"
                
                print(f"Berhasil menarik {len(self.Selected_Month_Day_Data)} data dari {sumber_data}!")

        except Exception as exc:
            print(f"Error fetch daily API: {exc}")
            self.Selected_Month_Day_Data = []

        finally:
            self.is_loading_history = False
            yield
 

    @rx.event
    def handle_candle_click(self, points: list[Point]): # 👈 Pakai tipe data resmi Plotly
        print(f"\n[DEBUG] Sinyal klik masuk! Data: {points}", flush=True)

        if not points:
            return
        
        try:
            # Menggunakan .x karena ini adalah Object Point Reflex, bukan Dictionary!
            clicked_time_str = getattr(points[0], "x", None)
            
            if not clicked_time_str:
                self.clicked_unix_time_str = "Gagal membaca titik X"
                return
            
            # Konversi string waktu menjadi Unix ms
            dt = pd.to_datetime(clicked_time_str)
            unix_ms = int(dt.timestamp() * 1000)
            
            # Simpan ke UI
            self.clicked_unix_time_str = str(unix_ms)
            
            print(f"[KLIK BERHASIL] 🎯 Candle: {clicked_time_str} -> Unix Time: {self.clicked_unix_time_str}", flush=True)

        except Exception as e:
            print(f"\n[ERROR KLIK] {e}", flush=True)
            
            
    @rx.event
    def PlotlyPrint(self):
        print("\n[TEST PLOTLY] Kamu menekan tombol test klik chart!", flush=True)
        self.clicked_unix_time_str = "PLOTLY KLIK!"
        
    @rx.var
    def plotly_candle_chart(self) -> go.Figure:
        # Jika data masih kosong, kembalikan chart kosong yang aman
        if not self.Selected_Month_Day_Data:
            return go.Figure()
            
        df = pd.DataFrame(self.Selected_Month_Day_Data) # Pastikan kita mengambil dari key "data" yang benar
        
        # Biarkan dalam format datetime murni agar sumbu X Plotly otomatis menyesuaikan
        df['datetime'] = pd.to_datetime(df['Time'], unit='ms')
 
        # 1. Rakit objek Figure
        fig = go.Figure(data=[go.Candlestick(
            x=df['datetime'],
            open=df['o'],
            high=df['h'],
            low=df['l'],
            close=df['c'],
            name="Daily"
        )])

        # 2. Pindahkan pengaturan layout (warna/margin) ke sini
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#131722",
            plot_bgcolor="#131722",
            xaxis_rangeslider_visible=False,
            yaxis=dict(side="right"),
            margin=dict(l=20, r=50, t=20, b=20),
            clickmode="event+select" # 👈 WAJIB ADA AGAR BISA DIKLIK!
        )
        
        return fig # 👈 Sekarang Reflex akan menerima objek yang benar!