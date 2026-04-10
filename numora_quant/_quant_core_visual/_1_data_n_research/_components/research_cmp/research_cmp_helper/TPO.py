# import numpy as np
import pandas as pd
import string
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.parquete_manager import resample_dataframe

from .PriceLevel import (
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
    
    row_size            = get_row_size(symbol, ticks_per_row)
    price_bins          = create_price_bins(df_1m, row_size)
    
    df_1m_idx           = df_1m.set_index("datetime")
    df_block            = df_1m_idx.resample(block_size).agg({"high": "max", "low": "min"}).dropna().reset_index()
    
    tpo_letters         = list(string.ascii_uppercase + string.ascii_lowercase)
    tpo_letters_dict    = {price: [] for price in price_bins}
    
    for i, (_, row) in enumerate(df_block.iterrows()):
        touched_bins    = price_bins[(price_bins >= row['low'] - 1e-9) & (price_bins <= row['high'] + 1e-9)]
        letter_to_use   = tpo_letters[i % len(tpo_letters)] 
        
        for price in touched_bins: 
            tpo_letters_dict[price].append(letter_to_use)
            
    tpo_series      = pd.Series({price: len(letters) for price, letters in tpo_letters_dict.items()})
    tpo_series      = tpo_series.reindex(price_bins[:-1], fill_value=0)
    poc, vah, val   = calculate_value_area(tpo_series, va_percent)
    
    return {"profile": tpo_series, "poc": poc, "vah": vah, "val": val, "row_size": row_size}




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