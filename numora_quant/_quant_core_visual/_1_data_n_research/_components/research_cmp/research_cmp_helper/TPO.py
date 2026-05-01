# import numpy as np
import pandas as pd
import string
import numpy as np
import plotly.graph_objects as go

from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.parquete_manager import resample_dataframe




from .PriceLevel import (
    calculate_value_area,
    create_price_bins,
    get_row_size,
    )



def Segmented_TPO(df_Session: pd.DataFrame, symbol: str, block_size: str, ticks_per_row: int, va_percent: int, hours:int=24)->list[dict]:
    
    if(hours > 24):
        hours = 24
  
    tpo_results = []
    loop_int    = hours
    loop_time   = f'{loop_int}h' # Bisa diganti "4h", "2h", "30min", dll

    loop_block_size = f'{loop_int * 60 / 48}min'
    
    start_time  = df_Session.iloc[0]['datetime']
    end_time    = df_Session.iloc[-1]['datetime']
    
    # end_time    = start_time + pd.Timedelta(hours=72) alternatif
    
    current_tpo_start = start_time
    delta_loop = pd.Timedelta(loop_time)

  
    while current_tpo_start < end_time:
        current_tpo_end = current_tpo_start + delta_loop

        
        mask_chunk               = (df_Session['datetime'] >= current_tpo_start) & (df_Session["datetime"] < current_tpo_end)
        df_chunk:pd.DataFrame    = df_Session.loc[mask_chunk]

        # Jika di jam ini ada data candle, buatkan TPO-nya
        if not df_chunk.empty:
            
            tpo = Ultra_TPO(df_chunk, symbol, loop_block_size, ticks_per_row, va_percent)
            
            tpo_results.append({

                "Anchor_Time"       : str(current_tpo_start), 
                "Price_Index"       : list(tpo['tpo_profile'].keys()),  
                "TPO_Values"        : list(tpo['tpo_profile'].values()), 
                
                "TPO_Poc"           : float(tpo['tpo_poc']),
                "TPO_Vah"           : float(tpo['tpo_vah']),
                "TPO_Val"           : float(tpo['tpo_val']),
                "TPO_Developing"    : tpo.get('tpo_developing', pd.DataFrame()),
                
                "VP_Values"         : list(tpo['VP_Values'].values()),
                "VP_Values_Bull"    : list(tpo['VP_Values_Bull'].values()),
                "VP_Values_Bear"    : list(tpo['VP_Values_Bear'].values()),
                
                
                "VP_Poc"           : float(tpo['vp_poc']),
                "VP_Vah"           : float(tpo['vp_vah']),
                "VP_Val"           : float(tpo['vp_val']),
                # "VP_Developing"    : tpo.get('tpo_developing', pd.DataFrame()),
                
            })
        
        # lanjut ke waktu selanjutnya
        current_tpo_start = current_tpo_end
    
    return tpo_results
    


