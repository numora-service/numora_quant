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
        # Konversi aman ke numerik
        df["timestamp"] = pd.to_numeric(df["timestamp"], errors="coerce")
        df = df.dropna(subset=["timestamp"])

        # FIX MICROSECOND SPOT BINANCE: Jika lebih dari 13 digit, bagi 1000
        mask_micro = df["timestamp"] > 1e13
        df.loc[mask_micro, "timestamp"] = df.loc[mask_micro, "timestamp"] / 1000

        # Konversi ke Datetime
        df["datetime"] = pd.to_datetime(df["timestamp"], unit="ms")
        if exchange.lower() == "hyperliquid":
            df["datetime"] = df["datetime"].dt.floor("min")
        df = df.drop(columns=["timestamp"])

    return df


# ==========================================
# 3. FUNGSI MANAJEMEN FOLDER OTOMATIS
# ==========================================
def ensure_directory(data_dir: Path, symbol: str, derivative: str, timeframe: str) -> Path:
    # Struktur Folder: Base_Dir / BTCUSDT / futures / 1m
    folder_path = data_dir / symbol.upper() / derivative.lower() / timeframe.lower()
    folder_path.mkdir(parents=True, exist_ok=True)
    return folder_path


# ==========================================
# 4A. FUNGSI SIMPAN & PECAH DATA (DAILY - Untuk 1m)
# ==========================================
def save_split_daily_parquet(df: pd.DataFrame, symbol: str, derivative: str, timeframe: str, data_dir: Path):
    folder_path = ensure_directory(data_dir, symbol, derivative, timeframe)

    if df["datetime"].dt.tz is None:
        df["datetime"] = df["datetime"].dt.tz_localize("UTC")
    else:
        df["datetime"] = df["datetime"].dt.tz_convert("UTC")

    # Format HARIAN: YYYY-MM-DD
    df["file_date"] = df["datetime"].dt.strftime("%Y-%m-%d")
    df["datetime"] = df["datetime"].dt.tz_convert("Asia/Makassar")

    for date_str, group_df in df.groupby("file_date"):
        save_path = folder_path / f"{date_str}.parquet"
        group_clean = group_df.drop(columns=["file_date"])

        if save_path.exists():
            existing_df = pd.read_parquet(save_path)
            combined_df = pd.concat([existing_df, group_clean])
            combined_df = combined_df.drop_duplicates(subset=["datetime"]).sort_values("datetime")
            combined_df.to_parquet(save_path, index=False)
        else:
            group_clean.to_parquet(save_path, index=False)


# ==========================================
# 4B. FUNGSI SIMPAN & PECAH DATA (MONTHLY - Untuk 1d)
# ==========================================
def save_split_monthly_parquet(df: pd.DataFrame, symbol: str, derivative: str, timeframe: str, data_dir: Path):
    folder_path = ensure_directory(data_dir, symbol, derivative, timeframe)

    # 1. Pastikan data berada di zona waktu UTC
    if df["datetime"].dt.tz is None:
        df["datetime"] = df["datetime"].dt.tz_localize("UTC")
    else:
        df["datetime"] = df["datetime"].dt.tz_convert("UTC")

    # 2. Ambil identitas bulan dari baris PERTAMA dataframe
    # Format langsung dikunci ke tanggal 01 (Contoh: "2026-01-01")
    month_str = df["datetime"].iloc[0].strftime("%Y-%m-01")
    save_path = folder_path / f"{month_str}.parquet"

    # 3. Konversi waktunya ke WITA (Bali) untuk chart
    df["datetime"] = df["datetime"].dt.tz_convert("Asia/Makassar")

    # 4. Langsung Gabungkan & Simpan (Tanpa Loop)
    if save_path.exists():
        existing_df = pd.read_parquet(save_path)
        
        # Gabungkan data lama dengan data baru yang utuh
        combined_df = pd.concat([existing_df, df])
        
        # Hapus duplikat dan urutkan
        combined_df = combined_df.drop_duplicates(subset=["datetime"]).sort_values("datetime")
        combined_df.to_parquet(save_path, index=False)
    else:
        # Jika file belum ada, langsung simpan utuh
        df.to_parquet(save_path, index=False)

