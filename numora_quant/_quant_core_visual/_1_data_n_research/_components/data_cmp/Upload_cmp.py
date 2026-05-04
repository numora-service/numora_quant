import os
import reflex as rx
import pandas as pd
import httpx
import io
from typing import Any
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.Binance_Downloader_cmp import binance_downloader

binance_vision = binance_downloader.create

class PreviewUploadState(rx.State):
    status_message: str         = "Upload Data"
    symbol:str                  = "BTCUSDT"
    
    # Preview
    data_frame: pd.DataFrame 
    is_loading: bool                = False
    preview_ready: bool             = False
    preview_data: list[list[str]]   = []
    total_rows: int                 = 0
    columns: list[str]              = [] 
    filename_parquet:str            = ""
    progress:int                    = 0
    
    # Validate
    temp_file_path: str = ""
    parquete_ready:bool = False
    
    
    @rx.event
    async def Preview(self, files: list[rx.UploadFile]):
        self.is_loading = True
        self.progress   = 50
        
        if not files:
            return
        
        try:
            file = files[0]
            upload_data             = await file.read()
            self.data_frame         = pd.read_csv(io.BytesIO(upload_data))
            self.total_rows         = len(self.data_frame)
            self.symbol             = file.filename.rsplit(".", 1)[0].split("-")[0]
            self.filename_parquet   = file.filename.rsplit(".", 1)[0] + ".parquet"
            
            
            df_prev             = self.data_frame.head(5)
            self.columns        = df_prev.columns.tolist()
            self.preview_data   = df_prev.astype(str).values.tolist()
            self.preview_ready  = True
            self.status_message = f"Coin: { self.symbol }, file siap dijadikan {self.filename_parquet}"
            
            self.is_loading = False
            
        except Exception as e:
            self.status_message = f"Gagal memproses file: {str(e)}"
            self.is_loading = False
    
    
    @rx.event
    async def Cancel_Upload(self):

        self.preview_ready  = False
        self.is_loading     = False
        self.parquete_ready = False
        self.status_message = "Upload Data"
        self.progress       = 0
            
            
            
    @rx.event
    async def validate_n_create_parquete(self):
        
        try:
            upload_dir          = rx.get_upload_dir()
            
            # Pastikan folder ada
            if not upload_dir.exists():
                upload_dir.mkdir(parents=True)
                
            dest_path = upload_dir / self.filename_parquet
            self.temp_file_path = str(dest_path)

            self.data_frame.to_parquet(self.temp_file_path, index=False)

            self.status_message = f"File Berhasil dikonversi ke Parquet pada: {self.temp_file_path} next: Kirim ke Background Task"
            
            self.is_loading     = False
            self.parquete_ready = True
            self.progress       = 100
            
        except Exception as e:
            self.status_message = f"Gagal dikonversi: {str(e)}"
            self.is_loading = False
            
        self.is_loading = False
        yield
        

    async def Send_dir_to_upload_receiver(self):
        """Tahap 2: Mengeksekusi penyimpanan jika user sudah setuju"""
        self.is_loading = True
        self.status_message = "Mengirim instruksi penyimpanan ke backend..."
        yield
        
        # Tahap 5: konfigurasi via env var (default localhost untuk dev).
        # Gunakan FASTAPI_INTERNAL_BASE_URL sesuai .env.example.
        backend_base = os.environ.get("FASTAPI_INTERNAL_BASE_URL", "http://localhost:8000")
        url = f"{backend_base}/fast_api/upload_reciever"
        
        # Beritahu FastAPI untuk mulai memproses file temp_file_path
        async with httpx.AsyncClient() as client:
            try:
                response = await client.post(
                    url,
                    json={
                        "file_path": self.temp_file_path,
                        "symbol":  self.symbol, # Bisa diubah dinamis jika nanti UI memungkinkan pilihan simbol
                        "exchange": "Binance" # Bisa diubah dinamis jika nanti UI memungkinkan pilihan
                        },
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



def upload_cmp()->rx.Component:
    return  rx.fragment(
               
                # rx.link(
                #     rx.heading("Upload Data CSV From"),
                #     ref="https://data.binance.vision/?prefix=data/futures/um/",
                #     is_external=True,
                # ),
                rx.grid(
                    rx.vstack(
                        rx.upload(
                            rx.vstack(
                                rx.icon(tag="upload", size=32),
                                rx.text("Seret dan lepas file CSV dari Binance Vision Data di sini"),
                                align_items="center",
                            ),
                            id="csv_upload",
                            multiple=False,
                            accept={"text/csv": [".csv"]},
                            border=f"2px dashed {rx.color("accent", 7)}",
                            on_drop=PreviewUploadState.Preview(rx.upload_files(upload_id="csv_upload")),
                        ),
                    ),
                
                    rx.vstack(
                        rx.text(PreviewUploadState.status_message),
                        rx.progress( value=PreviewUploadState.progress, max_height="20px"),
                        rx.cond(
                                PreviewUploadState.preview_ready,
                                rx.vstack(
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
                                        style={"maxWidth": "100%", "maxHeight": "250px"}
                                    ),
                                    
                                    rx.hstack(
                                      
                                        rx.button(
                                            rx.icon("trash"),
                                            "Delete",
                                            on_click=PreviewUploadState.Cancel_Upload,
                                        
                                            color_scheme="red", 
                                            size="3",
                                            
                                        ),
                                        rx.cond(
                                            PreviewUploadState.parquete_ready,
                                            
                                            rx.button(
                                                rx.icon("send"),
                                                "Send to Background Task",
                                                on_click=PreviewUploadState.Send_dir_to_upload_receiver,
                                                loading=PreviewUploadState.is_loading,
                                                color_scheme="green", # Warna hijau untuk menandakan aksi final
                                                size="3",
                                            ),
                                            
                                            rx.button(
                                                rx.icon("save"),
                                                "Save and Create Parquete Data",
                                                on_click=PreviewUploadState.validate_n_create_parquete,
                                                color_scheme="green", 
                                                size="3",
                                            ),
                                        ),
                                        
                                        spacing="4"
                                    ),
                                
                                    # width="100%",
                                    # align_items="start",
                                    # background="blue" # Hanya untuk debugging, bisa dihapus nanti
                                ),
                        ),
                        spacing="2"
                    ),
                    
                columns="2",
                spacing="4",
                grid_template_columns="auto 1fr",
                width="100%",
            ),
            binance_vision(),
    )