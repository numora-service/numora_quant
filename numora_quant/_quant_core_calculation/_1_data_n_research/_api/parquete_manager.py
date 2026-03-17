import os
import pandas as pd
from pathlib import Path
import requests
import zipfile
from io import BytesIO


# ==========================================
# 1. FUNGSI PREVIEW SAMPLE JSON
# ==========================================
def preview_json_sample(json_data: list[dict], nrows: int = 5) -> list[dict]:
    if not json_data:
        return []
    df = pd.DataFrame(json_data)
    preview_df = df.head(nrows)
    return preview_df.to_dict(orient="records")


# ==========================================
# 2. FUNGSI STANDARISASI KOLOM EXCHANGE
# ==========================================
def normalize_exchange_columns(df: pd.DataFrame, exchange: str) -> pd.DataFrame:
    mapping = {
        "open_time": "timestamp",
        "Time": "timestamp", "o": "open", "h": "high", "l": "low", "c": "close", "Vol": "volume", "v": "volume"
    }
    
    df = df.rename(columns=mapping)

    if "timestamp" in df.columns:
        df["datetime"] = pd.to_datetime(df["timestamp"], unit="ms")
        if exchange.lower() == "hyperliquid":
            df["datetime"] = df["datetime"].dt.floor("min")
        df = df.drop(columns=["timestamp"])

    return df


# ==========================================
# 3. FUNGSI MANAJEMEN FOLDER OTOMATIS
# ==========================================
# Tambahkan parameter data_dir
def ensure_directory(data_dir: Path, symbol: str) -> Path:
    folder_path = data_dir / symbol.upper()
    folder_path.mkdir(parents=True, exist_ok=True)
    return folder_path


# ==========================================
# 4. FUNGSI SIMPAN & PECAH DATA (FLEXIBLE)
# ==========================================
# Tambahkan parameter data_dir
def save_split_daily_parquet(df: pd.DataFrame, symbol: str, data_dir: Path):
    folder_path = ensure_directory(data_dir, symbol)

    # 1. Pastikan data berada di zona waktu UTC terlebih dahulu
    if df["datetime"].dt.tz is None:
        df["datetime"] = df["datetime"].dt.tz_localize("UTC")
    else:
        df["datetime"] = df["datetime"].dt.tz_convert("UTC")

    # 2. AMBIL TANGGAL BERDASARKAN UTC (Ini kunci agar sesi terbagi 08:00 - 08:00)
    # Jika candle terjadi jam 23:00 UTC (07:00 Pagi WITA esoknya), dia tetap masuk ke file hari ini!
    df["file_date"] = df["datetime"].dt.strftime("%Y-%m-%d")

    # 3. SETELAH identitas file-nya didapat, BARU konversi waktunya ke WITA
    # Agar saat ditampilkan di Chart Reflex, waktunya sesuai dengan zona lokasimu (Bali)
    df["datetime"] = df["datetime"].dt.tz_convert("Asia/Makassar")

    # 4. Pecah dan Simpan
    for date_str, group_df in df.groupby("file_date"):
        save_path = folder_path / f"{date_str}.parquet"
        
        # Buang kolom file_date agar bersih
        group_clean = group_df.drop(columns=["file_date"])

        if save_path.exists():
            existing_df = pd.read_parquet(save_path)
            combined_df = pd.concat([existing_df, group_clean])
            combined_df = combined_df.drop_duplicates(subset=["datetime"]).sort_values("datetime")
            combined_df.to_parquet(save_path, index=False)
        else:
            group_clean.to_parquet(save_path, index=False)

# ==========================================
# 5. FUNGSI BACA DATA HARIAN
# ==========================================
# Tambahkan parameter data_dir
def read_daily_parquet(data_dir: Path, symbol: str, date_str: str) -> pd.DataFrame:
    file_path = data_dir / symbol.upper() / f"{date_str}.parquet"
    if not file_path.exists():
        raise FileNotFoundError(f"Data offline untuk {symbol} pada {date_str} tidak ditemukan di {file_path}")
    return pd.read_parquet(file_path)


# ==========================================
# 6. FUNGSI JEMBATAN UNTUK FASTAPI (WORKER)
# ==========================================
# Tambahkan parameter base_data_dir (menerima string dari API lalu diubah ke Path)

def process_from_api_path(file_path: str, symbol: str, exchange: str, base_data_dir: str):
    path_obj = Path(file_path)
    data_dir_obj = Path(base_data_dir) # Ubah string dari root menjadi object Path
    
    if not path_obj.exists():
        print(f"❌ Error: File temporary '{file_path}' tidak ditemukan.")
        return

    try:
        print(f"🔄 Memulai pemrosesan untuk file: {file_path}")
        
        df = pd.read_parquet(path_obj)
        df = normalize_exchange_columns(df, exchange=exchange)
        
        # Lempar data_dir_obj ke fungsi penyimpan
        save_split_daily_parquet(df, symbol=symbol, data_dir=data_dir_obj)
        
        print(f"✅ Selesai memecah dan mengelola data harian untuk {symbol}.")

    except Exception as e:
        print(f"❌ Error saat memproses file {file_path}: {e}")
        
    finally:
        if path_obj.exists():
            path_obj.unlink()
            print(f"🧹 File temporary {path_obj.name} telah dihapus dari server.")
            
            