# ==========================================
# 5. FUNGSI BACA DATA
# ==========================================
def read_daily_parquet(data_dir: Path, symbol: str, derivative: str, timeframe: str, date_str: str) -> pd.DataFrame:
    file_path = data_dir / symbol.upper() / derivative.lower() / timeframe.lower() / f"{date_str}.parquet"
    if not file_path.exists():
        raise FileNotFoundError(f"Data offline {symbol} ({derivative} - {timeframe}) pada {date_str} tidak ditemukan di {file_path}")
    return pd.read_parquet(file_path)

def read_monthly_parquet(data_dir: Path, symbol: str, derivative: str, timeframe: str, month_str: str) -> pd.DataFrame:
    file_path = data_dir / symbol.upper() / derivative.lower() / timeframe.lower() / f"{month_str}.parquet"
    if not file_path.exists():
        raise FileNotFoundError(f"Data offline {symbol} ({derivative} - {timeframe}) pada {month_str} tidak ditemukan di {file_path}")
    return pd.read_parquet(file_path)


# ==========================================
# 6. FUNGSI JEMBATAN UNTUK FASTAPI
# ==========================================
def process_from_api_path(file_path: str, symbol: str, exchange: str, derivative: str, timeframe: str, base_data_dir: str):
    path_obj = Path(file_path)
    data_dir_obj = Path(base_data_dir) 
    
    if not path_obj.exists():
        print(f"❌ Error: File temporary '{file_path}' tidak ditemukan.")
        return

    try:
        print(f"🔄 Memulai pemrosesan file: {file_path}")
        df = pd.read_parquet(path_obj)
        df = normalize_exchange_columns(df, exchange=exchange)
        
        # Router Otomatis berdasarkan Timeframe
        if timeframe.lower() == "1d":
            save_split_monthly_parquet(df, symbol=symbol, derivative=derivative, timeframe=timeframe, data_dir=data_dir_obj)
        else:
            save_split_daily_parquet(df, symbol=symbol, derivative=derivative, timeframe=timeframe, data_dir=data_dir_obj)
            
        print(f"✅ Selesai mengelola data untuk {symbol} ({derivative} - {timeframe}).")

    except Exception as e:
        print(f"❌ Error saat memproses file {file_path}: {e}")
        
    finally:
        if path_obj.exists():
            path_obj.unlink()


# ==========================================
# 7. FUNGSI DOWNLOADER BINANCE VISION (BULANAN)
# ==========================================
def download_and_process_binance_vision(symbol: str, interval: str, start_date: str, end_date: str, base_data_dir: str, derivative: str):
    data_dir_obj = Path(base_data_dir)
    symbol = symbol.upper()
    months_to_download = pd.date_range(start=start_date, end=end_date, freq='MS')

    binance_columns = [
        "open_time", "open", "high", "low", "close", "volume", 
        "close_time", "quote_asset_volume", "number_of_trades", 
        "taker_buy_base_asset_volume", "taker_buy_quote_asset_volume", "ignore"
    ]

    print(f"\n🚀 Memulai Pipeline Bulanan: {symbol} ({derivative} - {interval})")

    for dt in months_to_download:
        year_str = dt.strftime('%Y')
        month_str = dt.strftime('%m')
        file_name = f"{symbol}-{interval}-{year_str}-{month_str}.zip"
        
        # Logika URL Spot vs Futures
        if derivative.lower() == "spot":
            url = f"https://data.binance.vision/data/spot/monthly/klines/{symbol}/{interval}/{file_name}"
        else:
            url = f"https://data.binance.vision/data/futures/um/monthly/klines/{symbol}/{interval}/{file_name}"
        
        print(f"[{year_str}-{month_str}] Mengunduh...", end=" ")

        try:
            response = requests.get(url, stream=True, timeout=20)
            if response.status_code == 200:
                with zipfile.ZipFile(BytesIO(response.content)) as z:
                    csv_filename = z.namelist()[0]
                    with z.open(csv_filename) as f:
                        df = pd.read_csv(f, names=binance_columns, low_memory=False)
                        
                    if str(df['open_time'].iloc[0]) == 'open_time':
                        df = df.iloc[1:].reset_index(drop=True)

                    for col in binance_columns:
                        df[col] = pd.to_numeric(df[col], errors='coerce')
                    
                    df = df.dropna(subset=['open_time'])
                    df = normalize_exchange_columns(df, exchange="binance")
                    
                    # ROUTER: Pilih cara simpan berdasarkan interval
                    if interval.lower() == "1d":
                        save_split_monthly_parquet(df, symbol=symbol, derivative=derivative, timeframe=interval, data_dir=data_dir_obj)
                    else:
                        save_split_daily_parquet(df, symbol=symbol, derivative=derivative, timeframe=interval, data_dir=data_dir_obj)
                        
                print("✅ Selesai jadi Parquet!")
            elif response.status_code == 404:
                print("⚠️ Lewati (Data belum rilis).")
            else:
                print(f"❌ Gagal (HTTP: {response.status_code})")
        except Exception as e:
            print(f"❌ Error sistem: {e}")
            

