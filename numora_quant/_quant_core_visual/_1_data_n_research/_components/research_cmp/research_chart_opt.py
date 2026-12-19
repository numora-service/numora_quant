import reflex as rx
import pandas as pd
import plotly.graph_objects as go


# from reflex.components.plotly.plotly import Point 
from typing import Any, List, Dict

from datetime import datetime, date, timedelta      
from pathlib import Path
# Pintu tunggal Pilar 1 (load_features) via adapter UI.
# Adapter otomatis fallback ke read_monthly_parquet legacy bila parquet baru
# belum di-seed → UI tidak pernah crash karena migrasi.
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.feature_adapter import (
    load_monthly_df,
)
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_chart_figures import (
    numora_template_style_candleStick_trace,
    numora_template_layout_figure,
    numora_loading_chart,
    numora_resampler,
    Deep_Chart,
    )


from numora_quant._quant_core_visual._1_data_n_research._research_states import Research_State




DATA_DIR_BASE           = Path("numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data")
TPO_TICKS_PER_ROW       = 1000
TPO_VALUE_AREA_PERCENT  = 70
TPO_BLOCK_SIZE          = "30min"



class Chart_State(rx.State):
    
    Main_Dataframe : pd.DataFrame  = pd.DataFrame()
    
    # Session_Dataframe  : pd.DataFrame  = pd.DataFrame()
    
    Session_Timeframe  : str                    = "1min"
    Session_PointIndex : list[int]              = [0]
    # Drill-down: "1D" (TPO+Footprint harian), "1H"/"30m"/"15m" (VP per segmen
    # sepanjang hari), "1m" (VP per menit dalam 1 jam terpilih: Drill_Hour).
    Session_Segment    : str                    = "1D"
    Drill_Hour         : int                    = 0
    Session_PointIndex_hover : list[int]        = [-1]
    
    Monthly_Dataframe  : pd.DataFrame  = pd.DataFrame()
    Monthly_Timeframe  : str           = "1440min"
    Monthly_Dataframe_load: bool       = False   
    
    Yearly_Dataframe : pd.DataFrame  = pd.DataFrame()
    
    
    plug_datestr       : str = "2026-03-01"
    
    
    
    @rx.event()
    async def set_Monthly_DF(self):
        
        self.Monthly_Dataframe_load = True
        yield
        
        research_state              = await self.get_state(Research_State)
        target_date                 = research_state.Research_Date_View

        
        try: 
            # Pilar 1 pintu tunggal: load_features() → fallback legacy parquet
            # (Asia/Makassar tz dipertahankan — sama dgn perilaku UI lama).
            df = load_monthly_df(
                symbol      = "BTCUSDT",
                timeframe   = "1m",
                year_month  = target_date,
                derivative  = "futures",
                data_dir    = DATA_DIR_BASE,
               
            )
            
            if df.empty:
                print(f"⚠️ Data Kosong untuk {target_date}. Periksa path folder Anda!")
                return

            print(f"✅ ORI Data Berhasil Dimuat. Kolom yang tersedia: {df.shape} | Jumlah Baris: {len(df)}")

            
     
            df_resampled, df_ori    = numora_resampler(df, self.Monthly_Timeframe)
        
            self.Main_Dataframe     = df_ori
            self.Monthly_Dataframe  = df_resampled
            
            
        except Exception as e:
            import traceback
            # Traceback akan membantu melihat di baris mana error sebenarnya terjadi
            traceback.print_exc() 
            print(f"\n❌ Gagal set_Monthly_DF OPT : {e}")
    
        self.Monthly_Dataframe_load = False
      
        
    
    @rx.event
    def test(self):
        print(f"\n[DEBUG] TESTTT", flush=True)
    
    
    
    
    @rx.event
    def set_session_selection(self, points: list[dict[str, Any]]= []):
        print(f"\n[DEBUG] Sinyal klik masuk! Data: {points}", flush=True)
        
        Catch:list[int] = []
        
        for i in points:
            if i["pointIndex"] not in Catch:
                Catch.append(i["pointIndex"]) 
        
        if len(Catch) > 0:
           self.Session_PointIndex = Catch
       
  
        
        print(f"[SESI TERPILIH] 🎯 Index: {self.Session_PointIndex}", flush=True)
    
    @rx.event
    def set_session_selection_date(self, index:int):
 
        
        if index in self.Session_PointIndex:
            self.Session_PointIndex.remove(index)
        else:
            self.Session_PointIndex.append(index)
        
        # self.Session_PointIndex = Catch
        
    @rx.event
    def hover_session_selection_date(self, index:int):
    
        self.Session_PointIndex_hover = [index]
        
        # self.Session_PointIndex = Catch

        
        
        
    @rx.var
    def Monthly_Figure(self) -> go.Figure:
        
        fig = go.Figure()
        
        if self.Monthly_Dataframe.empty: 
            fig = go.Figure()
        
        try:
            df = self.Monthly_Dataframe
            
            print(f"\n[DEBUG] Memuat Monthly_Figure {df.shape}", flush=True)
            
            if df.empty or 'datetime' not in df.columns:
                return numora_loading_chart(msg="⏳ Memuat Data Bulanan...")
            
            
            fig.add_trace(go.Candlestick(
                name    = "Monthly Figure",
                
                x       = df['datetime'], 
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
                        hoverinfo='none',
                        showlegend=False
                    )
                )
            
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
                    
                    selectedpoints=self.Session_PointIndex_hover,  
                    
                    unselected=dict(marker=dict(opacity=0)),
                
                    hoveron='points', 
                    hoverinfo='none',
                    showlegend=False
                )
            )
           
            
            # dsiini lanjutkan go Scater
           
            return fig
        
        except Exception as e:
                import traceback
                print(f"\n❌ Gagal memuat OPT : {e}")
                traceback.print_exc()
                
        return fig    
    

    @rx.var
    def Session_Figures(self) -> go.Figure:
        
        # Pastikan state siap dan valid !!!
        if not self.Session_PointIndex or self.Main_Dataframe.empty or self.Monthly_Dataframe.empty:
            return numora_loading_chart("Load Session Chart...")

        df_full     = self.Main_Dataframe
        df_monthly  = self.Monthly_Dataframe
        
        list_df_sessions = [] 
        # 💡 WADAH BARU UNTUK AGGTRADES
        list_df_agg_sessions = [] 

        loop_int  = 4
        loop_time = f'{loop_int}h' 
        
        loop_block_size = loop_int * 60 / 48
        TPO_BLOCK_SIZE = f'{loop_block_size}min'
        TPO_TICKS_PER_ROW = 1000
        
        
        # from numora_quant._quant_core_calculation._1_data_n_research.api import apply_labels

        # result = apply_labels(
        #     symbol="BTCUSDT",
        #     timeframe="1d",
        #     start="2025-01-01",
        #     end="2026-04-30",
        #     labelers=["forward_return", "mp_shape"],
        #     derivative="futures",
        #     offline_only=True,   # langsung pakai parquet, tanpa Binance
        # )
        # print(result["written_files"])

        seg_map = {"1D": 1440.0, "1H": 60.0, "30m": 30.0, "15m": 15.0, "1m": 1.0}
        segment_minutes = seg_map.get(self.Session_Segment, 1440.0)
        drill_minute_mode = self.Session_Segment == "1m"

        for idx in self.Session_PointIndex:
            try:
                start_time  = df_monthly.iloc[idx]['datetime']
                end_time    = start_time + pd.Timedelta(hours=24)
                if drill_minute_mode:
                    # Per menit: hanya 1 jam dari sesi yang dipilih (60 profil).
                    start_time = start_time + pd.Timedelta(hours=int(self.Drill_Hour))
                    end_time   = start_time + pd.Timedelta(hours=1)
                
                # 1. Mask data 24 JAM (Untuk Candlestick Chart Klines)
                mask_24h        = (df_full['datetime'] >= start_time) & (df_full['datetime'] < end_time)
                df_session_24h  = df_full.loc[mask_24h].copy()
                
                if df_session_24h.empty:
                    continue

                list_df_sessions.append(df_session_24h)
                
                # =======================================================
                # 💡 2. MEMUAT AGGTRADES HANYA UNTUK HARI YANG DIPILIH
                # =======================================================
                # Ambil tanggal dari start_time (misal: "2026-04-01")
                day_str = start_time.strftime("%Y-%m-%d")
                
                # Rute menuju file aggTrades harian tersebut
                agg_path = DATA_DIR_BASE / "BTCUSDT" / "futures" / "aggtrades" / f"{day_str}.parquet"
                
                if agg_path.exists():
                    # Load secepat kilat menggunakan pandas parquet
                    df_agg_day = pd.read_parquet(agg_path)
                    
                    # print("df_agg_day",df_agg_day)
                    
                    # Potong rentang waktu agar presisi sejajar dengan Klines
                    mask_agg = (df_agg_day['datetime'] >= start_time) & (df_agg_day['datetime'] < end_time)
                    df_agg_session = df_agg_day.loc[mask_agg].copy()
                    
                    if not df_agg_session.empty:
                        list_df_agg_sessions.append(df_agg_session)
                else:
                    print(f"⚠️ AggTrades untuk {day_str} belum didownload. Jatuh kembali menggunakan estimasi Klines.")
                # =======================================================

            except Exception as e:
                print(f"❌ Skip index {idx}: {e}")
                continue
        
        if not list_df_sessions:
            return numora_loading_chart()
        
        # Gabungkan potongan-potongan hari tersebut (Klines)
        combined_df             = pd.concat(list_df_sessions, ignore_index=True).sort_values('datetime')
        df_resampled, df_ori    = numora_resampler(combined_df , self.Session_Timeframe, "8h", True)
        
        # Gabungkan potongan-potongan hari tersebut (AggTrades)
        combined_agg_df = pd.DataFrame()
        if list_df_agg_sessions:
            combined_agg_df = pd.concat(list_df_agg_sessions, ignore_index=True).sort_values('datetime')
        
        
        
        # Lempar kedua DataFrame ke Deep_Chart
        fig = Deep_Chart(
                DataFrame_Resample  =   df_resampled, 
                DataFrame_Ori       =   df_ori, 
                
                
                DataFrame_AggTrades =   combined_agg_df, # 💡 INJEKSI DATA AGGTRADES KE DALAM DEEP CHART!
                
                Show_Aggression     =   True,
                TPO_Settings        =   dict(
                                            Show            =   True,
                                            Symbol          =   "BTCUSDT",
                                            Block_Size      =   TPO_BLOCK_SIZE,
                                            Ticks_Per_Row   =   TPO_TICKS_PER_ROW,
                                            VA_Percentage   =   TPO_VALUE_AREA_PERCENT,
                                            Hours_Segment   =   24,
                                            Segment_Minutes =   segment_minutes
                                        )
            )
        
            
        return fig

    @rx.event
    def set_Session_Timeframe(self, tf_str:str = "1m"):
        self.Session_Timeframe = tf_str

    @rx.event
    def set_Session_Segment(self, seg: str = "1D"):
        self.Session_Segment = seg
        # Drill per menit lebih terbaca dengan candle 1 menit.
        if seg == "1m":
            self.Session_Timeframe = "1min"
        elif seg in ("1H", "30m", "15m") and self.Session_Timeframe == "1min":
            self.Session_Timeframe = "5min"

    @rx.event
    def set_Drill_Hour(self, hour: int = 0):
        self.Drill_Hour = int(hour)
        self.Session_Segment = "1m"
        self.Session_Timeframe = "1min"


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
    
    
def Drill_Controls() -> rx.Component:
    """Baris tombol drill-down: Hari (TPO+Footprint) -> per jam -> per menit."""
    segments: dict[str, str] = {
        "Hari (TPO+Footprint)": "1D",
        "VP per jam": "1H",
        "VP 30 menit": "30m",
        "VP 15 menit": "15m",
        "VP per menit": "1m",
    }
    hours: list[int] = list(range(24))
    return rx.vstack(
        rx.flex(
            rx.foreach(
                segments,
                lambda item: rx.button(
                    item[0],
                    variant=rx.cond(Chart_State.Session_Segment == item[1], "solid", "soft"),
                    on_click=Chart_State.set_Session_Segment(item[1]),
                ),
            ),
            spacing="2",
            padding="10px",
            wrap="wrap",
        ),
        rx.cond(
            Chart_State.Session_Segment == "1m",
            rx.flex(
                rx.text("Jam (WITA sesi):", size="2"),
                rx.foreach(
                    hours,
                    lambda h: rx.button(
                        h,
                        size="1",
                        variant=rx.cond(Chart_State.Drill_Hour == h, "solid", "soft"),
                        on_click=Chart_State.set_Drill_Hour(h),
                    ),
                ),
                spacing="1",
                padding="0 10px 10px 10px",
                wrap="wrap",
                align="center",
            ),
            rx.fragment(),
        ),
        spacing="0",
        width="100%",
    )


def Session_Chart() ->rx.Component:
    return rx.fragment(
        
            rx.box(
                Drill_Controls(),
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
                width="100%",
                height="100%",
                # selection_mode="points",
                on_click = lambda Test :  Chart_State.set_session_selection(Test),
                on_selected= lambda Test :  Chart_State.set_session_selection(Test),
                # on_hover = Chart_State.set_session_selection,
                # on_selecting = Chart_State.set_session_selection,
                
                config={
                    "scrollZoom": True,
                    "displaylogo": False,
                },
            ),
        ),

        on_mount=Chart_State.set_Monthly_DF,
        key="Main_Chart"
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
    
        width           = "100%",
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
   