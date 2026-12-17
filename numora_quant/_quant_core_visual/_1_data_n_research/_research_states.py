import  reflex as rx
import  pandas as pd

import  plotly.graph_objects as go
# from    reflex_components_plotly.plotly import Point
from    datetime                        import date, timedelta

from ._data_states import Data_State_Parquete_Getter

# Import fungsi pembaca Parquet yang sudah kita buat sebelumnya
# from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.parquete_manager import read_daily_parquet    



class Research_State(rx.State):
    
    research_date           : str               = (date.today() - timedelta(days=2)).strftime("%Y-%m-%d")
    

    BTC_active_chart_ids    : list[str]         = ["chart_1", "chart_2"]
    BTC_chart_symbols       : dict[str, str]    = {"chart_1": "BTCUSDT" , "chart_2": "BTCUSDT"}
    BTC_chart_timeframes    : dict[str, str]    = {"chart_1": "1m"      , "chart_2": "1m"}
    BTC_chart_derivative    : dict[str, str]    = {"chart_1": "futures"  , "chart_2": "futures"}
    
    BTC_Year    : str = "2025"
    BTC_Month   : str = "1"
    BTC_Day     : str = "1"
    
    @rx.var
    def Research_Date_View(self)->str:
        return self.research_date
 
    @rx.event
    def set_date(self, new_date: str = ""):
        if(new_date == ""):
            new_date = (date.today() - timedelta(weeks=4)).strftime("%Y-%m-%d")
            
        self.research_date = new_date
        # from ._components.research_cmp.research_chart_cmp import BTC_Chart_State # Import statenya
        from ._components.research_cmp.research_chart_opt import Chart_State # Import statenya
        
        return [
            # BTC_Chart_State.fetch_btc_charts_session(),
            # BTC_Chart_State.fetch_btc_charts_monthly(LoadView=False),
            Chart_State.set_Monthly_DF() 
            ]
        # print(f"Tanggal Global Berubah ke: {self.research_date}")
    
    
    
    
    # kode dibawah akan dipindahkan ke component Chart
    @rx.var
    async def Candlestick_Data(self) -> go.Figure :
        # if not Data_State_Parquete_Getter.Session_Data:
        #     return go.Figure()
        
        Shared_Data_State = await self.get_state(Data_State_Parquete_Getter)
        
        try:
            
            df  = pd.DataFrame(Shared_Data_State.Session_Data) 
            
            fig = go.Figure(data=[go.Candlestick(
                x       = df['datetime_str'], 
                open    = df['open'],       
                high    = df['high'],       
                low     = df['low'],         
                close   = df['close'],     
                name    = "Daily"
            )])
            
            

            fig.update_layout(
                xaxis_rangeslider_visible   =False,
                
                template        = "plotly_dark",
                paper_bgcolor   ="#131722",
                plot_bgcolor    ="#131722",
                
                yaxis           = dict(side="right"),
                margin          = dict(l=20, r=50, t=20, b=20),
                clickmode       = "event+select" 
            )
            
            return fig
        
        except:
            return go.Figure()







# Tentukan ROOT DATA_DIR di sini agar bisa dilempar ke fungsi pembaca
# DATA_DIR = Path("numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data")

# class Research_State(rx.State):
#     Selected_Coin: str = "HYPEUSDT"
#     Selected_date:str = "2026-03-12"
    
#     target_month: str = "03"
#     target_year: str = "2026"
    
#     Selected_Month_Day_Data: list[dict] = []
#     clicked_unix_time_str: str = "Belum ada candle yang diklik"
#     is_loading_history: bool = False

#     # --- FUNGSI DIRECT READ: Menarik data LANGSUNG dari harddisk/Parquet ---
#     @rx.event
#     async def Get_Session_Data_Snapshot(self):
#         """
#         Sekarang fungsi ini tidak lagi menembak API, 
#         melainkan langsung membaca file Parquet ke dalam memori.
#         Pastikan format parameter 'date' adalah YYYY-MM-DD (Contoh: '2026-02-26')
#         """
#         self.is_loading_history = True
#         yield # Update UI agar animasi loading jalan