def Ultra_TPO(df_1m: pd.DataFrame, symbol: str, block_size: str, ticks_per_row: int, va_percent: int):
    
    from collections import defaultdict
    
    if df_1m.empty: return {
        "tpo_profile"       : dict(), 
        "tpo_developing"    : pd.DataFrame(),
        
        "tpo_poc"           : 0.0, 
        "tpo_vah"           : 0.0, 
        "tpo_val"           : 0.0,
        "row_size"          : 1.0,
        
        "VP_Values"         : dict(),
        "VP_Values_Bull"    : dict(),
        "VP_Values_Bear"    : dict(),
        
        "vp_poc"           : 0.0, 
        "vp_vah"           : 0.0, 
        "vp_val"           : 0.0,
    } 
    
    row_size = int(get_row_size(symbol, ticks_per_row))
    
    global_profile = defaultdict(int)
    
    # 💡 TAMBAHAN: Memori untuk Volume Profile
    bullish_VP_Values   = defaultdict(float)
    bearish_VP_Values   = defaultdict(float)
    VP_Values           = defaultdict(float)
    
    dev_times       = []
    dev_tpo_poc     = []
    dev_tpo_vah     = []
    dev_tpo_val     = []
    dev_tpo_mid     = []
    
    # Memori untuk melacak status sesi 30-menit saat ini
    current_bracket_time = None
    current_bracket_visited = set()
    current_max_tpo = 0
    current_poc_array = []
    current_tpo_poc_price = 0
    
    current_max_vp = 0
    current_vp_poc_price = 0
    dev_vp_poc     = []
    dev_vp_vah     = []
    dev_vp_val     = []
    
    if 'datetime' not in df_1m.columns:
        df_1m = df_1m.reset_index()

    # 💡 EFISIENSI MAKSIMAL: Gunakan itertuples() alih-alih iterrows(). 
    # Kecepatannya bisa 50x sampai 100x lebih cepat!
    for row in df_1m.itertuples(index=False):
        current_time = row.datetime
        
       
        bracket_time = current_time.floor(block_size)
        
        
        if bracket_time != current_bracket_time:
            current_bracket_visited.clear()
            current_bracket_time = bracket_time
            
        
        upper_bin = int(np.ceil(row.high / row_size) * row_size)
        lower_bin = int(np.ceil(row.low / row_size) * row_size)
        
        # =========================================================
        # 💡 INTI VOLUME PROFILE: Klasifikasi & Porsi (Uniform Slice)
        # =========================================================
        # 1. Tentukan arah lilin
        is_bullish = row.close >= row.open
        
        # 2. Hitung jumlah baris harga (level TPO) yang disentuh lilin ini
        num_bins = int((upper_bin - lower_bin) / row_size) + 1
        
        # 3. Potong volume sama rata untuk setiap level yang disentuhnya
        vol_per_bin = row.volume / num_bins if num_bins > 0 else 0
        # =========================================================
        
       
        for x in range(lower_bin, upper_bin + row_size, row_size):
            
            if x not in current_bracket_visited:
                current_bracket_visited.add(x)
                global_profile[x] += 1
                
                if( global_profile[x] > current_max_tpo):
                    current_max_tpo = global_profile[x]
                    current_poc_array.clear()
                    current_poc_array = [x]
                    
                elif(current_max_tpo == global_profile[x] ):
                    if x not in current_poc_array:
                        current_poc_array.append(x)
                        
            #VP
            # 💡 INJEKSI KE DICTIONARY VOLUME
            if is_bullish:
                bullish_VP_Values[x] += vol_per_bin
                VP_Values[x] += vol_per_bin
                
            else:
                bearish_VP_Values[x] += vol_per_bin
                VP_Values[x] += vol_per_bin
                        
                        
            if(VP_Values[x] > current_max_vp):
                current_max_vp = VP_Values[x]
                current_vp_poc_price = x
                        
                
        current_keys = global_profile.keys()
        current_tpo_mid = (max(current_keys) + min(current_keys)) / 2
        
        # mencari TPO POC apabila ada nilai kembar
        if(len(current_poc_array) == 1):
            current_tpo_poc_price = current_poc_array[0]
        elif(len(current_poc_array) > 1):
            current_tpo_poc_price = min(current_poc_array, key=lambda x: (abs(x - current_tpo_mid), x))


        current_tpo_vah, current_tpo_val = Generate_Value_Area(dict(global_profile), row_size, va_percent, current_tpo_poc_price)
        
        current_vp_vah, current_vp_val   = Generate_Value_Area(dict(VP_Values), row_size, va_percent, current_vp_poc_price)
        
        
        # Simpan jejak historis
        dev_times.append(current_time)
        dev_tpo_poc.append(float(current_tpo_poc_price))
        dev_tpo_vah.append(float(current_tpo_vah))
        dev_tpo_val.append(float(current_tpo_val))
        
        dev_tpo_mid.append(float(current_tpo_mid))
        
        dev_vp_poc.append(float(current_vp_poc_price))
        dev_vp_vah.append(float(current_vp_vah))
        dev_vp_val.append(float(current_vp_val))
       
        
        
    df_developing = pd.DataFrame({
        "datetime"  : dev_times,
        "tpo_poc"   : dev_tpo_poc,
        "tpo_vah"   : dev_tpo_vah,
        "tpo_val"   : dev_tpo_val,
        "tpo_mid"   : dev_tpo_mid,
        
        "vp_poc"   : dev_tpo_poc,
        "vp_vah"   : dev_tpo_vah,
        "vp_val"   : dev_tpo_val,
    })
    
    
    return {
        "row_size"          : row_size,
        
        "tpo_profile"       : dict(global_profile), 
        "tpo_developing"    : df_developing, 
        
        "tpo_poc"           : float(dev_tpo_poc[-1]) if dev_tpo_poc else 0.0,
        "tpo_vah"           : float(dev_tpo_vah[-1]) if dev_tpo_vah else 0.0,
        "tpo_val"           : float(dev_tpo_val[-1]) if dev_tpo_val else 0.0,
        
        
        # 💡 VOLUME PROFILE
        "VP_Values"         : dict(VP_Values),
        "VP_Values_Bull"    : dict(bullish_VP_Values),
        "VP_Values_Bear"    : dict(bearish_VP_Values),
        
        "vp_poc"           : float(dev_vp_poc[-1]) if dev_vp_poc else 0.0,
        "vp_vah"           : float(dev_vp_vah[-1]) if dev_vp_vah else 0.0,
        "vp_val"           : float(dev_vp_val[-1]) if dev_vp_val else 0.0,
        
    }





    
