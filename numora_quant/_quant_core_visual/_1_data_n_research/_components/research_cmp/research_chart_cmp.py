# import reflex as rx
# import pandas as pd
# import plotly.graph_objects as go
# from   reflex.components.plotly.plotly import Point 

# from datetime import datetime, timedelta        

# from pathlib import Path
# import numpy as np

# # Sesuaikan import dengan struktur folder Anda
# from numora_quant._quant_core_visual._1_data_n_research._research_states import Research_State

# from .research_calendar_cmp import CalendarViewState

# # IMPORT TAMBAHAN: Pastikan fungsi-fungsi baru Anda di-import di sini
# from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.parquete_manager import (
#     read_daily_parquet,

# )

# from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_cmp_helper.tpovp import (
#     generate_volume_profile,
#     generate_developing_vp
# )

# from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_cmp_helper.TPO import (
#     generate_tpo,
#     generate_developing_tpo,
#     generate_tpo2,
#     generate_developing_tpo2,
    
# )

# # Sesuaikan dengan path folder data Anda
# DATA_DIR_BASE = Path("numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data")

# # --- KONFIGURASI TPO GAYA TRADINGVIEW ---
# TPO_TICKS_PER_ROW = 1000
# TPO_VALUE_AREA_PERCENT = 70
# TPO_BLOCK_SIZE = "30min"


# # ==========================================
# # 1. STATE KHUSUS UNTUK MESIN CHART BTC
# # ==========================================

# # class Chart_State(rx.state):
    

# class BTC_Chart_State(rx.State):
    
#     btc_figures_season          :   list[go.Figure] = []
#     btc_figures_monthly         :   go.Figure = go.Figure()
    
#     is_loading                  :   bool            = False
#     is_loading_monthly          :   bool            = False
    
#     selected_time_frame         :   str             = "1min"
    
#     #[{'x': '2025-03-03 08:00', 'y': 90207.35, 'curveNumber': 0, 'pointNumber': 2, 'pointIndex': 2}] jika di Point
#     session_selection           :   str           = "Not Selected"
#     session_point_index           :   int           = 0
    
#     @rx.var
#     def session_point_index_selected(self) -> list[int]:
#         return [self.session_point_index]
    
#     @rx.event
#     def set_selected_time_frame(self, tf_str:str = "1m"):
#         self.selected_time_frame = tf_str
        
#         return BTC_Chart_State.fetch_btc_charts_session
    
#     @rx.event
#     def set_hoper(self, points: list[Point]): # 👈 Pakai tipe data resmi Plotly
#         clicked_time_str = str(points[0]["x"]).split()[0]
#         clicked_time_point = int(points[0]["pointIndex"])
#         self.session_point_index = int(clicked_time_point)
        
#         # return Research_State.set_date(clicked_time_str)
    
#     @rx.event
#     def set_session_selection(self, points: list[Point]): # 👈 Pakai tipe data resmi Plotly
#         print(f"\n[DEBUG] Sinyal klik masuk! Data: {points}", flush=True)

#         clicked_time_str = str(points[0]["x"]).split()[0] 
#         clicked_time_point = int(points[0]["pointIndex"])
        
        
#         self.session_point_index = clicked_time_point
     

#         return CalendarViewState.set_view_date("day", clicked_time_point + 1)
         
         
#     @rx.event
#     async def fetch_btc_charts_monthly(self, LoadView:bool = True):
        
#         # pada fitur Charting
#         # buat Combined Session Charting
#         # buat Session Charting
#         # buatkan juga figure management
        
#         self.is_loading_monthly = LoadView
#         yield
        
#         research_state              = await self.get_state(Research_State)
#         target_date                 = research_state.research_date.rsplit("-", 1)[0] + "-01"  # Ambil tahun-bulan dan set hari ke "01"
            
#         new_btc_figures_monthly     = go.Figure()
        
#         sym   = research_state.BTC_chart_symbols["chart_1"]
#         deriv = "futures"
#         tf    = "1d"
        
#         try:
#             fig = go.Figure()
            
#             df_1d = read_daily_parquet(
#                         data_dir=DATA_DIR_BASE, 
#                         symbol=sym, derivative=deriv, 
#                         timeframe=tf, date_str=target_date
#                     )
            
#             fig.add_trace(
#                     go.Candlestick(
#                         x       = df_1d['datetime'], 
#                         open    = df_1d['open'],    high    = df_1d['high'], 
#                         low     = df_1d['low'],     close   = df_1d['close'], 
                        
#                         name="_",
                       
#                         #style
#                         increasing_line_color='#26A69A', 
#                         decreasing_line_color='#EF5350',
#                         increasing=dict(line=dict(width=1)),
#                         decreasing=dict(line=dict(width=1)),
                        
