import reflex as rx
import httpx
import pandas as pd
import plotly.graph_objects as go # 👈 Pastikan ini di-import
from reflex.components.plotly.plotly import Point # 👈 Tambahkan ini di atas!

class Data_State(rx.State):
    Selected_Coin: str = "HYPE"
    target_month: str = "03"
    target_year: str = "2026"
    # Disini berfungsi untuk memetakan data yang sudah diambil oleh API
   