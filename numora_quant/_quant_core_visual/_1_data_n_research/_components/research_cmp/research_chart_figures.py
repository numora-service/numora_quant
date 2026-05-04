import plotly.graph_objects as go
from   plotly.subplots import make_subplots

import pandas as pd






def Deep_Chart( 
               
        DataFrame_Resample   :pd.DataFrame, 
        DataFrame_Ori        :pd.DataFrame,
        Show_Aggression      :bool=False,
        TPO_Settings         :dict={},
        DataFrame_AggTrades: pd.DataFrame = None # 💡 TAMBAHKAN PARAMETER INI
        
    )-> go.Figure:
    
    
    # ------------------------------
    
    fig = go.Figure()
    
    df_1D, df_ori    = numora_resampler(DataFrame_Ori , "24h", "8h", True)
    
    # Tentative Delta
    df_1D['buy_vol']        = df_1D['taker_buy_base_asset_volume']
    df_1D['sell_vol']       = df_1D['volume'] - df_1D['buy_vol']
    df_1D['delta']          = df_1D['buy_vol'] - df_1D['sell_vol']
    
    custom_hover_1D = [
        f"Vol: {row['volume']:,.0f}<br>Delta: {row['delta']:,.0f}" 
        for _, row in df_1D.iterrows()
    ]
    # Tentative Delta
    
    
    
    fig = make_subplots(
        # rows=1, cols=1, 
        # column_widths=[1],
        
        rows=1, cols=2, 
        column_widths       =   [0.5, 0.5],
        
        horizontal_spacing  =   0.04, # Jarak antar chart diperlebar
        shared_yaxes        =   True,       # Sangat penting agar skala harga kiri-kanan independen
        shared_xaxes        =   True,
    )
    
    fig.add_trace(go.Candlestick(
            x       = df_1D['datetime'], 
            name    = "1D",
            open    = df_1D['open'],   high    = df_1D['high'],   
            low     = df_1D['low'],    close   = df_1D['close'],
            text    = custom_hover_1D ,
            hoverinfo = "x+y+text",
            # xperiod = 86400000
        ), 
                  
        row=1, 
        col=2
    )
    
    fig.add_trace(go.Candlestick(
        x       = DataFrame_Resample['datetime'], 
        name    = "Resample",
        open    = DataFrame_Resample['open'],   high    = DataFrame_Resample['high'],   
        low     = DataFrame_Resample['low'],    close   = DataFrame_Resample['close'],
        ), 
                  
        row=1, 
        col=1
    )
    
    
   
    
    fig = Show_Opening_Price(fig, DataFrame_Resample['open'][0])
    
    
    
    fig.update_xaxes(
        showticklabels=True,  # 💡 PAKSA MUNCULKAN TULISAN TANGGAL/JAM
        matches=None,         # 💡 PASTIKAN ZOOM/PAN KIRI & KANAN TERPISAH
        rangeslider_visible=False
    )
    
    fig.update_yaxes(side="right", tickformat=",.1f")

    
    # TEMPLATING
    fig = numora_template_style_candleStick_trace(fig)
    fig = numora_template_layout_figure(fig, clickmode="none", hovermode="x unified")

    
     
    # AGGRESSION
    if(Show_Aggression):
        # Aggression masih live di research_cmp_helper/ — akan dimigrasi di Tahap berikutnya.
        from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_cmp_helper.Aggression import (
                aggression_Figure
        )
        
        df_used = DataFrame_Ori if Show_Aggression else DataFrame_Resample
        fig     = aggression_Figure(fig, df_used)
    
    
    # TPO
    if(TPO_Settings['Show']):
        
        # Compute (pure, no Plotly) — calculation layer
        from numora_quant._quant_core_calculation._1_data_n_research.features.tpo import (
            Segmented_TPO,
        )
        # Figure builders (Plotly) — visual layer
        from numora_quant._quant_core_visual._1_data_n_research.figures.tpo_figures import (
            TPO_Figure,
            VP_Figure,
            Footprint_Figure,
        )
        
        tpo_results = []
        
        # VP_results = []
        
        tpo_results.extend(
                Segmented_TPO(
                        df_Session      = DataFrame_Ori, 
                        symbol          = TPO_Settings.get("Symbol"), 
                        block_size      = TPO_Settings.get("Block_Size"), 
                        ticks_per_row   = TPO_Settings.get("Ticks_Per_Row"), 
                        va_percent      = TPO_Settings.get("VA_Percentage"),
                        hours           = TPO_Settings.get("Hours_Segment"),
                        df_aggTrades    = DataFrame_AggTrades # 💡 LEMPAR KE TPO GENERATOR
                    
                    )
                )
        
        fig = TPO_Figure(fig, tpo_results, 24)
        
        # fig = VP_Figure(fig, tpo_results, 24)
        
        # fig = TPO_Figure(fig, tpo_results, 24, 2)
        fig = Footprint_Figure(fig, tpo_results, 24, 2)
    
    return fig




        
    



    