#                         hoverlabel=dict(
#                             bgcolor="rgba(0, 0, 0, 0)", 
#                             bordercolor="rgba(255, 255, 255, 0)", 
#                             font_color= "rgba(255, 255, 255, 0)",
#                             font_size=1, 
#                             font_family="Arial",
#                             showarrow=False,
                            
#                             ),
#                         showlegend=False,
#                         # hoverinfo='skip',
#                         # selectedpoints=self.session_point_index_selected
                        
#                         # selectedpoints=[],  
                        
#             )),
            
#             fig.add_trace(
#                     go.Scatter(
#                         x=df_1d['datetime'], 
#                         y=df_1d['high'], 
#                         mode='markers',
#                         marker=dict(
#                             size=15,
#                             color='rgba(255, 255, 255, 0.4)', 
#                             symbol='star-dot',
#                         ),
                        
#                         selectedpoints=self.session_point_index_selected,  
                        
#                         unselected=dict(marker=dict(opacity=0)), # Titik yang tidak dipilih menjadi redup
                  
#                         hoveron='points', 
#                         hoverinfo='skip', # Tampilkan harga Close di tooltip
#                         showlegend=False
#                     )
#                 )
            
#             fig.update_layout(
#                     # title=f"<b>{sym}</b> | {deriv.upper()} | {tf} | TPO Overlay",
#                     # Styling
#                     template="plotly_dark", paper_bgcolor="#131722", plot_bgcolor="#131722",
#                     margin=dict(l=0, r=30, t=0, b=0), 
#                     xaxis_rangeslider_visible=False,
#                     yaxis=dict(side="right"),
#                     hovermode = "x",
#                     clickmode = "select+event",
                    

#             )
            
#             fig.update_xaxes(
#                     showspikes=True,
#                     spikecolor='rgba(234, 234, 234, 0.5)',
#                     spikethickness=1,
#                     spikemode="across", # Garis menembus seluruh area chart
#                     spikedash="5px",
#                     spikesnap="cursor",
#             ),

#             # Tambahkan garis bantu (Spikes) pada sumbu Y
#             fig.update_yaxes(
#                 showspikes=True,
#                 spikecolor='rgba(234, 234, 234, 0.5)',
#                 spikethickness=1,
#                 spikemode="across",
#                 spikedash="5px",
#                 spikesnap="cursor"
#             ),
            
#             new_btc_figures_monthly = fig
#             self.btc_figures_monthly = new_btc_figures_monthly
            
#         except Exception as e:
#                 import traceback
#                 print(f"\n❌ Gagal memuat {sym}: {e}")
#                 traceback.print_exc()
#                 error_fig = go.Figure()
#                 error_fig.update_layout(title=f"⚠️ Error {sym} {deriv}: {e}", template="plotly_dark", paper_bgcolor="#131722")
#                 self.btc_figures_monthly = error_fig
        
        
#         self.is_loading_monthly = False
#         yield

#     @rx.event
#     async def fetch_btc_charts_session(self):
        
#         # CONCERN KESINI SUR
#         # coba perhatikan konsep ini
#         # daily parquete ambil data saja 1menit
#         # harusnya resample tidak mentriger fetch daily parquete lagi, karena sudah masuk di state
#         # buatkan management state lebih baik pada charting ini
        
#         self.is_loading = True
#         yield
        
#         research_state      = await self.get_state(Research_State)
#         target_date         = research_state.research_date
#         new_figures_list    = []
        
#         for i, chart_id in enumerate(research_state.BTC_active_chart_ids):
            
#             sym   = research_state.BTC_chart_symbols[chart_id]
#             deriv = research_state.BTC_chart_derivative[chart_id]
#             tf    = research_state.BTC_chart_timeframes[chart_id]
            
#             string_date         = datetime.strptime(target_date,"%Y-%m-%d")
#             new_target_date     = (string_date + timedelta(days=i)).strftime("%Y-%m-%d")
            
#             try:
#                 # 1. BACA DATA RAW
#                 df_1m = read_daily_parquet(# harusnya fungsi ini berdiri sendiri, ga perlu perulangan
#                     data_dir=DATA_DIR_BASE, symbol=sym, derivative=deriv, timeframe=tf, date_str=new_target_date
#                 )
                
#                 df_1m['datetime_str'] = df_1m['datetime'].astype(str)

#                 # 2. KALKULASI FINAL TPO & DEVELOPING TPO
#                 tpo_data    = generate_tpo(             df_1m, sym, TPO_BLOCK_SIZE, TPO_TICKS_PER_ROW, TPO_VALUE_AREA_PERCENT)
#                 dev_tpo_df  = generate_developing_tpo(  df_1m, sym, TPO_BLOCK_SIZE, TPO_TICKS_PER_ROW, TPO_VALUE_AREA_PERCENT)
                
