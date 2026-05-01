import reflex as rx
import pandas as pd
import plotly.graph_objects as go

from reflex.components.plotly.plotly import Point 
from datetime import datetime, date, timedelta      
from pathlib import Path
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.parquete_manager import (
    read_daily_parquet,
    read_monthly_parquet,
)
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_chart_figures import (
    numora_template_style_candleStick_trace,
    numora_template_layout_figure,
    numora_loading_chart,
    numora_resampler,
    numora_aggression_function,
    Deep_Chart,
    )

from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_cmp_helper.TPO import (
    generate_tpo_heatmap_trace,
    Ultra_TPO,
    
)
from numora_quant._quant_core_visual._1_data_n_research._research_states import Research_State

DATA_DIR_BASE           = Path("numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data")
TPO_TICKS_PER_ROW       = 1000
TPO_VALUE_AREA_PERCENT  = 70
TPO_BLOCK_SIZE          = "30min"

class Chart_State(rx.State):
    
    Main_Dataframe : pd.DataFrame  = pd.DataFrame()
    
    # Session_Dataframe  : pd.DataFrame  = pd.DataFrame()
    
    Session_Timeframe  : str           = "1min"
    Session_PointIndex : list[int]     = [0]
    
    Monthly_Dataframe  : pd.DataFrame  = pd.DataFrame()
    Monthly_Timeframe  : str           = "1440min"
    Monthly_Dataframe_load: bool       = False   
    
    plug_datestr       : str = "2026-03-01"
    
    
    
    @rx.event()
    async def set_Monthly_DF(self):
        
        self.Monthly_Dataframe_load = True
        yield
        
        research_state              = await self.get_state(Research_State)
        target_date                 = research_state.Research_Date_View

        
        try: 
            df = read_monthly_parquet(
                data_dir    = DATA_DIR_BASE, 
                symbol      = "BTCUSDT", 
                derivative  = "futures", 
                timeframe   = "1m", 
                year_month  = target_date
            )
            
            if df.empty:
                print(f"⚠️ Data Kosong untuk {target_date}. Periksa path folder Anda!")
                return

            print(f"✅ Data Berhasil Dimuat. Kolom yang tersedia: {df.columns.tolist()}")

            
     
            df_resampled, df_ori = numora_resampler(df, self.Monthly_Timeframe)
        
            self.Main_Dataframe     = df_ori
            self.Monthly_Dataframe  = df_resampled
            
            
        except Exception as e:
            import traceback
            # Traceback akan membantu melihat di baris mana error sebenarnya terjadi
            traceback.print_exc() 
            print(f"\n❌ Gagal set_Monthly_DF OPT : {e}")
    
        self.Monthly_Dataframe_load = False
      
        
    
    
    
    
    
    
    @rx.event
    def set_session_selection(self, points: list[Point]= []):
        # print(f"\n[DEBUG] Sinyal klik masuk! Data: {points}", flush=True)
        
        Catch:list[int] = []
        
        for i in points:
            if i["pointIndex"] not in Catch:
                Catch.append(i["pointIndex"]) 
        
        if len(Catch) > 0:
           self.Session_PointIndex = Catch
       
        
        # print(f"[SESI TERPILIH] 🎯 Index: {self.Session_PointIndex}", flush=True)
    
        
    @rx.var
    def Monthly_Figure(self) -> go.Figure:
        
        fig = go.Figure()
        
        if self.Monthly_Dataframe.empty: 
            fig = go.Figure()
        
        try:
            df = self.Monthly_Dataframe
            
            if df.empty or 'datetime' not in df.columns:
                return numora_loading_chart(msg="⏳ Memuat Data Bulanan...")
            
            
            fig.add_trace(go.Candlestick(
                x       = df['datetime'], 
                name    = "Monthly Figure",
                open    = df['open'],   high    = df['high'],   
                low     = df['low'],    close   = df['close'],
                
                
            ))
            
            fig = numora_template_layout_figure(fig)
            fig = numora_template_style_candleStick_trace(fig)
            
            fig.add_trace(
                    go.Scatter(
                        x=df['datetime'], 
                        y=df['high'], 
                        mode='markers',
                        marker=dict(
                            size=15,
                            color='rgba(255, 255, 255, 0.4)', 
                            symbol='star-dot',
                        ),
                        
                        selectedpoints=self.Session_PointIndex,  
                        
                        unselected=dict(marker=dict(opacity=0)),
                  
                        hoveron='points', 
                        hoverinfo='skip',
                        showlegend=False
                    )
                )
            
            # dsiini lanjutkan go Scater
            
            return fig
        
        except Exception as e:
                import traceback
                print(f"\n❌ Gagal memuat OPT : {e}")
                traceback.print_exc()
                fig.update_layout(title=f"⚠️ Error opt: {e}")
                
        return fig    
    

    @rx.var
    def Session_Figures(self) -> go.Figure:
        
        # Pastikan state siap dan valid !!!
        if not self.Session_PointIndex or self.Main_Dataframe.empty or self.Monthly_Dataframe.empty:
            return numora_loading_chart("Load Seession Chart...")

        df_full     = self.Main_Dataframe
        df_monthly  = self.Monthly_Dataframe
        # print("df_monthly", df_monthly)
        tpo_results = []
        
        list_df_sessions = [] 

        # ==================================================
        # 2. TAHAP PEMOTONGAN DATA DARI RAM
        # ==================================================
        # for idx in self.Session_PointIndex:
        #     try:
        #         start_time  = df_monthly.iloc[idx]['datetime']
        #         end_time    = start_time + pd.Timedelta(hours=24)
                
        #         # loop_time

        #         mask        = (df_full['datetime'] >= start_time) & (df_full['datetime'] < end_time)
        #         df_session: pd.DataFrame = df_full.loc[mask].copy()
                
                
        #         tpo = Ultra_TPO(df_session, "BTCUSDT", TPO_BLOCK_SIZE, TPO_TICKS_PER_ROW, TPO_VALUE_AREA_PERCENT)
              
                
        #         tpo_results.append({
        #             "anchor_time"       : str(start_time), # Titik mulai gambar (Jam 08:00)
        #             "profile_index"     : list(tpo['profile'].keys()),  # Harga (Sumbu Y)
        #             "profile_values"    : list(tpo['profile'].values()), # Volume/Count (Sumbu X)
        #             "poc": float(tpo['poc']),
        #             "vah": float(tpo['vah']),
        #             "val": float(tpo['val']),
        #             "developing_data": tpo['developing_data']
        #         })
 
        #         if not df_session.empty:
        #             list_df_sessions.append(df_session)
        #     except Exception as e:
        #         print(f"❌ Skip index {idx}: {e}")
        #         continue
        
        # Tentukan ukuran pecahan waktu TPO Anda di sini
        loop_int  = 4
        loop_time = f'{loop_int}h' # Bisa diganti "4h", "2h", "30min", dll
        
        TPO_BLOCK_SIZE = "5min"
        TPO_TICKS_PER_ROW = 200

        for idx in self.Session_PointIndex:
            try:
                start_time  = df_monthly.iloc[idx]['datetime']
                end_time    = start_time + pd.Timedelta(hours=24)
                
                # 1. Mask data 24 JAM UTUH (Untuk Candlestick Chart)
                mask_24h = (df_full['datetime'] >= start_time) & (df_full['datetime'] < end_time)
                df_session_24h = df_full.loc[mask_24h].copy()
                
                if df_session_24h.empty:
                    continue

                # Simpan data utuhnya agar chart tidak bolong
                list_df_sessions.append(df_session_24h)

                # ==================================================
                # 2. SUB-LOOP TPO (Pecah 24 Jam menjadi per 'loop_time')
                # ==================================================
                current_tpo_start = start_time
                delta_loop = pd.Timedelta(loop_time)

                # Loop ini akan berjalan selama waktu saat ini masih di dalam rentang 24 jam
                while current_tpo_start < end_time:
                    current_tpo_end = current_tpo_start + delta_loop

                    # Potong data khusus untuk rentang 1 JAM ini saja
                    mask_chunk = (df_session_24h['datetime'] >= current_tpo_start) & (df_session_24h['datetime'] < current_tpo_end)
                    df_chunk = df_session_24h.loc[mask_chunk]

                    # Jika di jam ini ada transaksi, buatkan TPO-nya
                    if not df_chunk.empty:
                        tpo = Ultra_TPO(df_chunk, "BTCUSDT", TPO_BLOCK_SIZE, TPO_TICKS_PER_ROW, TPO_VALUE_AREA_PERCENT)
                        
                        tpo_results.append({
                            # 💡 KUNCI PENTING: anchor_time pakai current_tpo_start!
                            # Ini membuat grafik TPO Anda tergambar berjajar ke kanan per jam,
                            # bukan menumpuk semua di jam awal (08:00).
                            "anchor_time"       : str(current_tpo_start), 
                            "profile_index"     : list(tpo['profile'].keys()),  
                            "profile_values"    : list(tpo['profile'].values()), 
                            "poc"               : float(tpo['poc']),
                            "vah"               : float(tpo['vah']),
                            "val"               : float(tpo['val']),
                            "developing_data"   : tpo.get('developing_data', pd.DataFrame())
                        })
                    
                    # Maju ke jam berikutnya
                    current_tpo_start = current_tpo_end

            except Exception as e:
                print(f"❌ Skip index {idx}: {e}")
                continue
        
        
    #    # Pastikan Anda mendefinisikan batas jam sesi Anda di konfigurasi/state
    #     custom_start_time = "08:00:00" 
    #     custom_end_time   = "16:00:00" 

    #     # ==================================================
    #     # 2. TAHAP PEMOTONGAN DATA (DUAL PIPELINE)
    #     # ==================================================
    #     for idx in self.Session_PointIndex:
    #         try:
    #             # Ambil TANGGAL DASAR (Jam di-reset ke 00:00:00)
    #             anchor_datetime = df_monthly.iloc[idx]['datetime']
    #             base_date = anchor_datetime.floor('D') 
                
    #             # --------------------------------------------------
    #             # PIPELINE 1: UNTUK CANDLESTICK CHART (FULL 24 JAM)
    #             # --------------------------------------------------
    #             chart_start = base_date
    #             chart_end   = base_date + pd.Timedelta(hours=24) # Full 1 hari
                
    #             mask_chart = (df_full['datetime'] >= chart_start) & (df_full['datetime'] < chart_end)
    #             df_chart_chunk = df_full.loc[mask_chart].copy()
                
    #             if df_chart_chunk.empty:
    #                 continue
                    
    #             # 💡 SIMPAN DATA UTUH UNTUK GRAFIK CANDLESTICK!
    #             list_df_sessions.append(df_chart_chunk) 

    #             # --------------------------------------------------
    #             # PIPELINE 2: UNTUK MESIN TPO (KHUSUS SESI)
    #             # --------------------------------------------------
    #             tpo_start  = base_date + pd.Timedelta(custom_start_time)
    #             tpo_end    = base_date + pd.Timedelta(custom_end_time)

    #             # Proteksi Lintas Hari (Overnight)
    #             if tpo_end <= tpo_start:
    #                 tpo_end += pd.Timedelta(days=1)

    #             mask_tpo = (df_full['datetime'] >= tpo_start) & (df_full['datetime'] <= tpo_end)
    #             df_tpo_session = df_full.loc[mask_tpo].copy()
                
    #             # Jika di sesi jam tersebut ada data, hitung TPO-nya
    #             if not df_tpo_session.empty:
    #                 tpo = Ultra_TPO(df_tpo_session, "BTCUSDT", TPO_BLOCK_SIZE, TPO_TICKS_PER_ROW, TPO_VALUE_AREA_PERCENT)
                  
    #                 tpo_results.append({
    #                     # 💡 Gunakan tpo_start agar grafik TPO nempel di jam buka sesi
    #                     "anchor_time"       : str(tpo_start), 
    #                     "profile_index"     : list(tpo['profile'].keys()),  
    #                     "profile_values"    : list(tpo['profile'].values()), 
    #                     "poc": float(tpo['poc']),
    #                     "vah": float(tpo['vah']),
    #                     "val": float(tpo['val']),
    #                     "developing_data": tpo.get('developing_data', pd.DataFrame())
    #                 })
                
    #         except Exception as e:
    #             print(f"❌ Skip index {idx}: {e}")
    #             continue
            
        
        if not list_df_sessions:
            return numora_loading_chart()
        
        
        # Gabungkan potongan-potongan hari tersebut (bisa 1 hari atau banyak hari sekaligus)
        combined_df             = pd.concat(list_df_sessions, ignore_index=True).sort_values('datetime')

        df_resampled, df_ori    = numora_resampler(combined_df , self.Session_Timeframe, "8h", True)
           
        fig = Deep_Chart(df_resampled, df_ori, True)
        
       
        
        
       
            
       # ==========================================================
        # INJEKSI VISUAL TPO
        # ==========================================================
        
        
        if tpo_results:
            
            # 1. 💡 LEBAR HORIZONTAL: Kita paksa bar terpanjang membentang 8 Jam
            # 8 Jam = 8 * 60 menit * 60.000 milidetik = 28.800.000 milidetik
            MAX_TPO_WIDTH_MS = loop_int * (60/100) * 60 * 60000 
            
            
            for tpo_item in tpo_results:
                
                anchor_time     = pd.to_datetime(tpo_item["anchor_time"])
                profile_prices  = tpo_item["profile_index"]
                
                # 2. 💡 KETEBALAN VERTIKAL: Hitung jarak antar harga (Tick Size) otomatis
                if len(profile_prices) > 1:
                    # Ambil selisih antara harga kedua dan harga pertama
                    tick_size = abs(profile_prices[1] - profile_prices[0])
                else:
                    tick_size = 10 # Angka aman jika hanya ada 1 baris harga
                    
                # bar_thickness = tick_size * 0.85
                bar_thickness = tick_size * 1
                
                # Kalkulasi Skala Milidetik (Horizontal)
                max_profile_value = max(tpo_item["profile_values"])
                
                if max_profile_value > 0:
                    ms_per_unit = MAX_TPO_WIDTH_MS / max_profile_value
                else:
                    ms_per_unit = 60000
                
                widths_in_ms = [v * ms_per_unit for v in tpo_item["profile_values"]]
                max_width_time = anchor_time + pd.Timedelta(milliseconds=MAX_TPO_WIDTH_MS)
                
                vah, val, poc = tpo_item['vah'], tpo_item['val'], tpo_item['poc']
                
                # Sedikit penyesuaian warna agar lebih solid (Opacity dinaikkan ke 0.5)
                tpo_colors = [  'rgba(255, 255, 255, 0.3)' if price == poc else 'rgba(46, 139, 87, 0.3)' if val <= price <= vah  else 'rgba(54, 60, 78, 0.3)' for price in profile_prices]
                
                y_shifted = [price - (tick_size/2) for price in profile_prices]
                
                # y_shifted_poc = [price - (tick_size/2) if price == poc price for price in profile_prices]
                
                # 3. Trace Histogram TPO
                fig.add_trace(go.Bar(
                    name='TPO Profile',
                    
                    y                   = y_shifted,
                    x                   = widths_in_ms,
                    base                = anchor_time, 
                    orientation         = 'h',
                    marker_color        = tpo_colors, 
                    marker_line_width   = 1, 
                    marker_line_color   = 'rgba(255, 255, 255, 0.1)',
                    hoverinfo           = 'skip',
                    showlegend          = False,
                    
                    
                     
                    offsetgroup=str(anchor_time),
                    
                    # 💡 INI KUNCI UTAMANYA: Paksa tebal balok sesuai jarak harga!
                    # Jika jarak antar baris adalah $10, balok ini akan setebal $10. Tidak akan ada celah!
                    width=bar_thickness,
                    # xaxis="x2",
                ))
                
                
                
                # style
                offset = bar_thickness / 2
                Line_VAH = vah
                Line_VAL = val - tick_size
                Line_POC = poc - offset
                
                max_width_line_shape = anchor_time + pd.Timedelta(milliseconds=(loop_int * 60 * 60000 ))
                
                # fig.add_shape(type="line", x0=anchor_time, x1=max_width_line_shape, y0=tpo_item["profile_index"][0], y1=tpo_item["profile_index"][0], line=dict(color="rgba(255, 255, 255, 0.3)", width=1))

                # Garis POC
                fig.add_shape(type="line", x0=max_width_time, x1=max_width_line_shape, y0=Line_POC, y1=Line_POC, line=dict(color="rgba(255, 255, 255, 0.7)", width=1))
                # Garis VAH & VAL
                fig.add_shape(type="line", x0=anchor_time, x1=max_width_line_shape, y0=Line_VAH , y1=Line_VAH , line=dict(color="rgba(224, 137, 237, 0.7)", width=1, dash="dot"))
                fig.add_shape(type="line", x0=anchor_time, x1=max_width_line_shape, y0=Line_VAL , y1=Line_VAL , line=dict(color="rgba(150, 237, 137, 0.7)", width=1, dash="dot"))
                
                
                # DEVELOPING TPO
                df_dev = tpo_item["developing_data"]
                
                if df_dev is not None and not df_dev.empty:
          
                    Line_VAH = df_dev['vah']
                    Line_VAL = df_dev['val'] - tick_size
                    Line_POC = df_dev['poc'] - offset
                    Line_Mid = df_dev['mid']
                    
                #     # Line_POC_Width = [2 if poc == poc_val else 1 for poc_val in df_dev['poc']]
                    
                    fig.add_trace(go.Scatter(
                        x=df_dev['datetime'], 
                        y=Line_Mid,
                        mode='lines',
                        name='Dev. Mid',
                        # KUNCI: shape='hv' membuat garis patah-patah/berundak
                        line=dict(color='rgba(237, 174, 137, 1)', width=1, shape='hv'),
                        hoverinfo='skip',
                        showlegend=False,
                        xaxis="x2",
                    ))
          
                    fig.add_trace(go.Scatter(
                        x=df_dev['datetime'], 
                        y=Line_POC,
                        mode='lines',
                        name='Dev. POC',
                        # KUNCI: shape='hv' membuat garis patah-patah/berundak
                        line=dict(color='rgba(255, 255, 255, 0.4)', width=2, shape='hv',  dash="dot"),
                        hoverinfo='skip',
                        showlegend=False,
                        xaxis="x2",
                    ))

                    # Garis Developing VAH (Dash Biru)
                    fig.add_trace(go.Scatter(
                        x=df_dev['datetime'],
                        y=Line_VAH,
                        mode='lines',
                        name='Dev. VAH',
                        line=dict(color='rgba(224, 137, 237, 0.4)', width=2, dash='dot', shape='hv'),
                        hoverinfo='skip',
                        showlegend=False,
                        xaxis="x2",
                    ))

                    # Garis Developing VAL (Dash Biru)
                    fig.add_trace(go.Scatter(
                        x=df_dev['datetime'],
                        y=Line_VAL,
                        mode='lines',
                        name='Dev. VAL',
                        line=dict(color='rgba(150, 237, 137, 0.4)', width=2, dash='dot', shape='hv'),
                        hoverinfo='skip',
                        showlegend=False,
                        xaxis="x2",
                    ))
                
                
                
                
                
                
                
                
                
                
                
        
        # Harus ada fig.update_layout(barmode='overlay', ...) di akhir agar histogram tidak menumpuk aneh 
        
        fig.update_layout(
            barmode='overlay',
            
            xaxis=dict(
                type='date',
                showspikes=True, 
                spikemode="across"
            ),
            
            xaxis2=dict(
                type='date',
                overlaying='x', # Menimpa sumbu X utama
                matches='x',    # Kunci pergerakan zoom/pan agar selalu sinkron dengan sumbu X utama
                visible=False   # Sembunyikan garis dan angkanya agar tidak tumpang tindih
            )
        )
        
        
    
            
            
        
        return fig


    @rx.event
    def set_Session_Timeframe(self, tf_str:str = "1m"):
        self.Session_Timeframe = tf_str


