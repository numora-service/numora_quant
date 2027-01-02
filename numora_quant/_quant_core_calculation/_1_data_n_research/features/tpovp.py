import pandas as pd
import numpy as np
import string
from numora_quant._quant_core_calculation._1_data_n_research.io.coin_store import base_tick as base_tick_of
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.parquete_manager import resample_dataframe

# ---------------------------------------------------------
# 1. TICK & ROW SIZE MANAGER
# ---------------------------------------------------------
def get_row_size(symbol: str, ticks_per_row: int = 100) -> float:
    """
    Menghitung ukuran sebenarnya dari satu baris (Row Size) berdasarkan Ticks Per Row.
    TradingView Default: 100 Ticks.
    """
    # Kamus Tick Size dasar (Pergerakan minimum di Binance)
    base_ticks = {
        "BTCUSDT": 0.1,    # $0.10
        "ETHUSDT": 0.01,   # $0.01
        "HYPEUSDT": 0.001, # Sesuaikan dengan tick HYPE
        "SOLUSDT": 0.01
    }
    
    # Ambil base_tick koin, default ke 0.1 jika tidak ada di daftar
    # Coin di luar daftar: tick dari aturan bursa yang disimpan pemilih coin (`coin_store`)
    base_tick = base_ticks.get(symbol.upper()) or base_tick_of(symbol, 0.1)
    
    # Row Size = Base Tick * Ticks Per Row (Contoh: 0.1 * 100 = 10.0)
    return base_tick * ticks_per_row

# ---------------------------------------------------------
# 2. PRICE BINS GENERATOR (REUSABLE)
# ---------------------------------------------------------
def create_price_bins(df: pd.DataFrame, row_size: float) -> np.ndarray:
    """
    Membuat array rentang harga dari Low terendah ke High tertinggi pada hari itu.
    """
    min_price = np.floor(df['low'].min() / row_size) * row_size
    max_price = np.ceil(df['high'].max() / row_size) * row_size
    
    # Tambahkan row_size di akhir agar max_price ikut masuk ke dalam bin
    return np.arange(min_price, max_price + row_size, row_size)


# ---------------------------------------------------------
# 3. VALUE AREA ENGINE (POC, VAH, VAL)
# ---------------------------------------------------------
def calculate_value_area(profile_series: pd.Series, value_area_percent: int = 70):
    """
    Algoritma klasik Market Profile untuk mencari POC dan mengekspansi area 
    hingga mencapai persentase tertentu (default 70%).
    Input: Series dengan Index = Price, Value = Total TPO / Total Volume
    """
    if profile_series.empty:
        return 0.0, 0.0, 0.0
        
    total_value = profile_series.sum()
    target_value = total_value * (value_area_percent / 100.0)
    
    # 1. Cari POC (Harga dengan nilai terbanyak)
    poc_price = profile_series.idxmax()
    
    # 2. Setup untuk ekspansi Value Area
    current_value = profile_series.loc[poc_price]
    
    # Ambil daftar harga yang ada, urutkan dari bawah ke atas
    prices = sorted(profile_series.index.tolist())
    poc_idx = prices.index(poc_price)
    
    up_idx = poc_idx + 1
    down_idx = poc_idx - 1
    
    # 3. Looping Ekspansi (Mirip algoritma Steidlmayer asli)
    while current_value < target_value:
        up_val = profile_series.loc[prices[up_idx]] if up_idx < len(prices) else -1
        down_val = profile_series.loc[prices[down_idx]] if down_idx >= 0 else -1
        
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


