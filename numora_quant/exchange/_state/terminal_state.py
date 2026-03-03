import reflex as rx
import pandas as pd
import plotly.graph_objects as go
from datetime import datetime
from app.data.hype_api.candle import candles_snapshot 
from ...base_state import State 

class TerminalState(State):
    ticker: str = "HYPE"
    raw_data: list = []
    selected_date: str = datetime.today().strftime('%Y-%m-%d') 
     
    # user: = ""
    
    # --- INGATAN BARU UNTUK CHART 5 MENIT ---
    raw_data_5m: list = []
    selected_candle_time: str = "" 

    def set_selected_date(self, date: str):
        self.selected_date = date

    def fetch_data(self):
        try:
            self.raw_data = candles_snapshot(self.ticker, "1h", self.selected_date)
            # Reset data 5m agar bersih saat tanggal diganti
            self.raw_data_5m = []
            self.selected_candle_time = ""
        except Exception as e:
            print(f"Error fetching data: {e}")

    # --- FUNGSI BARU: MENANGKAP KLIK DARI GRAFIK ---
    # --- FUNGSI KLIK YANG SUPER AMAN ---
    def handle_click(self, points: list[dict]):
        if not points:
            return
        
        try:
            # 1. Tangkap string X-axis (Time) dari candle yang diklik
            clicked_time_str = points[0].get("x")
            if not clicked_time_str:
                return
            
            # 2. Simpan ke memori agar UI bisa membacanya
            self.selected_candle_time = str(clicked_time_str)
            
            # 3. Cetak ke terminal VS Code
            print(f"\n[PROTOTYPE DEBUG] 🎯 Kamu mengklik candle jam: {self.selected_candle_time}")
            
            # Kosongkan data 5m untuk sementara karena backend belum siap
            self.raw_data_5m = [] 

        except Exception as e:
            print(f"\n[ERROR KLIK] {e}")
    
    

    # --- CHART 1 JAM (TETAP SAMA) ---
    @rx.var
    def candlestick_chart(self) -> go.Figure:
        if not self.raw_data:
            return go.Figure(layout=dict(template="plotly_dark", paper_bgcolor="#131722", plot_bgcolor="#131722"))
        
        df = pd.DataFrame(self.raw_data)
        fig = go.Figure(data=[go.Candlestick(
            x=df['Time'], open=df['O'], high=df['H'], low=df['L'], close=df['C'], name=self.ticker
        )])
        if not df.empty:
            fig.add_hline(y=df.iloc[0]['O'], line_dash="dash", line_color="#00FFFF", annotation_text="Daily Open")
        fig.update_layout(template="plotly_dark", paper_bgcolor="#131722", plot_bgcolor="#131722", xaxis_rangeslider_visible=False)
        return fig

    # --- CHART BARU KHUSUS 5 MENIT ---
    @rx.var
    def candlestick_chart_5m(self) -> go.Figure:
        fig = go.Figure(layout=dict(template="plotly_dark", paper_bgcolor="#131722", plot_bgcolor="#131722"))
        
        # Jika sudah ada candle yang diklik, tampilkan string-nya dengan warna Cyan
        if self.selected_candle_time:
            teks_tampil = f"Data Time yang ditangkap:<br><br><b style='color:#00FFFF; font-size:24px;'>{self.selected_candle_time}</b><br><br>Gunakan string ini untuk update backend candle.py"
        # Jika belum diklik, tampilkan instruksi awal
        else:
            teks_tampil = "Klik salah satu candle 1H di atas untuk melihat string Time-nya"

        fig.add_annotation(text=teks_tampil, showarrow=False, font=dict(color="gray", size=18))
        fig.update_xaxes(visible=False)
        fig.update_yaxes(visible=False)
        
        fig.update_layout(margin=dict(l=20, r=20, t=20, b=20))
        return fig