def TimeFrame() -> rx.components:
    
    TimeFrameList: dict[str, str] = {
        "1m": "1min",
        "3m": "3min",
        "5m": "5min",
        "15m": "15min",
        "30m": "30min",
        "1H": "60min",
        "2H": "120min",
        "4H": "240min",
        "6H": "360min",
        "8H": "480min",
        "12H": "720min",
    }
    
    return rx.flex(
        rx.foreach(
            TimeFrameList,
            lambda item, index :rx.button(
                item[0],
                variant="soft",
                
                on_click=Chart_State.set_Session_Timeframe(item[1])
            )
        ),
        spacing="2",
        padding="10px"
    )
    
    
def Session_Chart() ->rx.Component:
    return rx.fragment(
        
            rx.box(
                TimeFrame(),
                rx.plotly(
                    data=Chart_State.Session_Figures,
                    height="600px", # Dipertinggi sedikit karena banyak data
                    width="100%",
                ),
                border="1px solid #2b2b43",
                padding="0",
                border_radius="8px",
                overflow="hidden",
                # margin_bottom="4"
            ),
        
        key="Session_Chart"
    )
    
    
    
def Monthly_Chart() ->rx.Component:
    
    return rx.fragment(
      
        Container_Template_Chart(
            rx.plotly(
                data=Chart_State.Monthly_Figure,
                width="34vw",
                height="100%",
                on_selected= Chart_State.set_session_selection,
                
            ),
        ),

        on_mount=Chart_State.set_Monthly_DF,
        Key="Main_Chart"
    )
    
    