#         try:
#             # 1. Panggil fungsi baca Parquet (Sangat Cepat ⚡)
#             df = read_daily_parquet(data_dir=DATA_DIR, symbol=self.Selected_Coin, date_str=self.Selected_date)
            
#             # 2. Reflex State tidak bisa menyimpan objek Pandas Timestamp secara langsung.
#             # Jadi kita konversi kolom 'datetime' menjadi string ISO terlebih dahulu.
#             df['datetime_str'] = df['datetime'].astype(str)
            
#             # 3. Konversi DataFrame ke list of dictionary untuk disimpan di UI
#             self.Selected_Month_Day_Data = df.to_dict(orient="records")
            
#             print(f"✅ Berhasil menarik {len(df)} baris data {self.Selected_Coin} dari Parquet Lokal!")

#         except FileNotFoundError:
#             print(f"⚠️ Data Parquet untuk {self.Selected_Coin} pada {self.Selected_date} tidak ditemukan.")
#             self.Selected_Month_Day_Data = []
            
#         except Exception as exc:
#             print(f"❌ Error saat membaca Parquet: {exc}")
#             self.Selected_Month_Day_Data = []

#         finally:
#             self.is_loading_history = False
#             yield
 
#     # --- FUNGSI INTERAKSI KLIK ---
#     @rx.event
#     def handle_candle_click(self, points: list[Point]):
#         print(f"\n[DEBUG] Sinyal klik masuk! Data: {points}", flush=True)

#         if not points:
#             return
        
#         try:
#             clicked_time_str = getattr(points[0], "x", None)
            
#             if not clicked_time_str:
#                 self.clicked_unix_time_str = "Gagal membaca titik X"
#                 return
            
#             # Plotly mengembalikan string waktu, kita ubah kembali ke Unix ms
#             dt = pd.to_datetime(clicked_time_str)
#             unix_ms = int(dt.timestamp() * 1000)
            
#             self.clicked_unix_time_str = str(unix_ms)
#             print(f"[KLIK BERHASIL] 🎯 Candle: {clicked_time_str} -> Unix Time: {self.clicked_unix_time_str}", flush=True)

#         except Exception as e:
#             print(f"\n[ERROR KLIK] {e}", flush=True)
            
#     @rx.event
#     def PlotlyPrint(self):
#         print("\n[TEST PLOTLY] Kamu menekan tombol test klik chart!", flush=True)
#         self.clicked_unix_time_str = "PLOTLY KLIK!"
        
        
        
#     # --- RENDER CHART PLOTLY ---
#     @rx.var
#     def plotly_candle_chart(self) -> go.Figure:
#         if not self.Selected_Month_Day_Data:
#             return go.Figure()
            
#         df = pd.DataFrame(self.Selected_Month_Day_Data) 
        
#         # 1. Rakit objek Figure menggunakan nama kolom hasil standarisasi
#         fig = go.Figure(data=[go.Candlestick(
#             x=df['datetime_str'],  # Menggunakan string waktu yang sudah kita siapkan
#             open=df['open'],       # 👈 Kolom sudah distandarisasi
#             high=df['high'],       # 👈 Kolom sudah distandarisasi
#             low=df['low'],         # 👈 Kolom sudah distandarisasi
#             close=df['close'],     # 👈 Kolom sudah distandarisasi
#             name="Daily"
#         )])

#         # 2. Pengaturan Layout
#         fig.update_layout(
#             template="plotly_dark",
#             paper_bgcolor="#131722",
#             plot_bgcolor="#131722",
#             xaxis_rangeslider_visible=False,
#             yaxis=dict(side="right"),
#             margin=dict(l=20, r=50, t=20, b=20),
#             clickmode="event+select" 
#         )
        
#         return fig