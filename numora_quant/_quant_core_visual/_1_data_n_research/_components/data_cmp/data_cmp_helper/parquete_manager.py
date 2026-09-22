from pathlib    import Path
from io         import BytesIO

import os
import pandas as pd
import requests
import zipfile
import shutil

# ==========================================
# 4C. FUNGSI SIMPAN DATA TAHUNAN (Untuk 1mo)
# ==========================================
def save_split_yearly_parquet(df: pd.DataFrame, symbol: str, derivative: str, timeframe: str, data_dir: Path):
    folder_path = ensure_directory(data_dir, symbol, derivative, timeframe)

    if df["datetime"].dt.tz is None:
        df["datetime"] = df["datetime"].dt.tz_localize("UTC")
    else:
        df["datetime"] = df["datetime"].dt.tz_convert("UTC")

    # KUNCI UTAMA: Kita hanya mengambil Tahun-nya saja (Contoh: "2026")
    df["file_year"] = df["datetime"].dt.strftime("%Y")
    df["datetime"] = df["datetime"].dt.tz_convert("Asia/Makassar")

    # Looping berdasarkan Tahun (Jika terpotong 2 tahun berbeda)
    for year_str, group_df in df.groupby("file_year"):
        save_path = folder_path / f"{year_str}.parquet"
        group_clean = group_df.drop(columns=["file_year"])

        if save_path.exists():
            existing_df = pd.read_parquet(save_path)
            combined_df = pd.concat([existing_df, group_clean])
            combined_df = combined_df.drop_duplicates(subset=["datetime"]).sort_values("datetime")
            combined_df.to_parquet(save_path, index=False)
        else:
            group_clean.to_parquet(save_path, index=False)

# ==========================================
# 5B. FUNGSI BACA DATA TAHUNAN
# ==========================================
def read_yearly_parquet(data_dir: Path, symbol: str, derivative: str, timeframe: str, year_str: str) -> pd.DataFrame:
    # year_str formatnya harus "YYYY" (Contoh: "2026")
    file_path = data_dir / symbol.upper() / derivative.lower() / timeframe.lower() / f"{year_str}.parquet"
    if not file_path.exists():
        raise FileNotFoundError(f"Data offline {symbol} ({derivative} - {timeframe}) pada tahun {year_str} tidak ditemukan di {file_path}")
    return pd.read_parquet(file_path)

# ==========================================
# 9. FUNGSI RESAMPLING (Ubah Timeframe Dinamis)
# ==========================================
def resample_dataframe(df: pd.DataFrame, target_tf: str) -> pd.DataFrame:
    """
    Menyulap data timeframe kecil (misal: 1d) menjadi timeframe besar (misal: 1mo, 1w).
    Sangat efisien karena berjalan 100% di RAM lokal (tanpa internet).
    """
    if df.empty or "datetime" not in df.columns:
        return df

    # Kamus terjemahan Timeframe Kripto ke format Pandas Offset
    # MS = Month Start (Tanggal 1), W = Weekly (Mingguan), D = Daily
    tf_mapping = {
        "1m": "1min", "3m": "3min", "5m": "5min", "15m": "15min",
        "30m": "30min", "1h": "1h", "2h": "2h", "4h": "4h",
        "1d": "D", "1w": "W", "1mo": "MS" 
    }

    pandas_tf = tf_mapping.get(target_tf.lower())
    if not pandas_tf:
        raise ValueError(f"⚠️ Timeframe '{target_tf}' tidak dikenali oleh Resampler.")

    # 1. Jadikan kolom datetime sebagai Index (Syarat wajib resample Pandas)
    df_indexed = df.set_index("datetime")

    # 2. Aturan Agregasi OHLCV
    ohlcv_dict = {
        "open": "first",    # Harga Buka = Harga di detik pertama
        "high": "max",      # Harga Tertinggi = Nilai max selama periode tersebut
        "low": "min",       # Harga Terendah = Nilai min selama periode tersebut
        "close": "last",    # Harga Tutup = Harga di detik terakhir
        "volume": "sum"     # Volume = Total akumulasi volume
    }

    # 3. Lakukan Resampling
    df_resampled = df_indexed.resample(pandas_tf).agg(ohlcv_dict)

    # 4. Bersihkan baris kosong (jika ada gap waktu di data asli) dan kembalikan Index
    df_resampled = df_resampled.dropna().reset_index()

    return df_resampled


