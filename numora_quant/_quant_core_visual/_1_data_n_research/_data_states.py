import  reflex                  as rx
import  pandas                  as pd
import  plotly.graph_objects    as go
import  httpx

from    reflex.components.plotly.plotly import Point 
from    pathlib                         import Path
from    datetime                        import date, timedelta

# HELPER
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.parquete_manager import read_daily_parquet  

DATA_DIR = Path("numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data")


# FUNGSI:
# MENDOWLOAD DATA BINANCE
# MEMANAGE DATA BINANCE MENJADI PARQUETE AGAR SIAP DI OLAH
# MEMANGGIL DATA PARQUETE UNTUK DIGUNAKAN
# MEMBACA STATISTIK DATA PARQUETE


class Data_State_Parquete_Setter(rx.State):
    symbol: str = "BTCUSDT"
    
    
    
    
    selected_from_month : str = (date.today() - timedelta(weeks=4)).strftime("%Y-%m")
    selected_to_month   : str = (date.today() - timedelta(days=1)).strftime("%Y-%m")
    
    selected_from_date  : str = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
    selected_to_date    : str = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
    
    
   
class Data_State_Parquete_Getter(rx.State):
    main_symbol     : str   = "HYPEUSDT"
    
    date            : str   = (date.today() - timedelta(days=2)).strftime("%Y-%m-%d")
    Session_Data    : list[dict] = []
    
    @rx.event
    async def get_new_date(self, value:str):
        self.date = value
        await self.Get_Session_Data_Snapshot()
       
        
    
    @rx.event
    async def Get_Session_Data_Snapshot(self):
        
        try:
            df = read_daily_parquet(data_dir=DATA_DIR, symbol=self.main_symbol, date_str=self.date)
            df['datetime_str'] = df['datetime'].astype(str)
            self.Session_Data = df.to_dict(orient="records")
            
            
        except Exception as e:
            print("Get_Session_Data_Snapshot Error", e)
            self.Session_Data = []
            
    @rx.event
    async def Get_Data_Snapshot(self):
        
        try:
            df = read_daily_parquet(data_dir=DATA_DIR, symbol=self.main_symbol, date_str=self.date)
            df['datetime_str'] = df['datetime'].astype(str)
            self.Session_Data = df.to_dict(orient="records")
            
            
        except Exception as e:
            print("Get_Session_Data_Snapshot Error", e)
            self.Session_Data = []