def Generate_Value_Area(Price_Bins:dict[float,int], Tick:int, VA_Percent: int = 70, POC_Price:int = 0):
    
    Price_Bins          = dict(sorted(Price_Bins.items()))
    TPO_Total           = sum(Price_Bins.values())
    
    
    
    TPO_Target_Val      = TPO_Total * (VA_Percent / 100)
    TPO_Current_Val     = Price_Bins[POC_Price]
    
    VAH_Price = POC_Price
    VAL_Price = POC_Price
    
    while TPO_Current_Val < TPO_Target_Val:
        Next_VAH = Price_Bins[VAH_Price + Tick] if (VAH_Price + Tick) in Price_Bins else 0
        Next_VAL = Price_Bins[VAL_Price - Tick] if (VAL_Price - Tick) in Price_Bins else 0
    
        if(Next_VAH == 0 and Next_VAL == 0):
            break
        
        if Next_VAH >= Next_VAL:
            VAH_Price       += Tick
            TPO_Current_Val += Next_VAH
            
        else :
            VAL_Price       -= Tick
            TPO_Current_Val += Next_VAL
        
        if Next_VAH == 1:
            VAH_Price       += Tick
            TPO_Current_Val += Next_VAH 
            
        if Next_VAL == 1:
            VAL_Price       -= Tick
            TPO_Current_Val += Next_VAL
        
    
    
    return VAH_Price, VAL_Price





