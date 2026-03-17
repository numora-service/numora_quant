from hyperliquid.utils import constants
from ._hype_utils import setup
import os
import pandas as pd

# Setup API Hyperliquid
address, info, exchange = setup(base_url=constants.MAINNET_API_URL, skip_ws=True)

# Direktori Utama Offline Data
DATA_DIR = "numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data"

def all_mids():
    data = info.all_mids("")
    return data 

def Create_Parquete_Data(coin: str, date: str, data: list[dict]):
    """
    Menyimpan data list[dict] ke format Parquet.
    Struktur Folder Simpel: DATA_DIR/COIN/tanggal.parquet (Contoh: HYPE/2026-03-08.parquet)
    """
    target_folder = os.path.join(DATA_DIR, coin.upper())
    file_path     = os.path.join(target_folder, f"{date}.parquet")
    
    try:
        if not os.path.exists(target_folder):
            os.makedirs(target_folder, exist_ok=True)
            print(f"📁 Folder baru dibuat: {target_folder}")

        df = pd.DataFrame(data)

        df.to_parquet(file_path, compression='snappy', index=False)
        print(f"✅ Data {coin} tanggal {date} berhasil disimpan ke: {file_path}")
        
        return True
    except Exception as e:
        print(f"❌ Gagal menyimpan Parquet: {e}")
        return False
    

def Check_Parquet_Existence(symbol: str, date_str: str) -> list[dict]:
    df_cached:list[dict] = []
    
    target_folder = os.path.join(DATA_DIR, symbol.upper())
    file_path     = os.path.join(target_folder, f"{date_str}.parquet")
    
    if os.path.exists(file_path):
        df_cached = pd.read_parquet(file_path)  
        
    return df_cached

def Candle_Snapshot_Hyperliquid(symbol: str, timeframe: str, date_str: str, tz="Asia/Singapore") -> list[dict]:
    
    base_date   = pd.Timestamp(date_str, tz=tz)
    start_ts    = base_date + pd.Timedelta(hours=8)
    end_ts      = start_ts  + pd.Timedelta(days=1) - pd.Timedelta(milliseconds=1)
    
    start       = start_ts.value // 10**6
    end         = end_ts.value // 10**6

    try:
        sn = info.candles_snapshot(symbol, timeframe, start, end)
        
        if not sn:
            print(f"⚠️ Tidak ada data dari Hyperliquid untuk {symbol} pada tanggal tersebut.")
            return []

        sn = pd.DataFrame(sn)
     
        sn = sn.drop(labels=['t', 's', 'i'], axis=1)
        sn.columns = ['Time', "o", "c", "h", "l", "Vol", "N"] 
        
        cols_to_convert = ["o", "c", "h", "l", "Vol"]
        sn[cols_to_convert] = sn[cols_to_convert].apply(pd.to_numeric, errors='coerce')
        
        final_data_dict = { "isParquet": False, "data": sn.to_dict(orient="records")}
        
        # ==========================================
        # 3. SIMPAN KE PARQUET (AUTO-CACHE)
        # ==========================================
        Create_Parquete_Data(
            coin=symbol.upper(), 
            date=date_str, 
            data=final_data_dict
        )
        
        return final_data_dict
        
    except Exception as e:
        print(f"❌ Error fetching candle data: {e}") 
        return []

def historical_candles_snapshot_1D(symbol, timeframe="12h", date_str=None, tz="Asia/Singapore"):

    isParquet:bool = False
    
    if date_str is None:
        date_str = pd.Timestamp.now(tz=tz).strftime("%Y-%m-%d")
        
    
    data_parquet = Check_Parquet_Existence(symbol, date_str)
    
    if(len(data_parquet) > 0):
        return {"isParquet": True, "data_count": len(data_parquet), "data": data_parquet.to_dict(orient="records") }

    print(f"🚀 [CACHE MISS] Menarik data {symbol} dari Hyperliquid untuk tanggal {date_str}...")

    # ==========================================
    # 2. AMBIL DATA DARI HYPERLIQUID
    # ==========================================
    return Candle_Snapshot_Hyperliquid(symbol, timeframe, date_str, tz)
    