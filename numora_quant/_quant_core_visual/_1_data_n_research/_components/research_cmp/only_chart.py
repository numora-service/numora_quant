import reflex as rx
import pandas as pd
import plotly.graph_objects as go
from pathlib import Path
DATA_DIR = Path("numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data")

from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.parquete_manager import read_daily_parquet   

   

def OnlyChart(symbol:str, date:str, chart_data:go.Figure)->rx.components:
    
    # membaca go Figure disini
    
    
    return rx.fragment(
            
            rx.vstack(
                # rx.hstack(
                #     rx.input(
                #         type="text",
                #         default_value=symbol,
                     
                #     ),
                #     rx.input(
                #         type    =   "date",
                        
                #         value=date,
                     
                #     ), 
                # ),
                
                rx.plotly(
                    data        = chart_data,
                    height      = "400px", 
                    # width       = "100%",
                    # on_mount    = cls.Get_Session_Data_Snapshot()
                ),
                align="stretch"
            ),
        ) 