# ==========================================
# 7. FUNGSI DOWNLOADER & BATCH PROCESS BINANCE VISION
# ==========================================
def download_and_process_binance_vision(symbol: str, interval: str, start_date: str, end_date: str, base_data_dir: str):
    """
    Mengunduh file ZIP dari Binance Vision, membaca CSV langsung di RAM,
    dan memecahnya menjadi Parquet harian tanpa membuat file sampah.
    """
    data_dir_obj = Path(base_data_dir)
    symbol = symbol.upper()
    months_to_download = pd.date_range(start=start_date, end=end_date, freq='MS')

    # Data CSV Binance Vision TIDAK memiliki nama kolom (header), jadi kita harus tentukan manual
    binance_columns = [
        "open_time", "open", "high", "low", "close", "volume", 
        "close_time", "quote_asset_volume", "number_of_trades", 
        "taker_buy_base_asset_volume", "taker_buy_quote_asset_volume", "ignore"
    ]

    print(f"\n🚀 Memulai Pipeline Download & Processing: {symbol} ({interval})")

    for dt in months_to_download:
        year_str = dt.strftime('%Y')
        month_str = dt.strftime('%m')

        file_name = f"{symbol}-{interval}-{year_str}-{month_str}.zip"
        url = f"https://data.binance.vision/data/futures/um/monthly/klines/{symbol}/{interval}/{file_name}"
        
        print(f"[{year_str}-{month_str}] Mengunduh dan mengolah data...", end=" ")

        try:
            # 1. Unduh ZIP ke memori (RAM)
            response = requests.get(url, stream=True, timeout=20)
            
            if response.status_code == 200:
                with zipfile.ZipFile(BytesIO(response.content)) as z:
                    csv_filename = z.namelist()[0]
                    
                    with z.open(csv_filename) as f:
                        df = pd.read_csv(f, names=binance_columns, low_memory=False)
                        
                    # --- FIX HEADER BINANCE ---
                    if str(df['open_time'].iloc[0]) == 'open_time':
                        df = df.iloc[1:].reset_index(drop=True)

                    # 👈 PERUBAHAN DI SINI: Kita tidak lagi memfilter kolom
                    # Langsung paksa konversi SEMUA kolom menjadi angka (Float/Int)
                    for col in binance_columns:
                        df[col] = pd.to_numeric(df[col], errors='coerce')
                    
                    df = df.dropna(subset=['open_time'])

                    # --- STANDARISASI & SIMPAN ---
                    # Kolom open_time akan diubah jadi datetime WITA, sisanya akan dibiarkan utuh
                    df = normalize_exchange_columns(df, exchange="binance")
                    
                    save_split_daily_parquet(df, symbol=symbol, data_dir=data_dir_obj)
                    
                print("✅ Selesai jadi Parquet! (Full Data)")
                
            elif response.status_code == 404:
                print("⚠️ Lewati (Data belum listing di Binance).")
            else:
                print(f"❌ Gagal (HTTP: {response.status_code})")
                
        except Exception as e:
            print(f"❌ Error sistem: {e}")
            
            
            
# ==========================================
# 8. FUNGSI DOWNLOADER DAILY BINANCE VISION (UNTUK DATA TERBARU)
# ==========================================
def download_and_process_binance_vision_daily(symbol: str, interval: str, start_date: str, end_date: str, base_data_dir: str):
    """
    Mengunduh file ZIP HARIAN dari Binance Vision.
    Sangat cocok untuk mengambil data bulan berjalan yang belum di-compile menjadi bulanan.
    """
    data_dir_obj = Path(base_data_dir)
    symbol = symbol.upper()
    
    # Menggunakan freq='D' (Daily) untuk iterasi per hari
    days_to_download = pd.date_range(start=start_date, end=end_date, freq='D')

    binance_columns = [
        "open_time", "open", "high", "low", "close", "volume", 
        "close_time", "quote_asset_volume", "number_of_trades", 
        "taker_buy_base_asset_volume", "taker_buy_quote_asset_volume", "ignore"
    ]

    print(f"\n🚀 Memulai Download Harian: {symbol} ({interval}) dari {start_date} s/d {end_date}")

    for dt in days_to_download:
        year_str = dt.strftime('%Y')
        month_str = dt.strftime('%m')
        day_str = dt.strftime('%d') # Tambahan Hari

        # Format URL khusus untuk Daily
        file_name = f"{symbol}-{interval}-{year_str}-{month_str}-{day_str}.zip"
        url = f"https://data.binance.vision/data/futures/um/daily/klines/{symbol}/{interval}/{file_name}"
        
        print(f"[{year_str}-{month_str}-{day_str}] Mengunduh...", end=" ")

        try:
            response = requests.get(url, stream=True, timeout=15)
            
            if response.status_code == 200:
                with zipfile.ZipFile(BytesIO(response.content)) as z:
                    csv_filename = z.namelist()[0]
                    
                    with z.open(csv_filename) as f:
                        df = pd.read_csv(f, names=binance_columns, low_memory=False)
                        
                    # --- FIX HEADER BINANCE ---
                    if str(df['open_time'].iloc[0]) == 'open_time':
                        df = df.iloc[1:].reset_index(drop=True)
                        
                    # 👈 PERUBAHAN DI SINI: Konversi semua kolom ke numerik
                    for col in binance_columns:
                        df[col] = pd.to_numeric(df[col], errors='coerce')
                        
                    df = df.dropna(subset=['open_time'])

                    # --- STANDARISASI & SIMPAN ---
                    df = normalize_exchange_columns(df, exchange="binance")
                    
                    save_split_daily_parquet(df, symbol=symbol, data_dir=data_dir_obj)
                    
                print("✅ Parquet tersimpan! (Full Data)")
                
                
            elif response.status_code == 404:
                print("⚠️ Belum tersedia (Biasanya data hari ini baru rilis besok pagi).")
            else:
                print(f"❌ Gagal (HTTP: {response.status_code})")
                
        except Exception as e:
            print(f"❌ Error sistem: {e}")
            