def numora_resampler(df: pd.DataFrame, TF: str = "30min", offset: str = "8h", aggression:bool = False) -> pd.DataFrame:
    
    # ['open', 'high', 'low', 'close', 'volume', 'close_time', 'quote_asset_volume', 'number_of_trades', 'taker_buy_base_asset_volume', 'taker_buy_quote_asset_volume', 'ignore', 'datetime']
    
    ohlc_dict = {
            "open": "first" , "high": "max"     , "high": "max",
            "low": "min"    , "close": "last"   , 'volume': 'sum'
        }
    
    if aggression:
        ohlc_dict['number_of_trades'] = 'sum'
        ohlc_dict['taker_buy_base_asset_volume'] = 'sum' 
        # ohlc_dict['taker_sell_vol'] = 'sum'
        
        
    
    df_ori             = df.copy()
    df_ori['datetime'] = pd.to_datetime(df_ori['datetime'])
    df_resampled       = df_ori.resample(TF, on='datetime', offset=offset).agg(ohlc_dict).dropna().reset_index()
    
    # print("Resample", df_resampled)

    return df_resampled, df_ori







    


def numora_template_layout_figure(target_fig: go.Figure, clickmode:str="select+event", hovermode:str="x")-> go.Figure:
    fig = target_fig
    
    # 1. Atur Global Layout (HANYA warna dan margin)
    fig.update_layout(
        template        = "plotly_dark",
        paper_bgcolor   = "#131722",
        plot_bgcolor    = "#131722",
        hovermode       = hovermode,
        clickmode       = clickmode,
        margin          = dict(l=0, r=30, t=0, b=30), # Beri margin kanan untuk angka
        showlegend      = False,
    )
    
    # 2. Gunakan update_xaxes & update_yaxes (Ini otomatis berlaku untuk x1, x2, y1, y2)
    fig.update_xaxes(
        showspikes      = True,
        spikethickness  = 1,
        spikemode       = "across",
        spikedash       = "5px",
        spikesnap       = "cursor",
        
        rangeslider_visible = False, 
    )

    fig.update_yaxes(
        side            = "right",    # Kunci: Semua kolom akan punya sumbu di kanan masing-masing
        showspikes      = True,
        spikethickness  = 1,
        spikemode       = "across",
        spikedash       = "5px",
        spikesnap       = "cursor",
        
        tickformat      = ",.1f",
        gridcolor       = "rgba(43, 43, 67, 0.5)",
    )
    
    return fig



def Show_Opening_Price(target_fig: go.Figure, open_price:float):
    fig = target_fig
    
    fig.add_hline(y=open_price, line_dash="dot", line_width=1, line_color='rgba(255, 255, 255, 0.3)')
    
    return fig



def numora_template_style_candleStick_trace(target_fig: go.Figure)-> go.Figure:
    fig = target_fig
    
    # update_traces akan otomatis diaplikasikan ke semua candlestick di semua subplot
    fig.update_traces(
        # Warna khas Binance/TradingView
        increasing_line_color = '#26A69A', 
        decreasing_line_color = '#EF5350',
        # increasing_fillcolor  = '#26A69A',
        # decreasing_fillcolor  = '#EF5350',
        
        line = dict(width=1),
        
        # Pengaturan Hover Label agar tidak menutupi chart
        hoverlabel = dict(
            bgcolor     = "rgba(30, 34, 45, 0.9)", 
            bordercolor = "rgba(100, 100, 100, 0.5)",
            font        = dict(size=12, color="white"),
        ),
        
        selector = dict(type='candlestick')
    )
    
    
    
    return fig

def numora_loading_chart(msg:str = "⚠️ Data tidak tersedia untuk tanggal tersebut.") ->go.Figure:
    
    loading_fig = go.Figure()
    
    loading_fig.update_layout(
        title=msg,
        template="plotly_dark",
        paper_bgcolor="#131722",
        plot_bgcolor="#131722",
        xaxis=dict(visible=False),
        yaxis=dict(visible=False)
    )
    
    return loading_fig


