# import numpy as np
import pandas as pd
import string
import numpy as np
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.parquete_manager import resample_dataframe

from .price_level import (
    calculate_value_area,
    create_price_bins,
    get_row_size,
    )



def generate_tpo(df_1m: pd.DataFrame, symbol: str, block_size: str, ticks_per_row: int, va_percent: int):
    if df_1m.empty: return {
        "profile"   : pd.Series(), 
        "poc"       : 0.0, 
        "vah"       : 0.0, 
        "val"       : 0.0, 
        "row_size"  : 1.0
        } 
    
    row_size = get_row_size(symbol, ticks_per_row)
    price_bins = create_price_bins(df_1m, row_size) 

    df_1m_idx = df_1m.set_index("datetime")
    df_block = df_1m_idx.resample(block_size).agg({"high": "max", "low": "min"}).dropna().reset_index()
    
    tpo_letters = list(string.ascii_uppercase + string.ascii_lowercase)
    tpo_letters_dict = {price: [] for price in price_bins}
    
    # Hitung batas atas dari masing-masing keranjang
    bin_upper_bounds = price_bins + row_size
    
    for i, (_, row) in enumerate(df_block.iterrows()):
        
        # 💡 LOGIKA TABRAKAN MUTLAK (1D Intersection)
        # Lilin dianggap menyentuh keranjang jika terjadi tumpang tindih area.
        # Toleransi 1e-8 ditambahkan agar harga yang numpang tepat di garis tidak diabaikan Numpy.
        touched_mask = (price_bins <= row['high'] + 1e-8) & (bin_upper_bounds >= row['low'] - 1e-8)
        
        # Ambil keranjang yang nilainya True
        touched_bins = price_bins[touched_mask]
        
        letter_to_use = tpo_letters[i % len(tpo_letters)] 
        
        for price in touched_bins: 
            tpo_letters_dict[price].append(letter_to_use) 
            
    tpo_series = pd.Series({price: len(letters) for price, letters in tpo_letters_dict.items()})
    tpo_series = tpo_series.reindex(price_bins, fill_value=0)
    
    # Kalkulasi VAH VAL
    _, vah, val = calculate_value_area(tpo_series, va_percent)
    
    # Tie-Breaker POC
    max_count = tpo_series.max()
    poc_candidates = tpo_series[tpo_series == max_count].index.tolist()
    
    if len(poc_candidates) == 1:
        poc = poc_candidates[0]
    else:
        if len(price_bins) > 0:
            center_price = (price_bins[-1] + price_bins[0]) / 2
            poc = min(poc_candidates, key=lambda x: abs(x - center_price))
        else:
            poc = 0.0
    
    return {"profile": tpo_series, "poc": float(poc), "vah": float(vah), "val": float(val), "row_size": row_size}


