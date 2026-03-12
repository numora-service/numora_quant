import reflex as rx
import os
import pandas as pd
import httpx
import io

class PreviewUploadState(rx.State):
    is_loading: bool = False
    status_message: str = ""
    
    # State untuk Preview
    preview_ready: bool = False
    total_rows: int = 0
    columns: list[str] = []
    preview_data: list[list[str]] = []
    temp_file_path: str = ""

    async def handle_preview(self, files: list[rx.UploadFile]):
        """Tahap 1: Konversi CSV ke Parquet, Simpan Temp, dan Ambil 5 Baris Preview"""
        if not files:
            return
            
        self.is_loading = True
        self.status_message = "Membaca dan mengonversi data ke Parquet..."
        self.preview_ready = False
        yield 

        file = files[0]
        # 1. Baca data mentah (bytes) dari upload
        upload_data = await file.read()
        
        try:
         
            df                  = pd.read_csv(io.BytesIO(upload_data))
            filename_parquet    = file.filename.rsplit(".", 1)[0] + ".parquet"
            upload_dir          = rx.get_upload_dir()
            
            # Pastikan folder ada
            if not upload_dir.exists():
                upload_dir.mkdir(parents=True)
                
            dest_path = upload_dir / filename_parquet
            self.temp_file_path = str(dest_path)

            # 4. Simpan DataFrame ke format Parquet
            # index=False agar tidak menambah kolom index tambahan
            df.to_parquet(self.temp_file_path, index=False)

            # 5. Hitung total baris
            self.total_rows = len(df)

            # 6. Ambil 5 baris pertama untuk Preview UI
            df_prev = df.head(5)
            self.columns = df_prev.columns.tolist()
            self.preview_data = df_prev.astype(str).values.tolist()
            
            self.preview_ready = True
            self.status_message = f"Preview siap! File dikonversi ke Parquet ({self.total_rows:,} baris). pada: {self.temp_file_path}"
            
        except Exception as e:
            self.status_message = f"Gagal memproses file: {str(e)}"
            
        self.is_loading = False
        yield
        

    async def handle_save(self):
        """Tahap 2: Mengeksekusi penyimpanan jika user sudah setuju"""
        self.is_loading = True
        self.status_message = "Mengirim instruksi penyimpanan ke backend..."
        yield
        
        url = "http://localhost:8000/fast_api/upload_reciever"
        
        # Beritahu FastAPI untuk mulai memproses file temp_file_path
        async with httpx.AsyncClient() as client:
            try:
                response = await client.post(
                    url,
                    json={"file_path": self.temp_file_path},
                    timeout=10.0
                )
                if response.status_code == 200:
                    self.status_message = f"Sukses! {self.total_rows:,} baris sedang dipecah ke Parquet."
                    self.preview_ready = False # Sembunyikan tabel setelah simpan
                else:
                    self.status_message = "Gagal memproses data."
            except Exception as e:
                self.status_message = f"Gagal koneksi: {str(e)}"

        self.is_loading = False



def Tab_Data()->rx.Component:
    return rx.grid(


        rx.vstack(
            rx.heading("Upload & Validasi Data Binance", size="6"),
            rx.text("Tahap 1: Upload file", color="gray"),
            rx.text("Tahap 2: Validasi Data", color="gray"),
            rx.text("Tahap 3: Simpan.", color="gray"),
            
            # --- BLOK UPLOAD ---
            rx.upload(
                rx.vstack(
                    rx.icon(tag="upload", size=32),
                    rx.text("Seret dan lepas file CSV di sini"),
                    align_items="center",
                ),
                id="csv_upload",
                multiple=False,
                accept={"text/csv": [".csv"]},
                padding="2em",
                border=f"2px dashed {rx.color("accent", 7)}",
                width="100%",
            ),
            
            # Tombol Preview
            rx.button(
                "Preview Data",
                on_click=PreviewUploadState.handle_preview(rx.upload_files(upload_id="csv_upload")),
                loading=PreviewUploadState.is_loading,
                color_scheme="blue"
            ),

            # --- BLOK PREVIEW & TOMBOL SIMPAN (Hanya muncul jika preview_ready == True) ---

        ),
        rx.cond(
                PreviewUploadState.preview_ready,
                rx.vstack(
                   
                 
                    rx.cond(
                            PreviewUploadState.status_message != "",
                            rx.callout(rx.text(PreviewUploadState.status_message), icon="circle", width="100%")
                    ),
                    
                    # Tabel Preview
                    rx.scroll_area(
                        rx.table.root(
                            rx.table.header(
                                rx.table.row(
                                    rx.foreach(PreviewUploadState.columns, lambda col: rx.table.column_header_cell(col))
                                )
                            ),
                            rx.table.body(
                                rx.foreach(PreviewUploadState.preview_data, lambda row: rx.table.row(
                                    rx.foreach(row, lambda cell: rx.table.cell(cell))
                                ))
                            ),
                            size="1",
                            variant="surface"
                        ),
                        type="always", scrollbars="both", 
                        style={"maxWidth": "90%", "maxHeight": "250px"}
                    ),
                    
                    # Tombol Simpan Final
                    rx.button(
                        "Data Sudah Benar, Simpan & Pecah Parquet",
                        on_click=PreviewUploadState.handle_save,
                        loading=PreviewUploadState.is_loading,
                        color_scheme="green", # Warna hijau untuk menandakan aksi final
                        size="3",
                        # width="100%",
                        margin_top="1em"
                    ),
                    # width="100%",
                    # align_items="start",
                    # background="blue" # Hanya untuk debugging, bisa dihapus nanti
                ),
                
            ),
            
            # Pesan Status Umum
            
        
        columns="2",
        grid_template_columns="1fr 1fr",
        spacing="4",
        width="100%",
        # background_color=rx.color("red", 1),
    )