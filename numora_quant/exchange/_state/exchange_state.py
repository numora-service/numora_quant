import reflex as rx
import pandas as pd
import plotly.graph_objects as go
# Panggil API Hyperliquid lama kamu
# from app.data.hype_api.candle import candles_snapshot 

# current_path = rx.State.router.page.raw_path

class Exchange_State(rx.State):
    """Memori pusat untuk seluruh halaman Numora_Quant"""
    ticker: str = "HYPE"
    raw_data: list = []
    selected_exchange: str = ""

    # def select_exchange(self, current_path:str ,name: str):
    #     # Simpan nama exchange yang diklik
    #     self.selected_exchange = name
    #     # Langsung pindah ke halaman terminal!
    #     return rx.redirect(f"{current_path}/{self.selected_exchange}")

    # def fetch_data(self):
    #     try:
    #         self.raw_data = candles_snapshot(self.ticker, "1h", "2026-02-21") 
    #     except Exception as e:
    #         print(f"Error fetching data: {e}")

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