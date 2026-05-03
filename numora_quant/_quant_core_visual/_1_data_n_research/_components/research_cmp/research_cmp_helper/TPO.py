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



def Segmented_TPO(df_Session: pd.DataFrame, symbol: str, block_size: str, ticks_per_row: int, va_percent: int, hours:int=24, df_aggTrades: pd.DataFrame = None)->list[dict]:
    
    if(hours > 24):
        hours = 24
  
    tpo_results = []
    loop_int    = hours
    loop_time   = f'{loop_int}h' 

    loop_block_size = f'{loop_int * 60 / 48}min'
    
    start_time  = df_Session.iloc[0]['datetime']
    end_time    = df_Session.iloc[-1]['datetime']
    
    current_tpo_start = start_time
    delta_loop = pd.Timedelta(loop_time)

    while current_tpo_start < end_time:
        current_tpo_end = current_tpo_start + delta_loop
        
        mask_chunk               = (df_Session['datetime'] >= current_tpo_start) & (df_Session["datetime"] < current_tpo_end)
        df_chunk:pd.DataFrame    = df_Session.loc[mask_chunk]

        # Jika di jam ini ada data candle, buatkan TPO-nya menggunakan Klines (Cepat & Ringan)
        if not df_chunk.empty:
            tpo = Ultra_TPO(df_chunk, symbol, loop_block_size, ticks_per_row, va_percent)
            
            # ====================================================================
            # 💡 INJEKSI AGGTRADES (MENGIKUTI CETAKAN KEYS DARI ULTRA_TPO!)
            # ====================================================================
            if df_aggTrades is not None and not df_aggTrades.empty:
                mask_agg = (df_aggTrades['datetime'] >= current_tpo_start) & (df_aggTrades['datetime'] < current_tpo_end)
                chunk_agg = df_aggTrades.loc[mask_agg]
                
                if not chunk_agg.empty:
                    row_size = int(get_row_size(symbol, ticks_per_row))
                    chunk_agg = chunk_agg.copy()
                    
                    # 1. Bulatkan harga aggTrades agar BISA DICOCOKKAN dengan keys Ultra_TPO
                    chunk_agg['matched_key'] = (np.ceil(chunk_agg['price'] / row_size) * row_size).astype(int)
                    
                    # 2. Sanitasi Boolean
                    maker_str = chunk_agg['is_buyer_maker'].astype(str).str.lower()
                    chunk_agg['vol_bear'] = np.where(maker_str.isin(['true', '1', 't']), chunk_agg['quantity'], 0.0)
                    chunk_agg['vol_bull'] = np.where(maker_str.isin(['false', '0', 'f']), chunk_agg['quantity'], 0.0)
                    
                    # 3. Jumlahkan secara kilat menggunakan kunci yang sudah dibulatkan
                    grouped = chunk_agg.groupby('matched_key')[['vol_bull', 'vol_bear', 'quantity']].sum()
                    
                    # 4. 💡 REQUEST MAS SURYA: Pakai Keys murni dari Ultra_TPO!
                    vp_bull = {}
                    vp_bear = {}
                    vp_total = {}
                    
                    for price_key in tpo['tpo_profile'].keys(): # <-- Loop pakai cetakan asli Anda
                        if price_key in grouped.index:
                            vp_bull[price_key]  = float(grouped.loc[price_key, 'vol_bull'])
                            vp_bear[price_key]  = float(grouped.loc[price_key, 'vol_bear'])
                            vp_total[price_key] = float(grouped.loc[price_key, 'quantity'])
                        else:
                            # Jika harga ini ada di Klines tapi kebetulan kosong di aggTrades, isi 0
                            vp_bull[price_key]  = 0.0
                            vp_bear[price_key]  = 0.0
                            vp_total[price_key] = 0.0
                    
                    # Timpa hasil Klines dengan data presisi ini
                    tpo['VP_Values']      = vp_total
                    tpo['VP_Values_Bull'] = vp_bull
                    tpo['VP_Values_Bear'] = vp_bear
                    
                    if vp_total:
                        vp_poc = max(vp_total, key=vp_total.get)
                        vp_vah, vp_val = Generate_Value_Area(vp_total, row_size, va_percent, vp_poc)
                        tpo['vp_poc'] = float(vp_poc)
                        tpo['vp_vah'] = float(vp_vah)
                        tpo['vp_val'] = float(vp_val)
            # ====================================================================

            # Karena sekarang VP_Values dipaksa mengikuti tpo_profile.keys(), 
            # penyusunan index akhirnya menjadi SANGAT SEDERHANA dan bersih:
            price_index = sorted(list(tpo['tpo_profile'].keys()))
            
            tpo_values = [tpo['tpo_profile'].get(p, 0) for p in price_index]
            vp_values  = [tpo['VP_Values'].get(p, 0.0) for p in price_index]
            vp_bull    = [tpo['VP_Values_Bull'].get(p, 0.0) for p in price_index]
            vp_bear    = [tpo['VP_Values_Bear'].get(p, 0.0) for p in price_index]

            tpo_results.append({
                "Anchor_Time"       : str(current_tpo_start), 
                "Price_Index"       : price_index,  
                "TPO_Values"        : tpo_values, 
                
                "TPO_Poc"           : float(tpo['tpo_poc']),
                "TPO_Vah"           : float(tpo['tpo_vah']),
                "TPO_Val"           : float(tpo['tpo_val']),
                "TPO_Developing"    : tpo.get('tpo_developing', pd.DataFrame()),
                
                "VP_Values"         : vp_values,
                "VP_Values_Bull"    : vp_bull,
                "VP_Values_Bear"    : vp_bear,
                
                "VP_Poc"            : float(tpo['vp_poc']),
                "VP_Vah"            : float(tpo['vp_vah']),
                "VP_Val"            : float(tpo['vp_val']),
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


# def TPO_Figure(target_fig:go.Figure, tpo_results:list, Hours_Segment:int = 24, col_index:int=1)->go.Figure:
    
    fig = target_fig
    loop_int = Hours_Segment
    MAX_TPO_WIDTH_MS = loop_int * (60/100) * 60 * 60000 if len(tpo_results) == 1 else 86400000
    
    if tpo_results:
        for tpo_item in tpo_results:
            Anchor_Time = pd.to_datetime(tpo_item["Anchor_Time"])
            profile_prices = tpo_item["Price_Index"]
            tpo_counts = tpo_item["TPO_Values"] # Jumlah huruf/bracket di level tersebut
            
            if len(profile_prices) > 1:
                tick_size = abs(profile_prices[1] - profile_prices[0])
            else:
                tick_size = 10
                
            bar_thickness = tick_size * 1
            max_profile_value = max(tpo_counts)
            
            ms_per_unit = MAX_TPO_WIDTH_MS / max_profile_value if max_profile_value > 0 else 60000
            widths_in_ms = [v * ms_per_unit for v in tpo_counts]
            
            # --- BAGIAN PICTOGRAM ---
            # Kita buat string karakter berulang berdasarkan jumlah TPO_Values
            # Mas bisa ganti 'X' dengan karakter bracket dinamis (A, B, C...) jika datanya ada
            pictogram_text = ["X" * int(v) for v in tpo_counts] 
            
            vah, val, poc = tpo_item['TPO_Vah'], tpo_item['TPO_Val'], tpo_item['TPO_Poc']
            
            tpo_colors = ['rgba(255, 255, 255, 0.4)' if price == poc else 'rgba(46, 139, 87, 0.4)' if val <= price <= vah else 'rgba(54, 60, 78, 0.4)' for price in profile_prices]
            
            y_shifted = [price - (tick_size/2) for price in profile_prices]
            
            fig.add_trace(go.Bar(
                    name='TPO Pictogram',
                    y=y_shifted,
                    x=widths_in_ms,
                    base=Anchor_Time, 
                    orientation='h',
                    marker_color=tpo_colors, 
                    
                    # Pengaturan Teks Pictogram
                    text=pictogram_text,
                    textposition='inside',
                    insidetextanchor='start', # Teks mulai dari kiri (Anchor_Time)
                    textfont=dict(size=10, color="white", family="Courier New"), # Font monospaced agar rapi
                    
                    marker_line_width=0, # Hilangkan border agar terlihat seperti tumpukan huruf
                    hoverinfo='skip',
                    showlegend=False,
                    width=bar_thickness,
                ),
                row=1, col=col_index
            )
            
            # ... (Sisa kode untuk shapes/garis POC tetap sama) ...
    
    fig.update_layout(barmode='overlay')
    return fig


def TPO_Figure(target_fig:go.Figure, tpo_results:list, Hours_Segment:int = 24, col_index:int=1)->go.Figure:
    
    fig                 = target_fig
    loop_int            = Hours_Segment
    MAX_TPO_WIDTH_MS    = ((Hours_Segment * 60) / 48) * 60000 
    # MAX_TPO_WIDTH_MS    = loop_int * (60/100) * 60 * 60000  if len(tpo_results) == 1 else 86400000
    

    if tpo_results:
        
        for tpo_item in tpo_results:
            
            Anchor_Time     = pd.to_datetime(tpo_item["Anchor_Time"])
            profile_prices  = tpo_item["Price_Index"]
            tpo_counts      = tpo_item["TPO_Values"]
            
            if len(profile_prices) > 1:
                tick_size = abs(profile_prices[1] - profile_prices[0])
            else:
                tick_size = 10 # Angka aman jika hanya ada 1 baris harga
                
            bar_thickness = tick_size * 1
            
            # Kalkulasi Skala Milidetik (Horizontal)
            max_profile_value = max(tpo_item["TPO_Values"])
            
            if max_profile_value > 0:
                ms_per_unit = MAX_TPO_WIDTH_MS * max_profile_value
            else:
                ms_per_unit = 60000
                
            
            # widths_in_ms    = [v * ms_per_unit for v in tpo_item["TPO_Values"]]
            max_width_time  = Anchor_Time + pd.Timedelta(milliseconds=MAX_TPO_WIDTH_MS * max_profile_value)
            
            vah, val, poc, vp_poc = tpo_item['TPO_Vah'], tpo_item['TPO_Val'], tpo_item['TPO_Poc'], tpo_item['VP_Poc']
            
            # tpo_colors = ['rgba(255, 255, 255, 0.4)' if price == poc else 'rgba(46, 139, 87, 0.4)' if val <= price <= vah else 'rgba(54, 60, 78, 0.4)' for price in profile_prices]
            tpo_colors = [ 'rgba(242, 255, 56, 0.5)' if price == vp_poc else 'rgba(255, 255, 255, 0.5)' if price == poc else 'rgba(46, 139, 87, 0.3)' if val <= price <= vah  else 'rgba(54, 60, 78, 0.3)' for price in profile_prices]
            
            y_shifted = [price - (tick_size/2) for price in profile_prices]
            
            
            # 1. Siapkan array untuk "Balok Lego" kita
            x_widths = [] # Lebar horizontal (konstan 30 menit)
            x_bases  = [] # Titik awal waktu (Anchor)
            y_prices = [] # Posisi harga
            c_colors = [] # Warna
            
            for tpo_count, price_level, color in zip(tpo_item["TPO_Values"], y_shifted, tpo_colors):
                
                for i in range(int(tpo_count)):
                    # Titik mulai balok ini
                    x_pos = Anchor_Time + pd.Timedelta(milliseconds=(MAX_TPO_WIDTH_MS * i))
                    
                    x_bases.append(x_pos)
                    y_prices.append(price_level)
                    c_colors.append(color)
                    
                    # Lebar balok selalu 30 Menit (1.800.000 ms)
                    x_widths.append(MAX_TPO_WIDTH_MS)

            # 2. Cetak ribuan balok kecil ini dalam SATU Bar Trace
            fig.add_trace(go.Bar(
                    name='TPO Pictogram',
                    orientation='h', # Horizontal
                    
                    x       =   x_widths,      # Panjang setiap kotak ke kanan
                    base    =   x_bases,    # Posisi awal waktu setiap kotak
                    y       =   y_prices,      # Posisi harga
                    
                    # 💡 INI KUNCINYA: Ketebalan kotak di sumbu Y (Harga)
                    # Karena menggunakan go.Bar, dia akan menempel sempurna tanpa celah!
                    width=tick_size, 
                    
                    marker=dict(
                        color=c_colors,
                        # Garis tepi agar baloknya terlihat terpisah seperti Pictogram
                        line=dict(width=1, color="rgba(0,0,0,0.4)") 
                    ),
                    
                    hoverinfo='skip',
                    showlegend=False,
                ),
                row=1, 
                col=col_index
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
            tpo_colors          = [ 'rgba(255, 255, 255, 0.5)' if price == tpo_poc else 'rgba(242, 255, 56, 0.5)' if price == poc else 'rgba(46, 139, 87, 0.3)' if val <= price <= vah  else 'rgba(54, 60, 78, 0.3)' for price in profile_prices]
            tpo_border_colors   = [ 'rgba(255, 255, 255, 0.5)' if price == poc else 'rgba(46, 139, 87, 0.5)' if val <= price <= vah  else 'rgba(54, 60, 78, 0.3)' for price in profile_prices]
             
            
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




def Footprint_Figure(target_fig: go.Figure, tpo_results: list, Hours_Segment: int = 24, col_index: int = 2) -> go.Figure:
    
    fig = target_fig
    
    # 💡 KUNCI ARSITEKTUR 1: Lebar Horizontal dibuat FIX (Konstan)
    # Anda bisa menyesuaikan angka 15/100 ini agar kotaknya lebih gemuk atau kurus
    
    # FIXED_BLOCK_WIDTH_MS = 1 if len(tpo_results) == 1 else Hours_Segment * (15/100) * 60 * 60000 
    FIXED_BLOCK_WIDTH_MS = Hours_Segment * 60 * 60000 
    
    # Fungsi bantuan untuk menyingkat angka (Contoh: 1450 -> 1.45 K)
    def format_vol(v):
        if v == 0: return "0"
        if v >= 1000: return f"{v/1000:.2f} K"
        return str(int(v))

    if tpo_results:
        for item in tpo_results:
            
            Anchor_Time = pd.to_datetime(item.get("Anchor_Time", item.get("anchor_time"))) 
            prices      = item.get("Price_Index", item.get("profile_index", []))
            
            if not prices:
                continue
                
            if len(prices) > 1:
                tick_size = abs(prices[1] - prices[0])
            else:
                tick_size = 10
                
            bull_vols = item.get("VP_Values_Bull", item.get("bullish_volume", []))
            bear_vols = item.get("VP_Values_Bear", item.get("bearish_volume", []))
            
            if not bull_vols: bull_vols = [0.0] * len(prices)
            if not bear_vols: bear_vols = [0.0] * len(prices)

            deltas = [b - s for b, s in zip(bull_vols, bear_vols)]
            vp_poc = item['VP_Poc']
            
            # 💡 KUNCI ARSITEKTUR 2: HEATMAP LOGIC
            # Cari volume tertinggi untuk menentukan 100% Solid Color
            max_vol = max(max(bull_vols) if bull_vols else 0, max(bear_vols) if bear_vols else 0)
            if max_vol == 0: max_vol = 1 # Hindari division by zero
            
            bear_colors = []
            bull_colors = []
            text_colors = []
            
            for p, b, s in zip(prices, bull_vols, bear_vols):
                if p == vp_poc:
                    # Baris POC dicat Abu-abu/Putih seperti referensi gambar Anda
                    bear_colors.append('rgba(242, 255, 56, 0.8)')
                    bull_colors.append('rgba(242, 255, 56, 0.8)')
                    text_colors.append('rgba(0, 0, 0, 1)')
                    
                else:
                    # Hitung Opacity (Semakin besar volume, Alpha semakin mendekati 1.0)
                    # Base alpha 0.15 agar kotak yang volumenya 0 tetap terlihat kotaknya
                    bear_alpha = 0.15 + (0.85 * (s / max_vol))
                    bull_alpha = 0.15 + (0.85 * (b / max_vol))
                    
                    bear_colors.append(f'rgba(229, 57, 53, {bear_alpha:.2f})')   # Merah (Bid)
                    bull_colors.append(f'rgba(38, 166, 154, {bull_alpha:.2f})')  # Hijau (Ask)
                    text_colors.append('rgba(255, 255, 255, 1)')
            
            # Array lebar fix untuk semua kotak
            # fixed_widths = [FIXED_BLOCK_WIDTH_MS] * len(prices)
            # fixed_widths = [FIXED_BLOCK_WIDTH_MS] * len(prices)
            
            # # Sayap Buy mulai dari tengah ke kanan, Sayap Sell ditarik mundur dari tengah ke kiri
            # buy_bases  = [Anchor_Time + pd.Timedelta(60000)] * len(prices) 
            # sell_bases = [Anchor_Time - pd.Timedelta(milliseconds=FIXED_BLOCK_WIDTH_MS - 60000) ] * len(prices)
            
            
            
            # =======================================================
            # 💡 KONTROL POSISI WAKTU (JAM 12:00 - 20:00)
            # =======================================================
            # 1. Pastikan Anchor ditarik ke jam 00:00 di hari tersebut
            Start_of_Day = Anchor_Time.normalize() 
            
            # 2. Tentukan titik kordinat waktu
            # Time_12 = Start_of_Day - pd.Timedelta(hours=4)
            # Time_16 = Start_of_Day + pd.Timedelta(hours=16) 
            
            Time_12 = Start_of_Day - pd.Timedelta(hours=2)
            Time_16 = Start_of_Day + pd.Timedelta(hours=14) 
            
            # 3. Lebar sayap = 4 Jam (dalam milidetik)
            WING_WIDTH_MS = 4 * 60 * 60000 
            
            fixed_widths = [WING_WIDTH_MS] * len(prices)
            
            # 4. Atur Base (Titik Mulai)
            # Sayap Sell (Merah): Mulai dari jam 12, maju ke kanan 4 jam (Mentok di jam 16)
            sell_bases = [Time_12] * len(prices)
            
            # Sayap Buy (Hijau): Mulai dari jam 16, maju ke kanan 4 jam (Mentok di jam 20)
            buy_bases  = [Time_16] * len(prices)
            # =======================================================
            
            
            
            y_shifted = [p - (tick_size/2) for p in prices]
            
            
            hover_texts = [
                f"Price: {p:,.1f}<br>Bull Vol: {b:,.2f}<br>Bear Vol: {s:,.2f}<br>Delta: {d:,.2f}" 
                for p, b, s, d in zip(prices, bull_vols, bear_vols, deltas)
            ]
            
            # =======================================================
            # TRACE 1: SAYAP BEAR (MERAH) - STATIS KIRI
            # =======================================================
            fig.add_trace(go.Bar(
                name='Bear Volume Block',
                y=y_shifted,
                x=fixed_widths,      
                base=sell_bases,    
                orientation='h',
                width=tick_size * 0.95, # 0.95 agar jarak vertikal antar kotak sangat tipis
                
                marker_color=bear_colors, # Menggunakan list warna Heatmap
                marker_line_width=1,
                marker_line_color='rgba(0, 0, 0, 0.5)', # Border hitam transparan khas Footprint
                
                text=[format_vol(s) for s in bear_vols], 
                textposition='inside',
                insidetextanchor='middle', # 💡 Posisikan teks persis di TENGAH kotak
                textfont=dict(color=text_colors, size=11),
                
                hovertext=hover_texts,
                hoverinfo="text",
                showlegend=False
            ),  row=1, col=col_index)

            # =======================================================
            # TRACE 2: SAYAP BULL (HIJAU) - STATIS KANAN
            # =======================================================
            fig.add_trace(go.Bar(
                name='Bull Volume Block',
                y=y_shifted,
                x=fixed_widths,       
                base=buy_bases,     
                orientation='h',
                width=tick_size * 0.95, 
                
                marker_color=bull_colors, # Menggunakan list warna Heatmap
                marker_line_width=1,
                marker_line_color='rgba(0, 0, 0, 0.5)', 
                
                text=[format_vol(b) for b in bull_vols], 
                textposition='inside',
                insidetextanchor='middle', # 💡 Posisikan teks persis di TENGAH kotak
                textfont=dict(color=text_colors, size=11),
                
                hovertext=hover_texts,
                hoverinfo="text",
                showlegend=False
            ), row=1, col=col_index)

            # # =======================================================
            # # TRACE 3: GARIS PEMBATAS TENGAH (ANCHOR)
            # # =======================================================
            # fig.add_shape(
            #     type="line", xref=f"x{col_index}", yref=f"y{col_index}",
            #     x0=Anchor_Time, x1=Anchor_Time, 
            #     y0=min(prices) - tick_size, y1=max(prices) + tick_size, 
            #     line=dict(color="rgba(255, 255, 255, 0.6)", width=1, dash="dot")
            # )

    fig.update_layout(barmode='overlay')
    return fig




def Footprint_Figure_Dynamic(target_fig: go.Figure, tpo_results: list, Hours_Segment: int = 24, col_index: int = 2) -> go.Figure:
    
    fig = target_fig
    loop_int = Hours_Segment
    
    # KUNCI ARSITEKTUR: Lebar sayap maksimal 30% dari total sesi agar tidak saling menabrak
    MAX_SIDE_WIDTH_MS = 1 if len(tpo_results) == 1 else loop_int * (30/100) * 60 * 60000 
    
    if tpo_results:
        for item in tpo_results:
            
            # Ambil data utama dengan fallback name
            Anchor_Time = pd.to_datetime(item.get("Anchor_Time", item.get("anchor_time"))) 
            prices      = item.get("Price_Index", item.get("profile_index", []))
            
            if not prices:
                continue
                
            if len(prices) > 1:
                tick_size = abs(prices[1] - prices[0])
            else:
                tick_size = 10
                
            # =========================================================
            # 💡 PERBAIKAN: Ambil langsung sebagai List!
            # Menggunakan .get() berantai untuk fleksibilitas nama Key di Segmented_TPO
            # =========================================================
            bull_vols = item.get("VP_Values_Bull", item.get("bullish_volume", []))
            bear_vols = item.get("VP_Values_Bear", item.get("bearish_volume", []))
            
            # Safety check jika data kosong
            if not bull_vols: bull_vols = [0.0] * len(prices)
            if not bear_vols: bear_vols = [0.0] * len(prices)

            # Hitung Delta secara dinamis
            deltas = [b - s for b, s in zip(bull_vols, bear_vols)]
            
            # Cari volume absolut terbesar sebagai patokan 100% lebar balok sayap
            max_vol = max(max(bull_vols) if bull_vols else 0, max(bear_vols) if bear_vols else 0)
            ms_per_unit = MAX_SIDE_WIDTH_MS / max_vol if max_vol > 0 else 60000
            
            # 1. Kalkulasi Sayap Kanan (BULL) -> Hijau
            buy_widths = [v * ms_per_unit for v in bull_vols]
            buy_bases  = [Anchor_Time] * len(prices) # Mulai dari tengah, tembak ke kanan
            
            # 2. Kalkulasi Sayap Kiri (BEAR) -> Merah
            sell_widths = [v * ms_per_unit for v in bear_vols]
            # Titik mulai ditarik mundur (dikurangi) sepanjang sell_widths, tembak ke tengah
            sell_bases  = [Anchor_Time - pd.Timedelta(milliseconds=w) for w in sell_widths] 
            
            # Atur posisi harga tepat di tengah tinggi balok
            y_shifted = [p - (tick_size/2) for p in prices]
            
            # Teks interaktif untuk Hover
            hover_texts = [
                f"Price: {p:,.1f}<br>Bull Vol: {b:,.2f}<br>Bear Vol: {s:,.2f}<br>Delta: {d:,.2f}" 
                for p, b, s, d in zip(prices, bull_vols, bear_vols, deltas)
            ]
            
            # =======================================================
            # TRACE 1: SAYAP BEAR (MERAH KE KIRI)
            # =======================================================
            fig.add_trace(go.Bar(
                name='Bear Volume',
                y=y_shifted,
                x=sell_widths,      
                base=sell_bases,    
                orientation='h',
                width=tick_size * 0.9, # Beri sedikit celah antar baris harga
                
                # 239, 83, 80
                marker_color='rgba(239, 83, 80, 0.4)', 
                marker_line_width=1,
                marker_line_color='rgba(239, 83, 80, 0.8)',
                
                text=[f"{s:,.0f} " if s > 0 else "" for s in bear_vols], 
                textposition='inside',
                insidetextanchor='end', # Teks merapat ke sisi Anchor Time
                textfont=dict(color="white", size=10),
                
                hovertext=hover_texts,
                hoverinfo="text",
                showlegend=False
            ), row=1, col=col_index)

            # =======================================================
            # TRACE 2: SAYAP BULL (HIJAU KE KANAN)
            # =======================================================
            fig.add_trace(go.Bar(
                name='Bull Volume',
                y=y_shifted,
                x=buy_widths,       
                base=buy_bases,     
                orientation='h',
                width=tick_size * 0.9, 
                
                marker_color='rgba(38, 166, 154, 0.4)', 
                marker_line_width=1,
                marker_line_color='rgba(38, 166, 154, 0.8)',
                
                text=[f" {b:,.0f}" if b > 0 else "" for b in bull_vols], 
                textposition='inside',
                insidetextanchor='start', # Teks merapat ke sisi Anchor Time
                textfont=dict(color="white", size=10),
                
                hovertext=hover_texts,
                hoverinfo="text",
                showlegend=False
            ), row=1, col=col_index)

            # =======================================================
            # TRACE 3: GARIS PEMBATAS TENGAH & POC VOLUME
            # =======================================================
            # Garis putus-putus pembatas Anchor
            # fig.add_shape(
            #     type="line", xref=f"x{col_index}", yref=f"y{col_index}",
            #     x0=Anchor_Time, x1=Anchor_Time, 
            #     y0=min(prices) - tick_size, y1=max(prices) + tick_size, 
            #     line=dict(color="rgba(255, 255, 255, 0.5)", width=1, dash="dot")
            # )
            
            # Tambahkan Garis POC Volume (Putih tebal) menembus sayap
            vp_poc = item.get("vp_poc", item.get("poc", 0.0))
            max_width_line_shape = Anchor_Time + pd.Timedelta(milliseconds=MAX_SIDE_WIDTH_MS)
            min_width_line_shape = Anchor_Time - pd.Timedelta(milliseconds=MAX_SIDE_WIDTH_MS)
            
            print("vp_poc", vp_poc)
            
            if vp_poc > 0:
                fig.add_shape(
                    type="line", xref=f"x{col_index}", yref=f"y{col_index}", 
                    x0=min_width_line_shape, x1=max_width_line_shape, 
                    y0=vp_poc - (tick_size/2), y1=vp_poc - (tick_size/2), 
                    line=dict(color="rgba(255, 255, 255, 0.8)", width=2)
                )

    fig.update_layout(barmode='overlay')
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
      



