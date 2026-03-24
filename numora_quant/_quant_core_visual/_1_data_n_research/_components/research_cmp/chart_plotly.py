import reflex as rx 
import plotly.graph_objects as go
from reflex.components.plotly.plotly import Point
import pandas as pd

def chart_plotly(Session_Data_Chart: pd.DataFrame)->rx.components:
    
    df = pd.DataFrame(Session_Data_Chart)
    
    fig = go.Figure(data=[go.Candlestick(
        x       =df['datetime_str'],  
        open    =df['open'],       
        high    =df['high'],       
        low     =df['low'],         
        close   =df['close'],     
        name    ="Daily"
        
        # increasing_line_color= 'cyan', 
        # decreasing_line_color= 'gray'
    )])
    
    fig.update_layout(
            xaxis_rangeslider_visible   = False,
            
            template        = "plotly_dark",
            paper_bgcolor   = "#131722",
            plot_bgcolor    = "#131722",
            
            yaxis           = dict(side="right"),
            margin          = dict(l=20, r=50, t=20, b=20),
            
            clickmode       = "event+select" 
        )
 
    
    return rx.plotly(
        data=fig,
        
        
        height="400px", 
        width="100%",
        
    )