# ---------------------------------------------------------
# 4. TPO PROFILE GENERATOR
# ---------------------------------------------------------
def generate_tpo(df_1m: pd.DataFrame, symbol: str, block_size: str = "30m", ticks_per_row: int = 100, va_percent: int = 70):
    
    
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
# 5. VOLUME PROFILE GENERATOR
# ---------------------------------------------------------
def generate_volume_profile(df_1m: pd.DataFrame, symbol: str, ticks_per_row: int = 100, va_percent: int = 70):
    
    row_size = get_row_size(symbol, ticks_per_row)
    price_bins = create_price_bins(df_1m, row_size)
    
    # Potong data 1m langsung ke keranjang harga menggunakan pandas cut
    # Ini jauh lebih cepat daripada looping 1440 baris
    labels = price_bins[:-1]
    
    # Gunakan harga typical (H+L+C)/3 untuk menentukan di bin mana volume jatuh
    typical_price = (df_1m['high'] + df_1m['low'] + df_1m['close']) / 3
    df_1m['price_bin'] = pd.cut(typical_price, bins=price_bins, labels=labels, include_lowest=True)
    
    # Jumlahkan volume di masing-masing bin
    vol_series = df_1m.groupby('price_bin')['volume'].sum()
    
    # Pastikan semua price_bins ada (meskipun volumenya 0)
    vol_series = vol_series.reindex(labels, fill_value=0.0)
    
    poc, vah, val = calculate_value_area(vol_series, va_percent)
    
    return {
        "profile": vol_series,
        "poc": poc,
        "vah": vah,
        "val": val,
        "row_size": row_size
    }
    
    
# ---------------------------------------------------------
# 6. DEVELOPING TPO (dTPO) GENERATOR
# ---------------------------------------------------------
def generate_developing_tpo(df_1m: pd.DataFrame, symbol: str, block_size: str = "30m", ticks_per_row: int = 100, va_percent: int = 70) -> pd.DataFrame:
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


# ---------------------------------------------------------
# 7. DEVELOPING VOLUME PROFILE (dVP) GENERATOR
# ---------------------------------------------------------
def generate_developing_vp(df_1m: pd.DataFrame, symbol: str, update_interval: str = "30m", ticks_per_row: int = 100, va_percent: int = 70) -> pd.DataFrame:
    """
    Menghasilkan sejarah pergerakan POC, VAH, dan VAL dari Volume.
    Menggunakan update_interval agar chart tidak terlalu berat (default ditarik tiap 30m).
    """
    row_size = get_row_size(symbol, ticks_per_row)
    price_bins = create_price_bins(df_1m, row_size)
    labels = price_bins[:-1]
    
    # Labeli data 1m jatuh ke keranjang harga mana
    typical_price = (df_1m['high'] + df_1m['low'] + df_1m['close']) / 3
    df_1m_copy = df_1m.copy()
    df_1m_copy['price_bin'] = pd.cut(typical_price, bins=price_bins, labels=labels, include_lowest=True)
    
    # Kelompokkan data 1m berdasarkan interval update waktu (misal: potong per 30 menit)
    df_1m_copy = df_1m_copy.set_index('datetime')
    
    # Perbaikan: Menggunakan parameter 'freq' jika datetime adalah index
    grouped = df_1m_copy.groupby(pd.Grouper(freq=update_interval))
    
    # Penampung "Running State" Volume
    running_series = pd.Series(0.0, index=labels)
    developing_history = []
    
    for timestamp, group in grouped:
        if group.empty:
            continue
            
        # Hitung akumulasi volume BARU pada interval 30 menit ini
        # observed=False diperlukan oleh Pandas versi baru untuk tipe data kategori (pd.cut)
        vol_in_interval = group.groupby('price_bin', observed=False)['volume'].sum()
        
        # Tambahkan volume baru ke keranjang total
        running_series = running_series.add(vol_in_interval, fill_value=0)
        
        # Eksekusi mesin Value Area pada total volume saat ini
        if running_series.sum() > 0:
            poc, vah, val = calculate_value_area(running_series, va_percent)
            developing_history.append({
                "datetime": timestamp, # Timestamp penutupan interval tersebut
                "poc": poc,
                "vah": vah,
                "val": val
            })
            
    return pd.DataFrame(developing_history)