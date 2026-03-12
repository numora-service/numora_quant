import os
import pandas as pd
from fastapi import FastAPI, BackgroundTasks, HTTPException
from pydantic import BaseModel

# Inisialisasi app (jika kamu menjalankan FastAPI terpisah)
# app = FastAPI()

# 1. Skema Data Pydantic untuk menerima payload JSON dari Reflex
class UploadReceiverRequest(BaseModel):
    file_path: str

# 2. Fungsi Background Worker (Pekerja Keras)
def split_parquet_daily(file_path: str):
    """Membaca file temp Parquet, memecah per hari, lalu menghapus file temp"""
    try:
        # Tentukan folder tujuan akhir
        output_dir = "data/daily_binance"
        os.makedirs(output_dir, exist_ok=True)

        # A. Baca file Parquet sementara yang dikirim dari Reflex
        print(f"🔄 Memulai pemecahan data untuk: {file_path}")
        df = pd.read_parquet(file_path)

        # B. Cari kolom waktu (Binance biasanya 'open_time' atau 'timestamp')
        time_col = "open_time" if "open_time" in df.columns else "timestamp"
        
        if time_col not in df.columns:
            raise ValueError(f"Kolom waktu tidak ditemukan. Kolom yang ada: {df.columns.tolist()}")

        # C. Konversi waktu UNIX milidetik ke Datetime UTC, lalu ubah ke WITA
        # Ini krusial agar Initial Balance (IB) dan Value Area (VA) di TPO kamu presisi
        df["datetime"] = pd.to_datetime(df[time_col], unit="ms")
        df["datetime"] = df["datetime"].dt.tz_localize("UTC").dt.tz_convert("Asia/Makassar")

        # D. Buat kolom format nama file "dddd-mm-yy" (contoh: Monday-03-24)
        df["file_date"] = df["datetime"].dt.strftime("%A-%m-%y")

        # E. Group By hari dan simpan menjadi file Parquet terpisah
        for date_str, group_df in df.groupby("file_date"):
            save_path = os.path.join(output_dir, f"{date_str}.parquet")
            
            # Buang kolom bantuan 'file_date' agar data tetap bersih
            # index=False secara default sudah di-handle oleh to_parquet, tapi amannya kita drop kolom saja
            group_df.drop(columns=["file_date"]).to_parquet(save_path, index=False)
            
        print(f"✅ Berhasil memecah data harian ke folder '{output_dir}'.")

    except Exception as e:
        print(f"❌ Error saat memecah Parquet: {e}")
        
    finally:
        # F. Housekeeping: Hapus file temporary agar harddisk tidak penuh
        if os.path.exists(file_path):
            os.remove(file_path)
            print(f"🧹 File temporary {file_path} telah dihapus.")

# 3. Endpoint FastAPI
# Sesuaikan route-nya dengan URL yang kamu panggil di httpx Reflex
# @app.post("/fast_api/upload_reciever")
# async def receive_and_process_upload(request: UploadReceiverRequest, background_tasks: BackgroundTasks):
#     """
#     Endpoint ini menerima path file Parquet dari Reflex, 
#     lalu menyuruh BackgroundTasks untuk memecahnya.
#     """
#     file_path = request.file_path
    
#     # Validasi cepat apakah file benar-benar ada di server
#     if not os.path.exists(file_path):
#         raise HTTPException(status_code=404, detail="File temporary tidak ditemukan di server.")

#     # Masukkan tugas berat ke background agar merespons Reflex secara instan
#     background_tasks.add_task(split_parquet_daily, file_path)
    
#     return {
#         "status": "success",
#         "message": "Instruksi diterima. Data sedang dipecah dan dikonversi ke zona waktu WITA di latar belakang."
#     }