def TPO_Figure(target_fig:go.Figure, tpo_results:list, Hours_Segment:int = 24, col_index:int=1)->go.Figure:
    
    fig                 = target_fig
    loop_int            = Hours_Segment
    # MAX_TPO_WIDTH_MS    = loop_int * (60/100) * 60 * 60000 
    MAX_TPO_WIDTH_MS    = loop_int * (60/100) * 60 * 60000  if len(tpo_results) == 1 else 86400000
    

    if tpo_results:
        
        for tpo_item in tpo_results:
            
            Anchor_Time     = pd.to_datetime(tpo_item["Anchor_Time"])
            profile_prices  = tpo_item["Price_Index"]
            
            
            if len(profile_prices) > 1:
                tick_size = abs(profile_prices[1] - profile_prices[0])
            else:
                tick_size = 10 # Angka aman jika hanya ada 1 baris harga
                
            bar_thickness = tick_size * 1
            
            # Kalkulasi Skala Milidetik (Horizontal)
            max_profile_value = max(tpo_item["TPO_Values"])
            
            if max_profile_value > 0:
                ms_per_unit = MAX_TPO_WIDTH_MS / max_profile_value
            else:
                ms_per_unit = 60000
                
                
            
            widths_in_ms    = [v * ms_per_unit for v in tpo_item["TPO_Values"]]
            max_width_time  = Anchor_Time + pd.Timedelta(milliseconds=MAX_TPO_WIDTH_MS)
            
            vah, val, poc   = tpo_item['TPO_Vah'], tpo_item['TPO_Val'], tpo_item['TPO_Poc']
            
            # Sedikit penyesuaian warna agar lebih solid (Opacity dinaikkan ke 0.5)
            tpo_colors          = [  'rgba(255, 255, 255, 0.3)' if price == poc else 'rgba(46, 139, 87, 0.3)' if val <= price <= vah  else 'rgba(54, 60, 78, 0.3)' for price in profile_prices]
            tpo_border_colors   = [  'rgba(255, 255, 255, 0.5)' if price == poc else 'rgba(46, 139, 87, 0.5)' if val <= price <= vah  else 'rgba(54, 60, 78, 0.3)' for price in profile_prices]
            
            
            y_shifted = [price - (tick_size/2) for price in profile_prices]
            
            # y_shifted_poc = [price - (tick_size/2) if price == poc price for price in profile_prices]
            
            # 3. Trace Histogram TPO
            fig.add_trace(go.Bar(
                    name='TPO Profile',
                    
                    y                   = y_shifted,
                    x                   = widths_in_ms,
                    base                = Anchor_Time, 
                    orientation         = 'h',
                    marker_color        = tpo_colors, 
                    marker_line_width   = 1, 
                    marker_line_color   = tpo_border_colors,
                    hoverinfo           = 'skip',
                    showlegend          = False,
                    
                    
                        
                    # offsetgroup=str(Anchor_Time), 
            
                    width               = bar_thickness,
                    # text                = tpo_item["TPO_Values"],
                    # text_auto           = True,
                    # xaxis="x1",
                ),
                row=1, col=col_index
            )
                
            
            
            
            # style
            offset      = bar_thickness / 2
            Line_VAH    = vah
            Line_VAL    = val - tick_size
            Line_POC    = poc - offset
            
            max_width_line_shape = Anchor_Time + pd.Timedelta(milliseconds=(loop_int * 60 * 60000 ))
            
            # fig.add_shape(type="line", x0=Anchor_Time, x1=max_width_line_shape, y0=tpo_item["Price_Index"][0], y1=tpo_item["Price_Index"][0], line=dict(color="rgba(255, 255, 255, 0.3)", width=1))

            # Garis POC
            # fig.add_shape(type="line", xref="x2", yref="y2", x0=max_width_time, x1=max_width_line_shape, y0=Line_POC, y1=Line_POC, line=dict(color="rgba(255, 255, 255, 0.7)", width=1,   ))
            # fig.add_shape(type="line", xref="x2", yref="y2", x0=Anchor_Time, x1=max_width_line_shape, y0=Line_VAH , y1=Line_VAH , line=dict(color="rgba(224, 137, 237, 0.7)", width=1, dash="dot", ))
            # fig.add_shape(type="line", xref="x2", yref="y2", x0=Anchor_Time, x1=max_width_line_shape, y0=Line_VAL , y1=Line_VAL , line=dict(color="rgba(150, 237, 137, 0.7)", width=1, dash="dot", ))
            
            
            
            fig.add_shape(type="line", xref="x1", yref="y1", x0=max_width_time, x1=max_width_line_shape, y0=Line_POC, y1=Line_POC, line=dict(color="rgba(255, 255, 255, 0.7)", width=1,   ))
            fig.add_shape(type="line", xref="x1", yref="y1", x0=Anchor_Time, x1=max_width_line_shape, y0=Line_VAH , y1=Line_VAH , line=dict(color="rgba(224, 137, 237, 0.7)", width=1, dash="dot", ))
            fig.add_shape(type="line", xref="x1", yref="y1", x0=Anchor_Time, x1=max_width_line_shape, y0=Line_VAL , y1=Line_VAL , line=dict(color="rgba(150, 237, 137, 0.7)", width=1, dash="dot", ))
            
            
            
            # DEVELOPING TPO
            df_dev = tpo_item["TPO_Developing"]
            
            if df_dev is not None and not df_dev.empty:
        
                Line_VAH = df_dev['tpo_vah']
                Line_VAL = df_dev['tpo_val'] - tick_size
                Line_POC = df_dev['tpo_poc'] - offset
                Line_Mid = df_dev['tpo_mid']
                
            #     # Line_POC_Width = [2 if poc == poc_val else 1 for poc_val in df_dev['poc']]
                
                fig.add_trace(go.Scatter(
                        x=df_dev['datetime'], 
                        y=Line_Mid,
                        mode='lines',
                        name='Dev. Mid',
                        line=dict(color='rgba(237, 174, 137, 1)', width=1, shape='hv'),
                        hoverinfo='skip',
                        showlegend=False,
                        # xaxis="x2",
                    ),
                    row=1, 
                    col=1
                )
        
                # fig.add_trace(go.Scatter(
                #     x=df_dev['datetime'], 
                #     y=Line_POC,
                #     mode='lines',
                #     name='Dev. POC',
                #     # KUNCI: shape='hv' membuat garis patah-patah/berundak
                #     line=dict(color='rgba(255, 255, 255, 0.4)', width=2, shape='hv',  dash="dot"),
                #     hoverinfo='skip',
                #     showlegend=False,
                #     xaxis="x2",
                # ))

                # # Garis Developing VAH (Dash Biru)
                # fig.add_trace(go.Scatter(
                #     x=df_dev['datetime'],
                #     y=Line_VAH,
                #     mode='lines',
                #     name='Dev. VAH',
                #     line=dict(color='rgba(224, 137, 237, 0.4)', width=2, dash='dot', shape='hv'),
                #     hoverinfo='skip',
                #     showlegend=False,
                #     xaxis="x2",
                # ))

                # # Garis Developing VAL (Dash Biru)
                # fig.add_trace(go.Scatter(
                #     x=df_dev['datetime'],
                #     y=Line_VAL,
                #     mode='lines',
                #     name='Dev. VAL',
                #     line=dict(color='rgba(150, 237, 137, 0.4)', width=2, dash='dot', shape='hv'),
                #     hoverinfo='skip',
                #     showlegend=False,
                #     xaxis="x2",
                # ))
            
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
            # overlaying='x', # Menimpa sumbu X utama
            # matches='x',    # Kunci pergerakan zoom/pan agar selalu sinkron dengan sumbu X utama
            visible=False   # Sembunyikan garis dan angkanya agar tidak tumpang tindih
        )
    )

    return fig


