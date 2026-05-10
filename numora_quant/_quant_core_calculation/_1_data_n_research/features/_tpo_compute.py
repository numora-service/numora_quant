"""
TPO compute primitives — extracted dari tpo.py original tanpa mengubah logika.

Fungsi yang ada di sini:
    - Segmented_TPO   : memecah session 24h jadi block-block TPO
    - Ultra_TPO       : engine inti TPO + VP per-segment dengan developing values
    - Generate_Value_Area : POC → VAH/VAL expansion (Steidlmayer)

Catatan:
    Logic 100% identik dengan tpo.py asli (baris 1-305).
    File ini dipanggil oleh tpo.py (yang tetap exist sebagai shim re-export).
"""

# === Imports (compute-only, no Plotly) ===
import pandas as pd
import string  # noqa: F401  (dipertahankan untuk parity dengan original)
import numpy as np

# resample_dataframe masih dibutuhkan untuk parity dengan original tpo.py.
# Lokasi modul akan dipindah di Tahap 3 (parquet_store refactor).
try:
    from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.parquete_manager import (
        resample_dataframe,
    )
except ImportError:  # pragma: no cover
    resample_dataframe = None  # akan diisi saat io/parquet_store siap

# Helper price-level — pakai modul snake_case yang sudah di-copy ke folder ini.
from .price_level import (
    calculate_value_area,
    create_price_bins,
    get_row_size,
)



def Segmented_TPO(df_Session: pd.DataFrame, symbol: str, block_size: str, ticks_per_row: int, va_percent: int, hours:int=24, df_aggTrades:pd.DataFrame=None)->list[dict]:
    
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
            
            # ====================================================================
            # 💡 INJEKSI AGGTRADES (MENGIKUTI CETAKAN KEYS DARI ULTRA_TPO!)
            # ====================================================================
            
            if df_aggTrades is not None and not df_aggTrades.empty:
                mask_agg = (df_aggTrades['datetime'] >= current_tpo_start) & (df_aggTrades['datetime'] < current_tpo_end)
                chunk_agg = df_aggTrades.loc[mask_agg]
                
                # print("chunk_agg", chunk_agg)
                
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
            price_index          = sorted(list(tpo['tpo_profile'].keys()))
            # price_index_position = sorted(list(tpo['tpo_profile_position'].values()))
            
            tpo_values = [tpo['tpo_profile'].get(p, 0) for p in price_index]
            tpo_positions = [tpo['tpo_profile_position'].get(p, []) for p in price_index]
            
            vp_values  = [tpo['VP_Values'].get(p, 0.0) for p in price_index]
            vp_bull    = [tpo['VP_Values_Bull'].get(p, 0.0) for p in price_index]
            vp_bear    = [tpo['VP_Values_Bear'].get(p, 0.0) for p in price_index]

            tpo_results.append({
                "Anchor_Time"       : str(current_tpo_start), 
                "Price_Index"       : price_index,  
                "TPO_Values"        : tpo_values, 
                "TPO_Positions"     : tpo_positions,
                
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
        
    # print("tpo_results", tpo_results, tpo_results[0]['Anchor_Time'])
    
    return tpo_results
    


def Ultra_TPO(df_1m: pd.DataFrame, symbol: str, block_size: str, ticks_per_row: int, va_percent: int):
    
    from collections import defaultdict
    
    if df_1m.empty: return {
        "tpo_profile"           : dict(), 
        "tpo_profile_position"  : dict([]),
        "tpo_developing"        : pd.DataFrame(),
        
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
    global_profile_position = defaultdict(list)
    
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
                global_profile_position[x].append(current_bracket_time)
                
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
        "tpo_profile_position": dict(global_profile_position),
        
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