# ==========================================
# 10. CRUD: READ (Baca Range Tanggal)
# ==========================================
def read_parquet_range(data_dir: Path, symbol: str, derivative: str, timeframe: str, start_date: str, end_date: str) -> pd.DataFrame:
    """
    Menggabungkan beberapa file Parquet sekaligus berdasarkan rentang tanggal.
    Format input: YYYY-MM-DD (Contoh: start="2026-01-01", end="2026-01-10")
    """
    folder_path = data_dir / symbol.upper() / derivative.lower() / timeframe.lower()
    if not folder_path.exists():
        return pd.DataFrame() # Return DataFrame kosong jika folder tidak ada

    # Buat list tanggal yang ingin dicari
    date_range = pd.date_range(start=start_date, end=end_date, freq="D").strftime("%Y-%m-%d")
    
    dataframes = []
    for date_str in date_range:
        file_path = folder_path / f"{date_str}.parquet"
        if file_path.exists():
            dataframes.append(pd.read_parquet(file_path))

    if not dataframes:
        return pd.DataFrame()

    # Gabungkan semua data, hapus duplikat, dan urutkan
    combined_df = pd.concat(dataframes, ignore_index=True)
    combined_df = combined_df.drop_duplicates(subset=["datetime"]).sort_values("datetime")
    
    return combined_df


# ==========================================
# 11. CRUD: UPDATE (Timpa File Lama)
# ==========================================
def update_parquet_file(data_dir: Path, symbol: str, derivative: str, timeframe: str, file_name: str, updated_df: pd.DataFrame) -> bool:
    """
    Menyimpan atau menimpa ulang satu file Parquet spesifik (berguna jika Anda memperbaiki data bolong/bad candle).
    Pastikan file_name tidak menggunakan ekstensi (Contoh: file_name="2026-01-01")
    """
    
    folder_path = ensure_directory(data_dir, symbol, derivative, timeframe)
    file_path = folder_path / f"{file_name}.parquet"
    
    try:
        updated_df.to_parquet(file_path, index=False)
        return True
    except Exception as e:
        print(f"❌ Gagal update file {file_path.name}: {e}")
        return False


# ==========================================
# 12. CRUD: DELETE (Hapus File atau Folder)
# ==========================================
def delete_parquet_file(data_dir: Path, symbol: str, derivative: str, timeframe: str, file_name: str) -> bool:
    """Menghapus 1 file Parquet secara spesifik."""
    file_path = data_dir / symbol.upper() / derivative.lower() / timeframe.lower() / f"{file_name}.parquet"
    
    if file_path.exists():
        file_path.unlink() # Hapus file
        print(f"🧹 File {file_path.name} berhasil dihapus.")
        return True
    
    print(f"⚠️ File {file_path.name} tidak ditemukan.")
    return False

def delete_symbol_data(data_dir: Path, symbol: str, derivative: str = None) -> bool:
    """
    Menghapus seluruh data koin.
    Jika derivative diisi ("spot"/"futures"), hanya folder itu yang dihapus.
    Jika tidak diisi, menghapus seluruh koin sampai ke akarnya.
    """
    if derivative:
        target_dir = data_dir / symbol.upper() / derivative.lower()
    else:
        target_dir = data_dir / symbol.upper()
        
    if target_dir.exists():
        shutil.rmtree(target_dir) # Hapus folder beserta seluruh isinya
        print(f"🔥 Seluruh data {symbol} {derivative if derivative else ''} telah dihanguskan!")
        return True
    
    return False


