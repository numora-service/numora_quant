import reflex as rx
import pandas as pd
from pathlib import Path


from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.parquete_manager import read_daily_parquet    

from datetime import date, timedelta

# from .chart_plotly import chart_plotly
import plotly.graph_objects as go
from reflex.components.plotly.plotly import Point

DATA_DIR = Path("numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data")

from numora_quant._quant_core_visual._1_data_n_research._data_states import Data_State_Parquete_Getter

from .only_chart import OnlyChart

class numora_composite_chart(rx.ComponentState):

    symbol  : str  = "HYPEUSDT"
    array_symbol : list[str] = ["HYPEUSDT", "BTCUSDT"]
    # date    : str  = (date.today() - timedelta(days=2)).strftime("%Y-%m-%d")
    
    # Session_Data_Chart : list[dict] = []
    Session_Data_Chart : dict[str,list[dict]] = {}
    Session_Data_Figure: dict[str, go.Figure] = {}
    
    # @rx.event
    # async def set_date(self, value:str):
    #     self.date = value
    #     await self.Get_Session_Data_Snapshot()
        
    
    @rx.event
    async def Get_Session_Data_Snapshot(self):
        
        Shared_Data_State = await self.get_state(Data_State_Parquete_Getter)
        
        try:
            for i, sym in enumerate(self.array_symbol):
                df = read_daily_parquet(data_dir=DATA_DIR, symbol=sym, date_str=Shared_Data_State.date)
                df['datetime_str'] = df['datetime'].astype(str)
                self.Session_Data_Chart[sym] = df.to_dict(orient="records")
                
             
            
                df  = pd.DataFrame(self.Session_Data_Chart[sym]) 
                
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
                
                self.Session_Data_Figure[sym] = fig
                
                print(self.Session_Data_Figure)
                # return fig
                
            
            
        except Exception as e:
            print("Get_Session_Data_Snapshot Error", e)
            self.Session_Data_Chart = {}
            
        
            
    # @rx.var
    # async def Candle_StickData(self) -> go.Figure:
    #     # Shared_Data_State = await self.get_state(Data_State_Parquete_Getter)
    
    #     try:
            
    #         df  = pd.DataFrame(Shared_Data_State.Session_Data) 
            
    #         fig = go.Figure(data=[go.Candlestick(
    #             x       = df['datetime_str'], 
    #             open    = df['open'],       
    #             high    = df['high'],       
    #             low     = df['low'],         
    #             close   = df['close'],     
    #             name    = "Daily"
    #         )])

    #         fig.update_layout(
    #             xaxis_rangeslider_visible   =False,
                
    #             template        = "plotly_dark",
    #             paper_bgcolor   ="#131722",
    #             plot_bgcolor    ="#131722",
                
    #             yaxis           = dict(side="right"),
    #             margin          = dict(l=20, r=50, t=20, b=20),
    #             clickmode       = "event+select" 
    #         )
            
    #         return fig
        
    #     except:
    #         return go.Figure()
        
    @rx.var
    async def Candle_StickData(self) -> go.Figure:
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
        
    @rx.var
    async def Global_date(self) -> str:
        Shared_Data_State = await self.get_state(Data_State_Parquete_Getter)

        return Shared_Data_State.date
            
    @classmethod     
    def Chart(cls, **props):
        return rx.fragment(
            
            rx.vstack(
                rx.hstack(
                    rx.input(
                        type="text",
                        default_value=cls.symbol,
                        on_change=cls.set_symbol
                    ),
                    rx.input(
                        type    =   "date",
                        
                        value=cls.Global_date,
                     
                    ), 
                ),
                
                rx.plotly(
                    data        = cls.Candle_StickData,
                    height      = "400px", 
                    # width       = "100%",
                    # on_mount    = cls.Get_Session_Data_Snapshot()
                ),
            ),
        )

    @classmethod
    def get_component(cls, **props):
        
        
        
        return rx.fragment(
            
           
            rx.grid(
                rx.foreach(
                    cls.array_symbol,
                    lambda symbol: OnlyChart(symbol, cls.Global_date, cls.Session_Data_Figure[symbol]),
                    # lambda test: cls.Chart()
                ),
                spacing="2" 
            ),
            
           
            rx.button("Test", on_click=cls.Get_Session_Data_Snapshot),
        
            
            key="Charting2_CMP"
        )

# counter = Counter.create()