#                 tpo_series = tpo_data['profile']
#                 tpo_prices = tpo_series.index
#                 tpo_counts = tpo_series.values
#                 vah, val, row_size = tpo_data['vah'], tpo_data['val'], tpo_data['row_size']

#                 # --------------------------------------
#                 # 3. RAKIT GRAFIK GABUNGAN (CANDLE + TPO OVERLAY)
#                 # --------------------------------------
#                 fig = go.Figure()
                
#                 ohlc_dict = {
#                     "open"  : "first"   ,  # Harga buka = harga di detik pertama interval
#                     "high"  : "max"     ,    # Harga tertinggi = nilai max di interval
#                     "low"   : "min"     ,     # Harga terendah = nilai min di interval
#                     "close" : "last"    ,  # Harga tutup = harga di detik terakhir interval
#                 }
#                 # ubah timeframe
#                 df_temp             = df_1m.copy()
#                 df_temp['datetime'] = pd.to_datetime(df_temp['datetime'])
#                 df_tf               = df_temp.resample(self.selected_time_frame, on='datetime').agg(ohlc_dict).dropna().reset_index()

#                 # TRACE 1: Candlestick (Menggunakan Sumbu X1 dan Y1)
#                 fig.add_trace(
#                     go.Candlestick(
#                         x       = df_tf['datetime'] , 
#                         open    = df_tf['open']     , high  = df_tf['high'], 
#                         low     = df_tf['low']      , close = df_tf['close'], 
                        
#                         name=f"{sym}",
                       
#                         #style
#                         increasing_line_color   ='#26A69A', 
#                         decreasing_line_color   ='#EF5350',
#                         increasing  = dict(line=dict(width=1)),
#                         decreasing  = dict(line=dict(width=1)),
                        
#                         hoverlabel=dict(
#                             bgcolor="rgba(255, 255, 255, 0.3)", 
#                             font_size=12, 
#                             font_family="Arial",
#                             split=True
#                             ),
                        
#                         showlegend=False,
                        
                        
#                 ))
                
                
                
#                 # Tambahkan Garis Final POC
#                 fig.add_hline(
#                     y=tpo_data['poc'], line_width=1.5, line_color="#FF4500", line_dash="solid",
#                     annotation_text="FINAL POC", annotation_position="bottom right",
                  
#                 )

#                 # Tambahkan Developing Lines
#                 if not dev_tpo_df.empty:
#                     fig.add_trace(go.Scatter(x=dev_tpo_df['datetime_str'], y=dev_tpo_df['poc'], mode='lines', line_shape='hv', name='POC', showlegend=False, hoverinfo='skip', line=dict(color='#FFD700', width=2)))
#                     fig.add_trace(go.Scatter(x=dev_tpo_df['datetime_str'], y=dev_tpo_df['vah'], mode='lines', line_shape='hv', name='VAH', showlegend=False, hoverinfo='skip', line=dict(color='rgba(0, 204, 153, 0.6)', width=1, dash='dot')))
#                     fig.add_trace(go.Scatter(x=dev_tpo_df['datetime_str'], y=dev_tpo_df['val'], mode='lines', line_shape='hv', name='VAL', showlegend=False, hoverinfo='skip', line=dict(color='rgba(255, 0, 255, 0.6)', width=1, dash='dot')))

#                 # 💡 TRACE 2: TPO Bar Chart (Menggunakan Sumbu X2)
#                 # Gunakan transparansi (opacity 0.3) agar candle di belakangnya tetap terlihat
#                 tpo_colors = ['rgba(46, 139, 87, 0.3)' if val <= price <= vah else 'rgba(54, 60, 78, 0.3)' for price in tpo_prices]
                
#                 fig.add_trace(go.Bar(
#                     x=tpo_counts, 
#                     y=tpo_prices, 
#                     orientation='h', 
#                     name='TPO', 
                    
#                     marker_color=tpo_colors, 
#                     marker_line_width=0,
#                     xaxis='x2', # 👈 KUNCI: Lempar Bar Chart ini ke sumbu X kedua!
#                     hoverinfo='skip', # Jangan tampilkan tooltip TPO agar fokus ke tooltip Candle
#                     showlegend=False,
                    
#                 ))

#                 # 💡 UPDATE LAYOUT UNTUK MENGGABUNGKAN X1 & X2
#                 fig.update_layout(
#                     # title=f"<b>{sym}</b> | {deriv.upper()} | {tf} | TPO Overlay",
                    
                    
#                     # Styling
#                     template="plotly_dark", paper_bgcolor="#131722", plot_bgcolor="#131722",
#                     margin=dict(l=20, r=60, t=0, b=0), 
                    
#                     #axis
#                     yaxis=dict(side="right", tickformat=",.1f"),
#                     xaxis_rangeslider_visible=False,
                    
#                     # xaxis=dict(title=dict(text="Waktu")), 
#                     hovermode="x",
#                     barmode='overlay',
                    