def VP_Figure(target_fig:go.Figure, tpo_results:list, Hours_Segment:int = 24 )->go.Figure:
    
    fig                 = target_fig
    loop_int            = Hours_Segment
    MAX_TPO_WIDTH_MS    = 1 if len(tpo_results) == 1 else 86400000
    

    if tpo_results:
        
        for tpo_item in tpo_results:
            
            Anchor_Time     = pd.to_datetime(tpo_item["Anchor_Time"])
            profile_prices  = tpo_item["Price_Index"]
            
            
            if len(profile_prices) > 1:
                tick_size = abs(profile_prices[1] - profile_prices[0])
            else:
                tick_size = 10 # Angka aman jika hanya ada 1 baris harga
                
            bar_thickness = tick_size * 1
            
            # Kalkulasi Skala Milidetik (Horizontal)
            max_volume_value = max(tpo_item["VP_Values"])
                
                
            if max_volume_value > 0:
                volume_to_ms_ratio = MAX_TPO_WIDTH_MS / max_volume_value
            else:
                volume_to_ms_ratio = 0
                
                
            
            widths_in_ms    = [v * volume_to_ms_ratio for v in tpo_item["VP_Values"]]
            max_width_time  = Anchor_Time + pd.Timedelta(milliseconds=MAX_TPO_WIDTH_MS)
            
            vah, val, poc, tpo_poc   = tpo_item['VP_Vah'], tpo_item['VP_Val'], tpo_item['VP_Poc'], tpo_item['TPO_Poc']
            
            # Sedikit penyesuaian warna agar lebih solid (Opacity dinaikkan ke 0.5)
            tpo_colors          = [ 'rgba(242, 255, 56, 0.5)' if price == tpo_poc else 'rgba(255, 255, 255, 0.5)' if price == poc else 'rgba(46, 139, 87, 0.3)' if val <= price <= vah  else 'rgba(54, 60, 78, 0.3)' for price in profile_prices]
            tpo_border_colors   = [  'rgba(255, 255, 255, 0.5)' if price == poc else 'rgba(46, 139, 87, 0.5)' if val <= price <= vah  else 'rgba(54, 60, 78, 0.3)' for price in profile_prices]
             
            
            # rgb(242 255 56)
            y_shifted = [price - (tick_size/2) for price in profile_prices]
            
            # y_shifted_poc = [price - (tick_size/2) if price == poc price for price in profile_prices]
            
            # 3. Trace Histogram TPO
            fig.add_trace(go.Bar(
                    name='TPO Profile',
                    
                    y                   = y_shifted,
                    x                   = widths_in_ms,
                    base                = Anchor_Time, 
                    orientation         = 'h',
                    marker_color        = tpo_colors, 
                    marker_line_width   = 1, 
                    marker_line_color   = tpo_border_colors,
                    hoverinfo           = 'skip',
                    showlegend          = False,
                    
                    
                        
                    # offsetgroup=str(Anchor_Time),
            
                    width               = bar_thickness,
                    # text                = tpo_item["TPO_Values"],
                    # text_auto           = True,
                    # xaxis="x1",
                ),
                row=1, col=2
            )
                
            
            
            
            # style
            offset      = bar_thickness / 2
            Line_VAH    = vah
            Line_VAL    = val - tick_size
            Line_POC    = poc - offset
            
            max_width_line_shape = Anchor_Time + pd.Timedelta(milliseconds=(loop_int * 60 * 60000 ))
            
            # fig.add_shape(type="line", x0=Anchor_Time, x1=max_width_line_shape, y0=tpo_item["Price_Index"][0], y1=tpo_item["Price_Index"][0], line=dict(color="rgba(255, 255, 255, 0.3)", width=1))

            # Garis POC
            # fig.add_shape(type="line", xref="x2", yref="y2", x0=max_width_time, x1=max_width_line_shape, y0=Line_POC, y1=Line_POC, line=dict(color="rgba(255, 255, 255, 0.7)", width=1,   ))
            # fig.add_shape(type="line", xref="x2", yref="y2", x0=Anchor_Time, x1=max_width_line_shape, y0=Line_VAH , y1=Line_VAH , line=dict(color="rgba(224, 137, 237, 0.7)", width=1, dash="dot", ))
            # fig.add_shape(type="line", xref="x2", yref="y2", x0=Anchor_Time, x1=max_width_line_shape, y0=Line_VAL , y1=Line_VAL , line=dict(color="rgba(150, 237, 137, 0.7)", width=1, dash="dot", ))
            
            # fig.add_shape(type="line", xref="x2", yref="y2", x0=max_width_time, x1=max_width_line_shape, y0=Line_POC, y1=Line_POC, line=dict(color="rgba(255, 255, 255, 0.7)", width=1,   ))
            # fig.add_shape(type="line", xref="x2", yref="y2", x0=Anchor_Time, x1=max_width_line_shape, y0=Line_VAH , y1=Line_VAH , line=dict(color="rgba(224, 137, 237, 0.7)", width=1, dash="dot", ))
            # fig.add_shape(type="line", xref="x2", yref="y2", x0=Anchor_Time, x1=max_width_line_shape, y0=Line_VAL , y1=Line_VAL , line=dict(color="rgba(150, 237, 137, 0.7)", width=1, dash="dot", ))
            
            
            
            # DEVELOPING TPO
            df_dev = tpo_item["TPO_Developing"]
            
            if df_dev is not None and not df_dev.empty:
        
                Line_VAH = df_dev['tpo_vah']
                Line_VAL = df_dev['tpo_val'] - tick_size
                Line_POC = df_dev['tpo_poc'] - offset
                Line_Mid = df_dev['tpo_mid']
                
            #     # Line_POC_Width = [2 if poc == poc_val else 1 for poc_val in df_dev['poc']]
                
                # fig.add_trace(go.Scatter(
                #         x=df_dev['datetime'], 
                #         y=Line_Mid,
                #         mode='lines',
                #         name='Dev. Mid',
                #         line=dict(color='rgba(237, 174, 137, 1)', width=1, shape='hv'),
                #         hoverinfo='skip',
                #         showlegend=False,
                #         # xaxis="x2",
                #     ),
                #     row=1, 
                #     col=2
                # )
        
                # fig.add_trace(go.Scatter(
                #     x=df_dev['datetime'], 
                #     y=Line_POC,
                #     mode='lines',
                #     name='Dev. POC',
                #     # KUNCI: shape='hv' membuat garis patah-patah/berundak
                #     line=dict(color='rgba(255, 255, 255, 0.4)', width=2, shape='hv',  dash="dot"),
                #     hoverinfo='skip',
                #     showlegend=False,
                #     xaxis="x2",
                # ))

                # # Garis Developing VAH (Dash Biru)
                # fig.add_trace(go.Scatter(
                #     x=df_dev['datetime'],
                #     y=Line_VAH,
                #     mode='lines',
                #     name='Dev. VAH',
                #     line=dict(color='rgba(224, 137, 237, 0.4)', width=2, dash='dot', shape='hv'),
                #     hoverinfo='skip',
                #     showlegend=False,
                #     xaxis="x2",
                # ))

                # # Garis Developing VAL (Dash Biru)
                # fig.add_trace(go.Scatter(
                #     x=df_dev['datetime'],
                #     y=Line_VAL,
                #     mode='lines',
                #     name='Dev. VAL',
                #     line=dict(color='rgba(150, 237, 137, 0.4)', width=2, dash='dot', shape='hv'),
                #     hoverinfo='skip',
                #     showlegend=False,
                #     xaxis="x2",
                # ))
            
    # Harus ada fig.update_layout(barmode='overlay', ...) di akhir agar histogram tidak menumpuk aneh 
    
    fig.update_layout(
        barmode='overlay',
        
        # xaxis=dict(
        #     type='date',
        #     showspikes=True, 
        #     spikemode="across"
        # ),
        
        # xaxis2=dict(
        #     type='date',
        #     overlaying='x2', # Menimpa sumbu X utama
        #     matches='x2',    # Kunci pergerakan zoom/pan agar selalu sinkron dengan sumbu X utama
        #     visible=False   # Sembunyikan garis dan angkanya agar tidak tumpang tindih
        # )
    )

    return fig  







