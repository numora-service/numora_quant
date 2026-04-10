import reflex as rx
import pandas as pd
import plotly.graph_objects as go
from pathlib import Path

# Sesuaikan import dengan struktur folder Anda
from numora_quant._quant_core_visual._1_data_n_research._research_states import Research_State
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.parquete_manager import read_daily_parquet  

DATA_DIR_BASE = Path("numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data")

# ==========================================
# 1. STATE KHUSUS UNTUK MESIN CHART BTC
# ==========================================
class BTC_Chart_State(rx.State):
    
    # PERBAIKAN: Gunakan List, JANGAN Dictionary! 
    btc_figures: list[go.Figure] = []
    is_loading: bool = False

    @rx.event
    async def fetch_btc_charts(self):
        self.is_loading = True
        yield
        
        global_state = await self.get_state(Research_State)
        target_date = global_state.research_date
        
        # Penampung sementara berbentuk list biasa
        new_figures_list = []
        
        for chart_id in global_state.BTC_active_chart_ids:
            sym   = global_state.BTC_chart_symbols[chart_id]
            deriv = global_state.BTC_chart_derivative[chart_id]
            tf    = global_state.BTC_chart_timeframes[chart_id]
            
            try:
                df = read_daily_parquet(
                    data_dir=DATA_DIR_BASE, 
                    symbol=sym, 
                    derivative=deriv, 
                    timeframe=tf, 
                    date_str=target_date
                )
                
                df['datetime_str'] = df['datetime'].astype(str)
                
                fig = go.Figure(data=[go.Candlestick(
                    x       = df['datetime_str'], 
                    open    = df['open'],       
                    high    = df['high'],       
                    low     = df['low'],         
                    close   = df['close'],     
                    name    = f"{sym} {deriv.upper()}"
                )])

                fig.update_layout(
                    title           = f"<b>{sym}</b> | {deriv.upper()} | {tf}",
                    template        = "plotly_dark",
                    paper_bgcolor   = "#131722",
                    plot_bgcolor    = "#131722",
                    yaxis           = dict(side="right"),
                    margin          = dict(l=20, r=50, t=50, b=20),
                    
                    xaxis_rangeslider_visible = False,
                )
                
                new_figures_list.append(fig)
                
            except Exception as e:
                print(f"Gagal memuat {chart_id}: {e}")
                
                error_fig = go.Figure()
                error_fig.update_layout(
                    title=f"⚠️ Data Kosong: {sym} {deriv} ({target_date})",
                    template="plotly_dark", paper_bgcolor="#131722", plot_bgcolor="#131722"
                )
                new_figures_list.append(error_fig)
                
        # Simpan list yang sudah jadi ke state
        self.btc_figures = new_figures_list
        self.is_loading = False
        yield


# ==========================================
# 2. FUNGSI RENDER SINGLE CHART
# ==========================================
# PERBAIKAN: Fungsi ini sekarang menerima 'fig' (go.Figure), bukan 'chart_id'
def render_single_btc_chart(fig: go.Figure) -> rx.Component:
    return rx.box(
        rx.plotly(
            data=fig,
            height="400px", 
            width="100%",
        ),
        border="1px solid #2b2b43",
        border_radius="10px",
        overflow="hidden"
    )

# ==========================================
# 3. KOMPONEN UTAMA (UI FRAGMENT)
# ==========================================
def research_BTC_chart_cmp() -> rx.Component:
    return rx.fragment(
        rx.vstack(
            rx.hstack(
                # rx.heading("Bitcoin Market Comparison", size="6"),
                rx.button(
                    "Muat Data Chart", 
                    on_click=BTC_Chart_State.fetch_btc_charts,
                    loading=BTC_Chart_State.is_loading,
                    color_scheme="cyan"
                ),
                justify="between",
                width="100%",
                margin_bottom="4"
            ),
            
            rx.grid(
                # PERBAIKAN: Looping langsung isi figur-nya, bukan ID-nya
                rx.foreach(
                    BTC_Chart_State.btc_figures,
                    render_single_btc_chart
                ),
                columns="1", 
                spacing="4",
                width="100%"
            )
        ),
        key="research_chart_cmp"
    )