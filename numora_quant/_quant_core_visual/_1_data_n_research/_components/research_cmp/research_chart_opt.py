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
    numora_loading_chart
    )

DATA_DIR_BASE = Path("numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data")


class Chart_State(rx.State):
    
    Main_Dataframe : pd.DataFrame  = pd.DataFrame()
    
    Session_Dataframe  : pd.DataFrame  = pd.DataFrame()
    Session_Figure     : go.Figure     = go.Figure() #tentatif
    Session_Timeframe  : str           = "1min"
    Session_PointIndex : list[int]     = [0]
    
    Monthly_Dataframe  : pd.DataFrame  = pd.DataFrame()
    Monthly_Timeframe  : str           = "1440min"
    
    plug_datestr       : str = "2026-03-01"
    
    def set_Monthly_DF(self):
        target_date = "2026-03-01" # temp
        
        ohlc_dict = {
            "open": "first" , "high": "max"     , "high": "max",
            "low": "min"    , "close": "last"   ,
        }
        
        try: 
            df = read_monthly_parquet(
                data_dir=DATA_DIR_BASE, 
                symbol="BTCUSDT", 
                derivative="futures", 
                timeframe="1m", 
                year_month=target_date
            )
            
            if df.empty:
                print(f"⚠️ Data Kosong untuk {target_date}. Periksa path folder Anda!")
                return

            print(f"✅ Data Berhasil Dimuat. Kolom yang tersedia: {df.columns.tolist()}")

            df_temp = df.copy()

            # Pastikan tipe data datetime
            df_temp['datetime'] = pd.to_datetime(df_temp['datetime'])
            
            # Eksekusi Resample
            df_30 = df_temp.resample(self.Monthly_Timeframe, on='datetime', offset='8h').agg(ohlc_dict).dropna().reset_index()
        
            self.Main_Dataframe     = df_temp
            self.Monthly_Dataframe  = df_30
            
        except Exception as e:
            import traceback
            # Traceback akan membantu melihat di baris mana error sebenarnya terjadi
            traceback.print_exc() 
            print(f"\n❌ Gagal set_Monthly_DF OPT : {e}")
        
        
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
                name    = "_",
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
        
    @rx.event
    def set_session_selection(self, points: list[Point]= []): # 👈 Pakai tipe data resmi Plotly
        # print(f"\n[DEBUG] Sinyal klik masuk! Data: {points}", flush=True)
        
        Catch:list[int] = []
        
        for i in points:
            if i["pointIndex"] not in Catch:
                Catch.append(i["pointIndex"]) 
        
        if len(Catch) > 0:
           self.Session_PointIndex = Catch
       
        
        # print(f"[SESI TERPILIH] 🎯 Index: {self.Session_PointIndex}", flush=True)
    
    
    # menggunakan Session Point Index dari Monthly
    @rx.event
    async def set_Session_DF(self):
        
        target_date = "2026-03-01" # temp
        
        df = read_daily_parquet(
                        data_dir    =   DATA_DIR_BASE, 
                        symbol      =   "BTCUSDT", 
                        derivative  =   "futures", 
                        timeframe   =   "1min", 
                        date_str    =   target_date
                        
                    )
    
    
    
    
    
    
    
def Monthly_Chart() ->rx.Component:
    
    return rx.fragment(
      
        rx.box(
                rx.plotly(
                    data=Chart_State.Monthly_Figure,
                    width="34vw",
                    height="100%",
                    on_selected=Chart_State.set_session_selection,
                    # on_selecting=Chart_State.set_session_selection,
                    # on_mouse_up=Chart_State.set_session_selection
                    
                ),
                # rx.text(BTC_Chart_State.session_point_index, color="white", padding="10px"),
                
                # style
                width           = "34vw",
                height          = "100%",
                border          = "1px solid #2b2b43",
                padding         = "0",
                overflow        = "hidden",
                position        = "relative",
                border_radius   = "8px",
            ),
        
        on_mount=Chart_State.set_Monthly_DF,
        Key="Main_Chart"
    )