def Container_Template_Chart(content:rx.Component= rx.fragment(key="Null"))->rx.Component:
    return rx.box(
               
        rx.box(
            rx.hstack(
                rx.spinner(loading=True, size="3"),
                rx.text("Loading . . .", margin="auto"),
            ),
            
            rx.cond(
                Chart_State.Monthly_Dataframe_load,
                
                rx.el.style("""

                    .load_shimmer {
                        animation: shimmer 0.3s ease forwards;
                        translate: 0 -100%;
                    }
                    
                    @keyframes shimmer {
                        from {
                            translate: 0 -100%;
                        }
                        to {
                            translate: 0 0;
                        }
                    }

                """), 
                
                rx.el.style("""
                    
                    .load_shimmer {
                        animation: shimmer_back 0.3s ease 0.5s forwards;
                        translate: 0 0;
                    }

                    @keyframes shimmer_back {
                        0% {
                            translate: 0 0;
                        }
                        100% {
                            translate: 0 100%;
                        }
                        
                    }

                """), 
            ),
            
            
            class_name="load_shimmer",
   
            backdrop_filter = "blur(5px)",
            border          = "1px solid rgba(255, 255, 255, 0.2)",
            box_shadow      = "0 4px 30px rgba(0, 0, 0, 0.1)",
            
            z_index         = 100,  
            position        = "absolute",   
            width           = "100%",
            height          = "100%",
            # display         = rx.cond(Chart_State.Monthly_Dataframe_load,"grid", "none"),
            display         = "grid",
            place_items     = "center",
            
            
            
        ),
        content, 
    
        width           = "34vw",
        height          = "100%",
        border          = "1px solid #2b2b43",
        padding         = "0",
        overflow        = "hidden",
        position        = "relative",
        border_radius   = "8px",
        z_index         = 1,  
        box_shadow      = "rgba(0, 0, 0, 0.24) 0px 3px 8px", # revisi
        background      = "#131722",

        display         = "grid",
        align_items     = "stretch",
    )
   