# ==========================================
# 13. GENERATOR: BIKIN DATA 1MO DARI 1D LOKAL
# ==========================================
def generate_1mo_from_1d(data_dir: Path, symbol: str, derivative: str, year: int) -> bool:
    """
    Membaca data 1D (harian) selama 1 tahun penuh, me-resample menjadi 1mo (1 bulan),
    lalu menyimpannya sebagai file tahunan (YYYY.parquet) di folder 1mo.
    """
    start_date = f"{year}-01-01"
    end_date = f"{year}-12-31"

    print(f"🔄 Memproses Resampling 1D -> 1mo untuk {symbol} ({derivative}) Tahun {year}...")

    # 1. Baca seluruh data 1D di tahun tersebut menggunakan fungsi CRUD Read kita
    # Fungsi ini akan otomatis menemukan file 2026-01-01.parquet, 2026-02-01.parquet, dst.
    df_1d = read_parquet_range(
        data_dir=data_dir,
        symbol=symbol,
        derivative=derivative,
        timeframe="1d",
        start_date=start_date,
        end_date=end_date
    )

    if df_1d.empty:
        print(f"⚠️ Data 1D untuk tahun {year} tidak ditemukan. Pastikan Anda sudah download data 1D-nya.")
        return False

    # 2. Lakukan keajaiban Resampling (Ubah 365 baris menjadi 12 baris)
    df_1mo = resample_dataframe(df_1d, "1mo")

    # 3. Simpan hasilnya ke folder 1mo menggunakan penyimpan Tahunan
    save_split_yearly_parquet(
        df=df_1mo,
        symbol=symbol,
        derivative=derivative,
        timeframe="1mo",
        data_dir=data_dir
    )

    print(f"✅ Berhasil! Data 1mo tahun {year} tersimpan (Total: {len(df_1mo)} bulan).")
    return True

def batch_generate_1mo_from_1d(data_dir: Path, symbol: str, derivative: str, start_year: int, end_year: int):
    """
    Fungsi praktis untuk memproses banyak tahun sekaligus (Batch Processing).
    """
    print(f"\n🚀 Memulai Batch Resampling 1D -> 1mo untuk {symbol} ({start_year} - {end_year})")
    for current_year in range(start_year, end_year + 1):
        generate_1mo_from_1d(data_dir, symbol, derivative, current_year)
    print("🎉 Seluruh proses Batch Resampling selesai!")















# FUNGTION LAMA DIBAWAH INI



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
# 4A. FUNGSI SIMPAN & PECAH DATA (DAILY)
# ==========================================
# 💡 PERBAIKAN: Tambahkan parameter opsional data_type="klines" di akhir parameter
def save_split_daily_parquet(df: pd.DataFrame, symbol: str, derivative: str, timeframe: str, data_dir: Path, data_type: str = "klines"):
    folder_path = ensure_directory(data_dir, symbol, derivative, timeframe)

    # Lokalisasi Zona Waktu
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
            
            # ========================================================
            # 💡 PERCABANGAN DEDUPLIKASI (AMAN DARI DATA LOSS)
            # ========================================================
            if data_type == "aggTrades":
                # Jika data transaksi, filter duplikat pakai ID Transaksi
                combined_df = combined_df.drop_duplicates(subset=["agg_trade_id"]).sort_values("agg_trade_id")
            else:
                # Jika klines, filter pakai datetime seperti biasa
                combined_df = combined_df.drop_duplicates(subset=["datetime"]).sort_values("datetime")
                
            combined_df.to_parquet(save_path, index=False)
        else:
            # Sorting file baru pertama kali
            if data_type == "aggTrades":
                group_clean = group_clean.sort_values("agg_trade_id")
            else:
                group_clean = group_clean.sort_values("datetime")
                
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

def read_monthly_parquet2(data_dir: Path, symbol: str, derivative: str, timeframe: str, month_str: str) -> pd.DataFrame:
    file_path = data_dir / symbol.upper() / derivative.lower() / timeframe.lower() / f"{month_str}.parquet"
    if not file_path.exists():
        raise FileNotFoundError(f"Data offline {symbol} ({derivative} - {timeframe}) pada {month_str} tidak ditemukan di {file_path}")
    return pd.read_parquet(file_path)
  