# ==========================================
# 8. FUNGSI DOWNLOADER BINANCE VISION (HARIAN)
# ==========================================
def download_and_process_binance_vision_daily(symbol: str, interval: str, start_date: str, end_date: str, base_data_dir: str, derivative: str):
    data_dir_obj = Path(base_data_dir)
    symbol = symbol.upper()
    days_to_download = pd.date_range(start=start_date, end=end_date, freq='D')

    binance_columns = [
        "open_time", "open", "high", "low", "close", "volume", 
        "close_time", "quote_asset_volume", "number_of_trades", 
        "taker_buy_base_asset_volume", "taker_buy_quote_asset_volume", "ignore"
    ]

    print(f"\n🚀 Memulai Pipeline Harian: {symbol} ({derivative} - {interval})")

    for dt in days_to_download:
        year_str = dt.strftime('%Y')
        month_str = dt.strftime('%m')
        day_str = dt.strftime('%d')
        file_name = f"{symbol}-{interval}-{year_str}-{month_str}-{day_str}.zip"
        
        # Logika URL Spot vs Futures
        if derivative.lower() == "spot":
            url = f"https://data.binance.vision/data/spot/daily/klines/{symbol}/{interval}/{file_name}"
        else:
            url = f"https://data.binance.vision/data/futures/um/daily/klines/{symbol}/{interval}/{file_name}"
        
        print(f"[{year_str}-{month_str}-{day_str}] Mengunduh...", end=" ")

        try:
            response = requests.get(url, stream=True, timeout=15)
            if response.status_code == 200:
                with zipfile.ZipFile(BytesIO(response.content)) as z:
                    csv_filename = z.namelist()[0]
                    with z.open(csv_filename) as f:
                        df = pd.read_csv(f, names=binance_columns, low_memory=False)
                        
                    if str(df['open_time'].iloc[0]) == 'open_time':
                        df = df.iloc[1:].reset_index(drop=True)
                        
                    for col in binance_columns:
                        df[col] = pd.to_numeric(df[col], errors='coerce')
                    
                    df = df.dropna(subset=['open_time'])
                    df = normalize_exchange_columns(df, exchange="binance")
                    
                    # ROUTER: Pilih cara simpan berdasarkan interval
                    if interval.lower() == "1d":
                        save_split_monthly_parquet(df, symbol=symbol, derivative=derivative, timeframe=interval, data_dir=data_dir_obj)
                    else:
                        save_split_daily_parquet(df, symbol=symbol, derivative=derivative, timeframe=interval, data_dir=data_dir_obj)
                        
                print("✅ Selesai jadi Parquet!")
            elif response.status_code == 404:
                print("⚠️ Belum tersedia (Rilis besok pagi UTC).")
            else:
                print(f"❌ Gagal (HTTP: {response.status_code})")
        except Exception as e:
            print(f"❌ Error sistem: {e}")