# pakai belakangan 
def generate_tpo_heatmap_trace(tpo_results: list, symbol:str, ticks_per_row:int)-> go.Figure:
    """
    Mengubah array tpo_results menjadi trace go.Heatmap.
    """
    
    row_size = int(get_row_size(symbol, ticks_per_row))
    
    
    if not tpo_results:
        return None
    
    

    # 1. Kumpulkan semua titik Waktu (Sumbu X)
    x_times = [item['Anchor_Time'] for item in tpo_results]

    # 2. Cari Harga Terendah dan Tertinggi dari SELURUH layar
    all_prices = []
    for item in tpo_results:
        all_prices.extend(item['Price_Index'])
        
    # print("all_prices", all_prices)
        
    if not all_prices:
        return None

    min_price = min(all_prices)
    max_price = max(all_prices)

    # 3. Buat Sumbu Y yang kontinu (Tanpa ada harga yang bolong)
    # np.arange butuh batas atas dilebihkan sedikit agar harga tertinggi ikut masuk
    y_prices = np.arange(min_price, max_price + row_size, row_size)

    # 4. Siapkan Matriks Z (TPO Count / Volume Density)
    # Bentuk matriks: [jumlah_baris_harga, jumlah_kolom_waktu], isi dengan 0
    z_matrix = np.zeros((len(y_prices), len(x_times)))

    # Dictionary untuk pencarian index super cepat (The Quant Way)
    price_to_index = {price: i for i, price in enumerate(y_prices)}

    # 5. Isi Matriks Z dengan nilai TPO dari masing-masing sesi
    for x_idx, item in enumerate(tpo_results):
        prices = item['Price_Index']
        values = item['TPO_Values']

        for p, v in zip(prices, values):
            if p in price_to_index:
                y_idx = price_to_index[p]
                z_matrix[y_idx][x_idx] = v

    # 6. Bersihkan angka 0 menjadi None agar transparan di chart (Opsional tapi direkomendasikan)
    # Jika bernilai 0, Plotly tidak akan mewarnainya (tembus pandang ke background)
    z_matrix = np.where(z_matrix == 0, np.nan, z_matrix)

    # print("z_matrix", z_matrix)
    # 7. Rakit trace Heatmap
    # fig_ori_copy.add_traces(go.Heatmap(
    #     x=x_times,
    #     y=y_prices,
    #     z=z_matrix,
    #     # Pilihan warna khas Quant: 'Blues', 'Viridis', 'Plasma', atau 'Inferno'
    #     colorscale='Blues', 
        
    #     # 💡 SANGAT PENTING UNTUK CHART TRADING:
    #     opacity=0.6,          # Buat transparan agar Candlestick di depannya tetap terlihat
    #     showscale=False,      # Matikan colorbar di samping agar chart tetap bersih
    #     hoverinfo='x+y+z',    # Tooltip rapi saat di-hover
    #     name='Liquidity Map'
    # ))

    return x_times, y_prices, z_matrix

     # x_times, y_prices, z_matrix = generate_tpo_heatmap_trace(tpo_results, "BTCUSDT", TPO_TICKS_PER_ROW)
           
       
        
        # # 2. SHIFTING SUMBU X (Agar Rata Kiri dengan Candlestick)
        # # Kita geser titik pusat Heatmap ke depan sebanyak SETENGAH dari loop_time (misal: +2 Jam)
        # shift_delta = pd.Timedelta(hours=loop_int / 2)
        # x_times_shifted = [pd.to_datetime(x) + shift_delta for x in x_times]
        
        # # 3. Masukkan Heatmap
        # fig.add_traces(go.Heatmap(
        #     x=x_times_shifted,    # Gunakan sumbu X yang sudah digeser!
        #     y=y_prices,
        #     z=z_matrix,
        #     # # colorscale='Blues', 
        #     # colorbar_bgcolor ='rgba(255, 255, 255, 1)',
        #     # colorbar_bordercolor='rgba(255, 255, 255, 1)',
        #     opacity=0.6,          
        #     showscale=False,      
        #     hoverinfo='x+y+z',    
        #     name='Liquidity Map',
        #     # zsmooth=False         # Pastikan ini False agar kotak TPO terlihat tegas
        # ))
      