def read_monthly_parquet(data_dir: Path, symbol: str, derivative: str, timeframe: str, year_month:str):
   # Asumsi date_str formatnya "YYYY-MM-DD" (misal: "2026-04-01")
    # Kita ambil "2026-04" saja untuk mencari semua file di bulan itu
    month_pattern = year_month.rsplit("-", 1)[0] 
    
    path = Path(data_dir) / symbol.upper() / derivative.lower() / timeframe.lower()
    
    # Ambil semua file yang berawal dengan YYYY-MM
    files = list(path.glob(f"{month_pattern}-*.parquet"))
    
    if not files:
        print(f"⚠️ Warning: Tidak ada file ditemukan untuk pola {month_pattern} di {path}")
        return pd.DataFrame() # Kembalikan DF kosong agar tidak crash di langkah berikutnya

    df_list = []
    for f in files:
        try:
            temp_df = pd.read_parquet(f)
            if not temp_df.empty:
                df_list.append(temp_df)
        except Exception as e:
            print(f"❌ Gagal membaca file {f.name}: {e}")

    # --- PROTEKSI DI SINI ---
    if len(df_list) == 0:
        print("⚠️ Warning: df_list kosong setelah mencoba membaca file.")
        return pd.DataFrame()

    df_monthly = pd.concat(df_list, ignore_index=True)
    
    # Pastikan terurut berdasarkan waktu jika ada kolom datetime
    # if 'datetime' in df_monthly.columns:
    #     df_monthly = df_monthly.sort_values('datetime')
        
    return df_monthly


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
def download_and_process_binance_vision(symbol: str, interval: str, start_date: str, end_date: str, base_data_dir: str, derivative: str, data_type: str = "klines"):
    data_dir_obj = Path(base_data_dir)
    symbol = symbol.upper()
    # 🛠️ FIX: normalisasi start_date ke tanggal 1 bulan tsb supaya bulan
    # pertama TIDAK diskip kalau user mulai di tengah bulan. `freq='MS'`
    # (Month Start) meng-skip anchor kalau start_date bukan tanggal 1.
    start_month = pd.Timestamp(start_date).to_period("M").to_timestamp()
    months_to_download = pd.date_range(start=start_month, end=end_date, freq='MS')

    binance_columns = [
        "open_time", "open", "high", "low", "close", "volume", 
        "close_time", "quote_asset_volume", "number_of_trades", 
        "taker_buy_base_asset_volume", "taker_buy_quote_asset_volume", "ignore"
    ]
    
    # 💡 KOLOM KHUSUS AGGTRADES
    aggtrades_columns = ["agg_trade_id", "price", "quantity", "first_trade_id", "last_trade_id", "transact_time", "is_buyer_maker"]

    print(f"\n🚀 Memulai Pipeline Bulanan: {symbol} ({derivative} - {data_type} {interval})")

    for dt in months_to_download:
        year_str = dt.strftime('%Y')
        month_str = dt.strftime('%m')
        
        # 💡 PERCABANGAN URL & NAMA FILE
        if data_type == "aggTrades":
            file_name = f"{symbol}-aggTrades-{year_str}-{month_str}.zip"
            if derivative.lower() == "spot":
                url = f"https://data.binance.vision/data/spot/monthly/aggTrades/{symbol}/{file_name}"
            else:
                url = f"https://data.binance.vision/data/futures/um/monthly/aggTrades/{symbol}/{file_name}"
        else:
            file_name = f"{symbol}-{interval}-{year_str}-{month_str}.zip"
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
                        
                        # 💡 PERCABANGAN PEMBACAAN CSV
                        if data_type == "aggTrades":
                            df = pd.read_csv(f, names=aggtrades_columns, low_memory=False)
                            
                            # Cek header berlebih
                            if str(df['transact_time'].iloc[0]) == 'transact_time' or str(df['transact_time'].iloc[0]) == 'T':
                                df = df.iloc[1:].reset_index(drop=True)
                                
                            for col in ['price', 'quantity', 'transact_time']:
                                df[col] = pd.to_numeric(df[col], errors='coerce')
                            
                            df = df.dropna(subset=['transact_time'])
                            
                            # Konversi boolean string jika ada
                            if df['is_buyer_maker'].dtype == object:
                                df['is_buyer_maker'] = df['is_buyer_maker'].astype(str).str.lower().map({'true': True, 'false': False})
                                
                            # Buat kolom datetime standar agar bisa dibaca oleh parquet_manager
                            df['datetime'] = pd.to_datetime(df['transact_time'], unit='ms')
                            
                        else:
                            # LOGIKA KLINES LAMA (TIDAK DISENTUH SAMA SEKALI)
                            df = pd.read_csv(f, names=binance_columns, low_memory=False)
                            if str(df['open_time'].iloc[0]) == 'open_time':
                                df = df.iloc[1:].reset_index(drop=True)
                            for col in binance_columns:
                                df[col] = pd.to_numeric(df[col], errors='coerce')
                            df = df.dropna(subset=['open_time'])
                            df = normalize_exchange_columns(df, exchange="binance")
                    
                    # ROUTER PENGARSIPAN
                    if data_type == "aggTrades":
                        # AggTrades ukurannya sangat besar, selalu pecah menjadi harian
                        save_split_daily_parquet(df, symbol=symbol, derivative=derivative, timeframe="aggTrades", data_dir=data_dir_obj)
                    else:
                        if interval.lower() == "1mo":
                            save_split_yearly_parquet(df, symbol=symbol, derivative=derivative, timeframe=interval, data_dir=data_dir_obj)
                        elif interval.lower() == "1d":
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
def download_and_process_binance_vision_daily(symbol: str, interval: str, start_date: str, end_date: str, base_data_dir: str, derivative: str, data_type: str = "klines"):
    data_dir_obj = Path(base_data_dir)
    symbol = symbol.upper()
    days_to_download = pd.date_range(start=start_date, end=end_date, freq='D')

    binance_columns = [
        "open_time", "open", "high", "low", "close", "volume", 
        "close_time", "quote_asset_volume", "number_of_trades", 
        "taker_buy_base_asset_volume", "taker_buy_quote_asset_volume", "ignore"
    ]
    
    # 💡 KOLOM KHUSUS AGGTRADES
    aggtrades_columns = ["agg_trade_id", "price", "quantity", "first_trade_id", "last_trade_id", "transact_time", "is_buyer_maker"]

    print(f"\n🚀 Memulai Pipeline Harian: {symbol} ({derivative} - {data_type} {interval})")

    for dt in days_to_download:
        year_str = dt.strftime('%Y')
        month_str = dt.strftime('%m')
        day_str = dt.strftime('%d')
        
        # 💡 PERCABANGAN URL & NAMA FILE
        if data_type == "aggTrades":
            file_name = f"{symbol}-aggTrades-{year_str}-{month_str}-{day_str}.zip"
            if derivative.lower() == "spot":
                url = f"https://data.binance.vision/data/spot/daily/aggTrades/{symbol}/{file_name}"
            else:
                url = f"https://data.binance.vision/data/futures/um/daily/aggTrades/{symbol}/{file_name}"
        else:
            file_name = f"{symbol}-{interval}-{year_str}-{month_str}-{day_str}.zip"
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
                        
                        # 💡 PERCABANGAN PEMBACAAN CSV
                        if data_type == "aggTrades":
                            df = pd.read_csv(f, names=aggtrades_columns, low_memory=False)
                            
                            # Cek header berlebih
                            if str(df['transact_time'].iloc[0]) == 'transact_time' or str(df['transact_time'].iloc[0]) == 'T':
                                df = df.iloc[1:].reset_index(drop=True)
                                
                            for col in ['price', 'quantity', 'transact_time']:
                                df[col] = pd.to_numeric(df[col], errors='coerce')
                            
                            df = df.dropna(subset=['transact_time'])
                            
                            if df['is_buyer_maker'].dtype == object:
                                df['is_buyer_maker'] = df['is_buyer_maker'].astype(str).str.lower().map({'true': True, 'false': False})
                                
                            # Buat kolom datetime standar agar bisa dibaca oleh parquet_manager
                            df['datetime'] = pd.to_datetime(df['transact_time'], unit='ms')
                            
                        else:
                            # LOGIKA KLINES LAMA (TIDAK DISENTUH)
                            df = pd.read_csv(f, names=binance_columns, low_memory=False)
                            if str(df['open_time'].iloc[0]) == 'open_time':
                                df = df.iloc[1:].reset_index(drop=True)
                            for col in binance_columns:
                                df[col] = pd.to_numeric(df[col], errors='coerce')
                            df = df.dropna(subset=['open_time'])
                            df = normalize_exchange_columns(df, exchange="binance")
                    
                    # ROUTER PENGARSIPAN
                    if data_type == "aggTrades":
                        save_split_daily_parquet(df, symbol=symbol, derivative=derivative, timeframe="aggTrades", data_dir=data_dir_obj)
                    else:
                        if interval.lower() == "1mo":
                            save_split_yearly_parquet(df, symbol=symbol, derivative=derivative, timeframe=interval, data_dir=data_dir_obj)
                        elif interval.lower() == "1d":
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