#                     # KONFIGURASI SUMBU X KEDUA (KHUSUS UNTUK TPO)
#                     xaxis2=dict(
#                         overlaying  ='x', # Tumpuk di atas sumbu X utama
#                         side        ='top',     # Posisikan di atas (nanti kita sembunyikan)
#                         visible     =False,  # Sembunyikan garis dan angka sumbu X kedua
#                         range       =[0, tpo_counts.max() * 3]
#                     ),
                    
#                     hoverdistance = 100,
                    
#                 )
                
#                 fig.update_xaxes(
#                     showspikes=True,
#                     spikecolor='rgba(234, 234, 234, 0.5)',
#                     spikethickness=1,
#                     spikemode="across", # Garis menembus seluruh area chart
#                     spikedash="5px",
#                     spikesnap="cursor",
#                 )

#                 # Tambahkan garis bantu (Spikes) pada sumbu Y
#                 fig.update_yaxes(
#                     showspikes=True,
#                     spikecolor='rgba(234, 234, 234, 0.5)',
#                     spikethickness=1,
#                     spikemode="across",
#                     spikedash="5px",
#                     spikesnap="cursor"
#                 )
               
                
#                 new_figures_list.append(fig)
                
#             except Exception as e:
#                 import traceback
#                 print(f"\n❌ Gagal memuat {chart_id}: {e}")
#                 traceback.print_exc()
#                 error_fig = go.Figure()
#                 error_fig.update_layout(title=f"⚠️ Error {sym} {deriv}: {e}", template="plotly_dark", paper_bgcolor="#131722")
#                 new_figures_list.append(error_fig)
                
#         self.btc_figures_season = new_figures_list
#         self.is_loading = False
#         yield
        
# def TimeFrame() -> rx.components:
    
#     TimeFrameList: dict[str, str] = {
#         "1m": "1min",
#         "3m": "3min",
#         "5m": "5min",
#         "15m": "15min",
#         "30m": "30min",
#         "1H": "60min",
#         "2H": "120min",
#         "4H": "240min",
#         "6H": "360min",
#         "8H": "480min",
#         "12H": "720min",
#     }
    
#     return rx.flex(
#         rx.foreach(
#             TimeFrameList,
#             lambda item, index :rx.button(
#                 item[0],
#                 variant="soft",
                
#                 on_click=BTC_Chart_State.set_selected_time_frame(item[1])
#             )
#         ),
#         spacing="2",
#         padding="10px"
#     )

# # ==========================================
# # 2. FUNGSI RENDER KOMPOSIT UI
# # ==========================================
# def render_single_btc_chart(fig_pair: list[go.Figure]) -> rx.Component:
    
#     return rx.box(
#         TimeFrame(),
#         rx.plotly(
#             data=fig_pair,
#             height="500px", # Dipertinggi sedikit karena banyak data
#             width="100%",
#         ),
#         border="1px solid #2b2b43",
#         padding="0",
#         border_radius="8px",
#         overflow="hidden",
#         # margin_bottom="4"
#     )
    
# def render_monthly_btc_chart() -> rx.Component:
#     return rx.cond(
#             BTC_Chart_State.is_loading_monthly,
            
#             # rx.skeleton(
#             #     loading=BTC_Chart_State.is_loading_monthly,
#             #     width   = "34vw",   
#             #     height  = "100%",
#             #     on_mount=BTC_Chart_State.fetch_btc_charts_monthly,
#             # ),
            
#             rx.text(
#                 "Loading Monthly Chart...",
#                 width   = "34vw",   
#                 height  = "100%",
#                 on_mount=BTC_Chart_State.fetch_btc_charts_monthly,
#             ),
            
#             rx.box(
#                 rx.plotly(
#                     data=BTC_Chart_State.btc_figures_monthly,
#                     width="34vw",
#                     height="100%",
#                     on_selected=BTC_Chart_State.set_session_selection,
                    
#                 ),
#                 # rx.text(BTC_Chart_State.session_point_index, color="white", padding="10px"),
                
#                 # style
#                 width           = "34vw",
#                 height          = "100%",
#                 border          = "1px solid #2b2b43",
#                 padding         = "0",
#                 overflow        = "hidden",
#                 position        = "relative",
#                 border_radius   = "8px",
#             ),
#         ) 
   
# def research_chart_cmp() -> rx.Component:
#     return rx.fragment(
  
#         # render_monthly_btc_chart(),
        
#         rx.grid(
#             rx.foreach(
#                 BTC_Chart_State.btc_figures_season, 
#                 render_single_btc_chart
#             ),
                
#             columns         = "2", 
#             spacing         = "2",
#             width           = "100%",
#             padding_bottom  = "350px",
              
#             ),
        
#         key="research_chart_cmp"
#     )