def Ultra_TPO(df_1m: pd.DataFrame, symbol: str, block_size: str, ticks_per_row: int, va_percent: int):
    
    from collections import defaultdict
    
    if df_1m.empty: return {
        "profile"           : dict(), 
        "developing_data"   : pd.DataFrame(),
        
        "poc"               : 0.0, 
        "vah"               : 0.0, 
        "val"               : 0.0,
        "row_size"          : 1.0
    } 
    
    row_size = int(get_row_size(symbol, ticks_per_row))
    global_profile = defaultdict(int)
    
    dev_times   = []
    dev_poc     = []
    dev_vah     = []
    dev_val     = []
    dev_mid     = []
    
    # Memori untuk melacak status sesi 30-menit saat ini
    current_bracket_time = None
    current_bracket_visited = set()
    current_max_tpo = 0
    current_poc_array = []
    current_poc_price = 0
    
    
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
                
        current_keys = global_profile.keys()
        current_mid = (max(current_keys) + min(current_keys)) / 2
        
        if(len(current_poc_array) == 1):
            current_poc_price = current_poc_array[0]
        elif(len(current_poc_array) > 1):
            current_poc_price = min(current_poc_array, key=lambda x: (abs(x - current_mid), x))


        current_vah, current_val = Generate_Value_Area(dict(global_profile), row_size, va_percent, current_poc_price)
        
        
        
        
        # Simpan jejak historis
        dev_times.append(current_time)
        dev_poc.append(float(current_poc_price))
        dev_vah.append(float(current_vah))
        dev_val.append(float(current_val))
        dev_mid.append(float(current_mid))
        
        
    df_developing = pd.DataFrame({
        "datetime": dev_times,
        "poc": dev_poc,
        "vah": dev_vah,
        "val": dev_val,
        "mid": dev_mid
    })
    
    
    return {
        "profile"           : dict(global_profile), 
        "developing_data"   : df_developing, 
        
        "poc"               : float(dev_poc[-1]) if dev_poc else 0.0,
        "vah"               : float(dev_vah[-1]) if dev_vah else 0.0,
        "val"               : float(dev_val[-1]) if dev_val else 0.0,
        "row_size"          : row_size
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









# OLD FUNCTION


# 💡 FUNGSI BARU: DEVELOPING TPO (Dikembalikan!)
def generate_developing_tpo(df_1m: pd.DataFrame, symbol: str, block_size: str, ticks_per_row: int, va_percent: int):
    if df_1m.empty: return pd.DataFrame()
    row_size = get_row_size(symbol, ticks_per_row)
    price_bins = create_price_bins(df_1m, row_size)
    
    df_1m_idx = df_1m.set_index("datetime")
    df_block = df_1m_idx.resample(block_size).agg({"high": "max", "low": "min"}).dropna().reset_index()
    
    developing_history = []
    running_tpo_counts = {price: 0 for price in price_bins}
    
    for _, row in df_block.iterrows():
        touched_bins = price_bins[(price_bins >= row['low'] - 1e-9) & (price_bins <= row['high'] + 1e-9)]
        for price in touched_bins:
            running_tpo_counts[price] += 1
            
        current_series = pd.Series(running_tpo_counts).reindex(price_bins[:-1], fill_value=0)
        if current_series.sum() > 0:
            poc, vah, val = calculate_value_area(current_series, va_percent)
            developing_history.append({
                "datetime_str": str(row['datetime']),
                "poc": poc, "vah": vah, "val": val
            })
            
    return pd.DataFrame(developing_history)



def generate_tpo2(df_1m: pd.DataFrame, symbol: str, block_size: str = "30m", ticks_per_row: int = 100, va_percent: int = 70):
    
    
    row_size    = get_row_size(symbol, ticks_per_row)
    price_bins  = create_price_bins(df_1m, row_size)
    
    # try: from numora_quant._quant_core_calculation._1_data_n_research._components.data_cmp.data_cmp_helper.parquete_manager import resample_dataframe
    # except: pass 

    df_block = resample_dataframe(df_1m, block_size)
    
    # List alfabet (52 Karakter)
    tpo_letters = list(string.ascii_uppercase + string.ascii_lowercase)
    
    tpo_letters_dict = {price: [] for price in price_bins}
    
    for i, (_, row) in enumerate(df_block.iterrows()):
        touched_bins = price_bins[(price_bins >= row['low'] - 1e-9) & (price_bins <= row['high'] + 1e-9)]
        
        # 💡 PERBAIKAN UTAMA: Gunakan Modulo (%)
        # Jika i = 52, 52 % 52 = 0 (Kembali ke indeks 0 / huruf 'A')
        # Walaupun datanya 1 tahun (17.520 baris), tidak akan pernah error!
        letter_to_use = tpo_letters[i % len(tpo_letters)]
        
        for price in touched_bins: 
            tpo_letters_dict[price].append(letter_to_use)
            
    tpo_series = pd.Series({price: len(letters) for price, letters in tpo_letters_dict.items()})
    tpo_series = tpo_series.reindex(price_bins[:-1], fill_value=0)
    poc, vah, val = calculate_value_area(tpo_series, va_percent)
    
    return {"profile": tpo_series, "strings": tpo_letters_dict, "poc": poc, "vah": vah, "val": val, "row_size": row_size}


# ---------------------------------------------------------
# 6. DEVELOPING TPO (dTPO) GENERATOR
# ---------------------------------------------------------
def generate_developing_tpo2(df_1m: pd.DataFrame, symbol: str, block_size: str = "30m", ticks_per_row: int = 100, va_percent: int = 70) -> pd.DataFrame:
    """
    Menghasilkan DataFrame sejarah pergerakan POC, VAH, dan VAL dari TPO
    block demi block (contoh: setiap 30 menit).
    """
    
   
    
    row_size = get_row_size(symbol, ticks_per_row)
    price_bins = create_price_bins(df_1m, row_size)
    
    # Resample menjadi block waktu (misal: 30 menit)
    df_block = resample_dataframe(df_1m, block_size)
    
    # Penampung "Running State" (Keranjang yang terus diisi)
    running_dict = {price: 0 for price in price_bins}
    developing_history = []
    
    for _, row in df_block.iterrows():
        # Tambahkan nilai TPO baru pada block waktu ini ke keranjang
        touched_bins = price_bins[(price_bins >= row['low'] - 1e-9) & (price_bins <= row['high'] + 1e-9)]
        for price in touched_bins:
            running_dict[price] += 1
            
        current_series = pd.Series(running_dict)
        
        # Eksekusi mesin Value Area pada keranjang saat ini
        if current_series.sum() > 0:
            poc, vah, val = calculate_value_area(current_series, va_percent)
            developing_history.append({
                "datetime": row['datetime'],
                "poc": poc,
                "vah": vah,
                "val": val
            })
            
    # Kembalikan sebagai DataFrame agar mudah di-plot sebagai garis (Line Chart)
    return pd.DataFrame(developing_history)