import numpy as np
import pandas as pd

from numora_quant._quant_core_calculation._1_data_n_research.io.coin_store import base_tick as base_tick_of


def get_row_size(symbol: str, ticks_per_row: int) -> float:
    base_ticks = {
        "BTCUSDT": 0.1,    
        "ETHUSDT": 0.01,  
        "HYPEUSDT": 0.001, 
        "SOLUSDT": 0.01
    }
    
    # Coin di luar daftar: tick dari aturan bursa yang disimpan pemilih coin (`coin_store`)
    return (base_ticks.get(symbol.upper()) or base_tick_of(symbol, 0.1)) * ticks_per_row

def create_price_bins(df: pd.DataFrame, row_size: float) -> np.ndarray:
    if df.empty: return np.array([])
    
    high_price  = df['high'].max()
    low_price   = df['low'].min()
     # Disini masih bermasalah ya sur
    epsilon = 1e-9
    
    upper_bin = np.ceil( (high_price ) / row_size) * row_size
    lower_bin = np.ceil( (low_price ) / row_size) * row_size
    
    bins = np.around(
        np.arange(lower_bin , upper_bin , row_size), 
        decimals=8
    )
    
    return bins

 




def calculate_value_area(profile_series: pd.Series, value_area_percent: int = 70):
    """
    Algoritma klasik Market Profile untuk mencari POC dan mengekspansi area 
    hingga mencapai persentase tertentu (default 70%).
    Input: Series dengan Index = Price, Value = Total TPO / Total Volume
    """
    if profile_series.empty or profile_series.sum() == 0: 
        return 0.0, 0.0, 0.0
        
    total_value     = profile_series.sum()
    target_value    = total_value * (value_area_percent / 100.0)
    
    # 1. Cari POC (Harga dengan nilai terbanyak)
    poc_price       = profile_series.idxmax()
    
    # 2. Setup untuk ekspansi Value Area
    current_value   = profile_series.loc[poc_price]
    
    # Ambil daftar harga yang ada, urutkan dari bawah ke atas
    prices      = sorted(profile_series.index.tolist())
    poc_idx     = prices.index(poc_price)
    
    up_idx      = poc_idx + 1
    down_idx    = poc_idx - 1
    
    # 3. Looping Ekspansi (Mirip algoritma Steidlmayer asli)
    while current_value < target_value:
        up_val      = profile_series.loc[prices[up_idx]]    if up_idx   < len(prices) else -1
        down_val    = profile_series.loc[prices[down_idx]]  if down_idx >= 0 else -1
        
        # Jika sudah mentok atas bawah, hentikan
        if up_val == -1 and down_val == -1:
            break
            
        # Bandingkan nilai atas dan bawah, ambil yang lebih besar
        if up_val >= down_val:
            current_value += up_val
            up_idx += 1
        else:
            current_value += down_val
            down_idx -= 1
            
    # Kembalikan harga VAH, POC, VAL
    vah_price = prices[min(up_idx - 1, len(prices) - 1)]
    val_price = prices[max(down_idx + 1, 0)]
    
    return float(poc_price), float(vah_price), float(val_price)