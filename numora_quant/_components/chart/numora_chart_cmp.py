import reflex as rx
import pandas as pd
import plotly.graph_objects as go


class Analytic_State(rx.State):
    historical_chart: go.Figure = go.Figure()

    @rx.event
    def generate_historical_analysis(self):
        # 1. Data mentah dari API/Database-mu
        raw_data = [
            {"Time": 1771635599999, "o": 30.37, "c": 30.184, "h": 30.54, "l": 30.109, "Vol": 136750.17, "N": 7300},
            {"Time": 1771639199999, "o": 30.185, "c": 30.344, "h": 30.46, "l": 30.123, "Vol": 82633.82, "N": 4815},
        ]

        # 2. Masukkan ke Pandas DataFrame
        df = pd.DataFrame(raw_data)

        # 3. Ganti nama kolom agar standar dan rapi
        df = df.rename(columns={
            "Time": "time",
            "o": "open",
            "h": "high",
            "l": "low",
            "c": "close",
            "Vol": "volume",
            "N": "trades"
        })

        # 4. KUNCI UTAMA: Ubah Unix ms menjadi Datetime
        # Parameter unit='ms' sangat penting karena datamu menggunakan 13 digit
        df['time'] = pd.to_datetime(df['time'], unit='ms')

        # Opsional: Jika kamu ingin menyesuaikan ke zona waktu lokalmu (WITA / Asia/Makassar)
        # df['time'] = df['time'].dt.tz_localize('UTC').dt.tz_convert('Asia/Makassar')

        # 5. Buat Candlestick Plotly
        fig = go.Figure(data=[go.Candlestick(
            x=df['time'],
            open=df['open'],
            high=df['high'],
            low=df['low'],
            close=df['close'],
            name='HYPE'
        )])

        # 6. Kustomisasi Tampilan Dark Mode
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#131722",
            plot_bgcolor="#131722",
            margin=dict(l=20, r=20, t=20, b=20),
            xaxis_rangeslider_visible=False,
            yaxis=dict(side="right")
        )

        self.historical_chart = fig

def Numora_Chart() -> rx.Component:
    return rx.center(
        rx.vstack(
            # --- 1. HEADER (Judul & Kontrol) ---
            rx.hstack(
                rx.vstack(
                    rx.heading("Numora Quant Analysis", size="6", color="white"),
                    rx.text("Historical OHLCV - HYPE", color="gray", size="2"),
                    align_items="start",
                    spacing="1"
                ),
                rx.spacer(), # Mendorong tombol ke ujung kanan
                rx.button(
                    rx.icon("refresh-cw", size=16),
                    "Load History", 
                    on_click=Analytic_State.generate_historical_analysis,
                    variant="surface",
                    color_scheme="cyan",
                    cursor="pointer",
                ),
                width="100%",
                padding_bottom="1em",
                align_items="center",
            ),
            
            # --- 2. WADAH GRAFIK PLOTLY ---
            rx.box(
                # Memanggil grafik dari Global State
                rx.plotly(
                    data=Analytic_State.historical_chart,
                    height="100%", 
                    width="100%",
                ),
                width="100%",
                height="65vh", # Tinggi chart proporsional (65% dari tinggi layar)
                background_color="#131722", # Warna background chart area
                border_radius="8px",
                border="1px solid #2b2b43", # Garis batas tipis ala TradingView
                overflow="hidden", 
            ),
            
            # Pengaturan layout untuk isi vstack
            width="100%",
            max_width="1400px", # Maksimal lebar agar tidak terlalu meleber di layar besar
            padding="2em",
            spacing="4",
        ),
        
        # Pengaturan untuk layar utama (rx.center)
        background_color="#0b0e14",
        width="100%",
        height="100%", # Fleksibel mengikuti parent container
        min_height="80vh", # Minimal tinggi layar
        align_items="start", # Agar konten menempel ke atas, tidak di tengah-tengah vertikal
    )