import asyncio
import os
import reflex as rx
import httpx 
from datetime import date, timedelta

from numora_quant._quant_core_calculation._1_data_n_research.io.data_coverage import MAX_RANGES, coverage_all

# Nama jenis data untuk ditampilkan. Kuncinya = `data_type` yang dikirim ke FastAPI.
DATA_LABELS = {
    "klines": "Candle",
    "aggTrades": "Transaksi (aggTrades)",
    "openInterest": "Open interest",
    "optionGex": "Gamma opsi",
    "funding": "Funding",
}
# Tombol "Unduh semua": satu klik mengunduh semua yang terbit dan belum ada, di luar holdout (`download_type` "full").
FULL_BUTTONS = (("openInterest", "Open interest"), ("optionGex", "Gamma opsi"), ("funding", "Funding"))
FULL_GUIDE = (
    "Unduh semua: satu klik mengunduh semua yang sudah terbit, di luar holdout. Open interest sejak 1 Sep 2020 "
    "dan gamma opsi 18 Mei sampai 23 Okt 2023: hari yang sudah ada dilewati. Funding sejak 1 Jan 2020: diunduh "
    "ulang per bulan (beberapa menit)."
)
COVERAGE_GUIDE = (
    "Dihitung dari nama berkas per hari UTC, dari berkas pertama sampai kemarin. Klik satu baris untuk melihat "
    "rinciannya. Di kalender, angka = jumlah hari di bulan itu yang berkasnya sudah ada, dan sel makin terang "
    "berarti makin lengkap. Berkas yang ada belum tentu lengkap isinya."
)
_CELL = "34px"


def _number(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def _backend_url(path: str) -> str:
    """Build URL ke FastAPI internal lewat env var (Tahap 5).

    Default ke localhost:8000 untuk dev. Set FASTAPI_INTERNAL_BASE_URL
    pada deployment production.
    """
    base = os.environ.get("FASTAPI_INTERNAL_BASE_URL", "http://localhost:8000")
    return f"{base.rstrip('/')}/{path.lstrip('/')}"

POLL_SECONDS = 1.0
MAX_POLL_SECONDS = 3 * 60 * 60


async def _send_download(state, interval: str, period: str, start_date: str, end_date: str):
    """Kirim instruksi unduh ke FastAPI, lalu pantau sampai selesai dan tampilkan hasilnya.

    Dipanggil dari event latar (`background=True`), jadi state hanya diubah di dalam `async with state`
    dan tampilan tetap bisa dipakai selama unduhan berjalan.
    """
    async with state:
        if state.is_downloading:
            return
        state.is_downloading = True
        state.download_state = "running"
        state.status_message = (
            f"🔄 Mengirim instruksi unduh semua {DATA_LABELS.get(state.data_type, state.data_type)} ke FastAPI..."
            if period == "full"
            else f"🔄 Mengirim instruksi {interval} ({period}) ke FastAPI..."
        )
        payload = {
            "symbol": state.symbol,
            "interval": interval,
            "start_date": start_date,
            "end_date": end_date,
            "download_type": period,
            "DATA_DIR": state.DATA_DIR_BASE,
            "derivative": "spot" if state.isSpot else "futures",
            "data_type": state.data_type,  # 💡 INJEKSI PARAMETER
        }

    result_state, message = "failed", "❌ Gagal diproses API."
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(_backend_url("/fast_api/download_vision"), json=payload, timeout=10.0)
            body = response.json() if response.status_code == 200 else {}
            job = body.get("job")
            if response.status_code != 200:
                message = f"❌ Gagal diproses API (HTTP {response.status_code})."
            elif body.get("status") != "success":
                message = f"❌ {body.get('message', 'Instruksi ditolak.')}"
            elif not job:
                # aggTrades masih lewat jalur lama yang tidak melaporkan hasil.
                result_state, message = "done", "✅ Instruksi sukses dikirim! Cek terminal backend."
            else:
                result_state, message = await _wait_for_job(state, client, job)
    except Exception as e:
        message = f"❌ Gagal koneksi: {str(e)}"

    async with state:
        state.is_downloading = False
        state.download_state = result_state
        state.status_message = message
        state._load_coverage()  # riwayat unduhan ikut diperbarui begitu unduhan selesai


async def _wait_for_job(state, client: httpx.AsyncClient, job: str) -> tuple[str, str]:
    """Tanya status unduhan tiap detik. Mengembalikan (keadaan akhir, pesan untuk ditampilkan)."""
    waited = 0.0
    last_message = ""
    while waited < MAX_POLL_SECONDS:
        response = await client.get(_backend_url("/fast_api/download_status"), params={"job": job}, timeout=10.0)
        status = response.json() if response.status_code == 200 else {}
        current, text = status.get("state"), status.get("message", "")
        if current == "running":
            if text != last_message:
                last_message = text
                async with state:
                    state.status_message = f"🔄 {text}"
            await asyncio.sleep(POLL_SECONDS)
            waited += POLL_SECONDS
            continue
        if current == "done":
            return ("done", f"✅ {text}") if status.get("ok") else ("warning", f"⚠️ {text}")
        return "failed", f"❌ {text or 'Status unduhan tidak bisa dibaca.'}"
    return "warning", f"⚠️ Unduhan {job} masih berjalan di backend. Pantau lewat terminal backend."


class binance_downloader(rx.ComponentState):
    symbol: str = "BTCUSDT"
    
    selected_from_month: str = (date.today() - timedelta(weeks=4)).strftime("%Y-%m")
    selected_to_month:  str = (date.today() - timedelta(days=1)).strftime("%Y-%m")
    
    # Baris "Monthly 1D" punya isian sendiri, supaya yang diunduh sama dengan yang tertulis di barisnya.
    selected_from_month_1d: str = (date.today() - timedelta(weeks=4)).strftime("%Y-%m")
    selected_to_month_1d: str = (date.today() - timedelta(days=1)).strftime("%Y-%m")

    selected_from_date: str = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
    selected_to_date: str = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
    
    is_downloading: bool = False
    status_message: str = "Siap mengirim instruksi ke API."
    # running / done / warning / failed: menentukan warna pesan status
    download_state: str = "done"
    
    DATA_DIR_BASE: str = "numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data"

    isSpot: bool = False
    
    # 💡 FITUR BARU: Penentu Jenis Data (Default: klines)
    data_type: str = "klines"

    # --- RIWAYAT UNDUHAN (tanggal mana yang sudah ada, mana yang belum) ---
    cov_summary: list[dict[str, str]] = []   # satu baris per jenis data
    cov_have: list[dict[str, str]] = []      # rentang tanggal yang sudah ada, untuk jenis data terpilih
    cov_missing: list[dict[str, str]] = []   # rentang tanggal yang belum ada
    cov_grid: list[dict[str, str]] = []      # kalender tahun x bulan, sudah diratakan (13 sel per tahun)
    cov_note: str = ""
    cov_tab: str = "calendar"

    def _load_coverage(self):
        """Hitung ulang riwayat unduhan dari nama berkas di disk (tidak ada berkas yang dibuka)."""
        derivative = "spot" if self.isSpot else "futures"
        try:
            found = coverage_all(self.DATA_DIR_BASE, self.symbol, derivative)
        except Exception as exc:  # simbol aneh atau folder tidak terbaca: tampilkan, jangan menjatuhkan halaman
            self.cov_summary, self.cov_have, self.cov_missing, self.cov_grid = [], [], [], []
            self.cov_note = f"Riwayat tidak bisa dibaca: {exc}"
            return
        self.cov_summary = [
            {
                "key": item["key"],
                "label": item["label"],
                "first": item["first"] or "-",
                "last": item["last"] or "-",
                "days": _number(item["days"]),
                "gaps": _number(item["gaps"]),
                "share": f"{item['share']:.1f}%".replace(".", ",") if item["days"] else "-",
                "size": f"{item['size_mb']:,.1f} MB".replace(",", "X").replace(".", ",").replace("X", "."),
                "state": "" if item["available"] else "tidak ada di pasar ini",
            }
            for item in found
        ]
        chosen = next((item for item in found if item["key"] == self.data_type), found[0])
        self.cov_have = [
            {"start": row["start"], "end": row["end"], "days": _number(row["days"])} for row in chosen["have"]
        ]
        self.cov_missing = [
            {
                "start": row["start"],
                "end": row["end"],
                "days": _number(row["days"]),
                "locked": "1" if row["locked"] else "",
            }
            for row in chosen["missing"]
        ]
        grid: list[dict[str, str]] = []
        for year in chosen["months"]:
            grid.append({"kind": "year", "text": year["year"], "opacity": "1", "title": year["year"]})
            for cell in year["cells"]:
                grid.append(
                    {
                        "kind": "cell" if cell["total"] else "blank",
                        "text": str(cell["have"]) if cell["total"] else "",
                        "opacity": f"{0.08 + 0.92 * cell['share']:.2f}" if cell["have"] else "0",
                        "title": f"{cell['label']}: {cell['have']} dari {cell['total']} hari",
                    }
                )
        self.cov_grid = grid
        if not chosen["available"]:
            self.cov_note = f"{chosen['label']} tidak ada di pasar ini."
        elif not chosen["days"]:
            self.cov_note = f"{chosen['label']}: belum ada berkas. Dihitung sampai {chosen['until']} (kemarin, UTC)."
        else:
            extra = max(chosen["have_total"], chosen["missing_total"]) > MAX_RANGES
            until = "akhir arsip Binance" if chosen["key"] == "optionGex" else "kemarin, UTC"
            self.cov_note = (
                f"{chosen['label']}: {_number(chosen['days'])} hari ada, {_number(chosen['gaps'])} hari belum, "
                f"dihitung sampai {chosen['until']} ({until})."
                + (f" Daftar rentang dibatasi {MAX_RANGES} yang terbaru." if extra else "")
            )

    @rx.event
    def refresh_coverage(self):
        self._load_coverage()

    @rx.event
    def set_cov_tab(self, value: str):
        self.cov_tab = value

    @rx.event
    def pick_data_type(self, value: str):
        """Klik baris di tabel riwayat: jenis data di Data Downloader ikut berganti."""
        self.data_type = value
        self._load_coverage()

    @rx.event(background=True)
    async def download_gap(self, start_date: str, end_date: str):
        """Tombol Unduh di daftar 'Belum ada': unduh persis rentang itu untuk jenis data terpilih."""
        await _send_download(self, "1m", "daily", start_date, end_date)

    @rx.event(background=True)
    async def download_all(self, data_type: str):
        """Tombol 'Unduh semua': open interest, gamma opsi, atau funding, semua yang terbit di luar holdout.

        Ketiganya hanya ada di futures, jadi saklar Spot dimatikan; jenis data ikut berganti supaya kartu riwayat
        langsung menunjukkan data yang sedang diunduh.
        """
        async with self:
            if self.is_downloading or data_type not in dict(FULL_BUTTONS):
                return
            self.data_type = data_type
            self.isSpot = False
            self._load_coverage()
        await _send_download(self, "1m", "full", "", "")

    # --- FUNGSI TEMBAK API (MONTHLY) ---
    
    @rx.event
    def set_symbol(self, value: str):
        self.symbol = value.strip().upper()
        self._load_coverage()
        yield
        
    @rx.event
    def set_isSpot(self, value:bool):
        self.isSpot = value
        self._load_coverage()
        yield
    
    @rx.event
    def set_data_type(self, value:str):
        self.data_type = value
        self._load_coverage()
        yield
    
    @rx.event
    def set_selected_from_month(self, value:str):
        self.selected_from_month = value
        yield
    
    @rx.event
    def set_selected_to_month(self, value:str):
        self.selected_to_month = value
        yield
        
    @rx.event
    def set_selected_from_month_1d(self, value:str):
        self.selected_from_month_1d = value
        yield

    @rx.event
    def set_selected_to_month_1d(self, value:str):
        self.selected_to_month_1d = value
        yield
        
    @rx.event
    def set_selected_from_date(self, value:str):
        self.selected_from_date = value
        yield
        
    @rx.event
    def set_selected_to_date(self, value:str):
        self.selected_to_date = value
        yield
        

        
    
    @rx.event(background=True)
    async def fetch_monthly_data(self):
        async with self:
            start_date = f"{self.selected_from_month}-01"
            end_date = f"{self.selected_to_month}-01"
        await _send_download(self, "1m", "monthly", start_date, end_date)

    @rx.event(background=True)
    async def fetch_monthly_dataSession(self):
        async with self:
            start_date = f"{self.selected_from_month_1d}-01"
            end_date = f"{self.selected_to_month_1d}-01"
        await _send_download(self, "1d", "monthly", start_date, end_date)

    # --- FUNGSI TEMBAK API (DAILY) ---
    @rx.event(background=True)
    async def fetch_daily_data(self):
        async with self:
            start_date = self.selected_from_date
            end_date = self.selected_to_date
        await _send_download(self, "1m", "daily", start_date, end_date)

    @classmethod
    def get_component(cls, **props):
        return rx.flex(
            cls._downloader_card(),
            cls._coverage_card(),
            spacing="4",
            wrap="wrap",
            align="start",
            width="100%",
            on_mount=cls.refresh_coverage,
        )

    @classmethod
    def _coverage_card(cls):
        """Kartu 'Riwayat unduhan': tanggal mana yang sudah ada dan mana yang belum, per jenis data."""
        head = {"size": "1", "color": "gray", "weight": "bold"}

        def summary_row(row):
            return rx.table.row(
                rx.table.cell(rx.text(row["label"], weight="bold", size="2")),
                rx.table.cell(row["first"]),
                rx.table.cell(row["last"]),
                rx.table.cell(row["days"], justify="end"),
                rx.table.cell(row["gaps"], justify="end"),
                rx.table.cell(rx.cond(row["state"] != "", row["state"], row["share"]), justify="end"),
                rx.table.cell(row["size"], justify="end"),
                on_click=cls.pick_data_type(row["key"]),
                cursor="pointer",
                background=rx.cond(row["key"] == cls.data_type, "rgba(0, 188, 212, 0.14)", "transparent"),
                _hover={"background": "rgba(0, 188, 212, 0.08)"},
            )

        def grid_cell(cell):
            return rx.match(
                cell["kind"],
                ("year", rx.text(cell["text"], size="1", color="gray", weight="bold", width="44px")),
                (
                    "cell",
                    rx.box(
                        rx.box(
                            position="absolute", inset="0", border_radius="4px",
                            background="#00bcd4", opacity=cell["opacity"],
                        ),
                        rx.text(cell["text"], size="1", position="relative", color="white"),
                        title=cell["title"],
                        position="relative", width=_CELL, height="24px",
                        display="flex", align_items="center", justify_content="center",
                        border="1px solid #2b2b43", border_radius="4px",
                    ),
                ),
                rx.box(width=_CELL, height="24px"),
            )

        def range_row(row, missing: bool):
            action = rx.cond(
                row["locked"] == "1",
                rx.text("terkunci (holdout)", size="1", color="gray"),
                rx.button(
                    "Unduh", size="1", variant="soft", color_scheme="cyan", loading=cls.is_downloading,
                    on_click=cls.download_gap(row["start"], row["end"]),
                ),
            ) if missing else rx.fragment()
            return rx.hstack(
                rx.text(row["start"], size="2", width="92px"),
                rx.text("s.d.", size="1", color="gray"),
                rx.text(row["end"], size="2", width="92px"),
                rx.text(row["days"], " hari", size="2", color="gray", width="90px", text_align="right"),
                action,
                align="center", spacing="3",
            )

        months = ("Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des")
        calendar = rx.vstack(
            rx.grid(
                rx.box(width="44px"),
                *[rx.text(name, size="1", color="gray", width=_CELL, text_align="center") for name in months],
                rx.foreach(cls.cov_grid, grid_cell),
                columns="13", spacing="1", align="center", width="fit-content",
                grid_template_columns=f"44px repeat(12, {_CELL})",
            ),
            spacing="2", align_items="start",
        )
        missing = rx.cond(
            cls.cov_missing.length() > 0,
            rx.vstack(rx.foreach(cls.cov_missing, lambda row: range_row(row, True)), spacing="2", align_items="start"),
            rx.text("Tidak ada tanggal yang kosong sampai kemarin.", size="2", color="gray"),
        )
        have = rx.cond(
            cls.cov_have.length() > 0,
            rx.vstack(rx.foreach(cls.cov_have, lambda row: range_row(row, False)), spacing="2", align_items="start"),
            rx.text("Belum ada berkas.", size="2", color="gray"),
        )
        return rx.box(
            rx.vstack(
                rx.hstack(
                    rx.heading("Riwayat unduhan", size="6"),
                    rx.spacer(),
                    rx.button("Segarkan", size="1", variant="soft", color_scheme="cyan", on_click=cls.refresh_coverage),
                    align="center", width="100%",
                ),
                rx.text(COVERAGE_GUIDE, size="1", color="gray", max_width="620px"),
                rx.table.root(
                    rx.table.header(
                        rx.table.row(
                            rx.table.column_header_cell(rx.text("Data", **head)),
                            rx.table.column_header_cell(rx.text("Dari", **head)),
                            rx.table.column_header_cell(rx.text("Sampai", **head)),
                            rx.table.column_header_cell(rx.text("Hari ada", **head), justify="end"),
                            rx.table.column_header_cell(rx.text("Hari belum", **head), justify="end"),
                            rx.table.column_header_cell(rx.text("Terisi", **head), justify="end"),
                            rx.table.column_header_cell(rx.text("Ukuran", **head), justify="end"),
                        )
                    ),
                    rx.table.body(rx.foreach(cls.cov_summary, summary_row)),
                    size="1", variant="surface",
                ),
                rx.text(cls.cov_note, size="2", weight="bold", max_width="620px"),
                rx.tabs.root(
                    rx.tabs.list(
                        rx.tabs.trigger("Kalender", value="calendar"),
                        rx.tabs.trigger("Belum ada", value="missing"),
                        rx.tabs.trigger("Sudah ada", value="have"),
                    ),
                    rx.tabs.content(calendar, value="calendar", padding_top="12px"),
                    rx.tabs.content(missing, value="missing", padding_top="12px", max_height="320px", overflow_y="auto"),
                    rx.tabs.content(have, value="have", padding_top="12px", max_height="320px", overflow_y="auto"),
                    value=cls.cov_tab, on_change=cls.set_cov_tab, width="100%",
                ),
                spacing="3",
                align_items="start",
            ),
            padding="20px",
            border="1px solid #2b2b43",
            border_radius="10px",
            background="#131722",
            width="fit-content",
            max_width="100%",
        )

    @classmethod
    def _downloader_card(cls):
        return rx.box(
            rx.vstack(
                rx.heading("Data Downloader", size="6"),
                
                # --- SYMBOL & MARKET TYPE INPUT ---
                rx.hstack(
                    rx.text("Symbol:", font_weight="bold", width="80px"),
                    rx.input(
                        type="text",
                        default_value=cls.symbol,
                        on_blur=cls.set_symbol,
                        width="150px"
                    ), 
                    
                    # Spacer untuk memisahkan
                    rx.box(width="20px"),
                    
                    # TOGGLE SPOT / FUTURES
                    rx.text("Futures", size="2", color=rx.cond(cls.isSpot, "gray", "white"), font_weight=rx.cond(cls.isSpot, "normal", "bold")),
                    rx.switch(
                        checked=cls.isSpot, 
                        on_change=cls.set_isSpot, 
                        color_scheme="cyan",
                        cursor="pointer"
                    ),
                    rx.text("Spot", size="2", color=rx.cond(cls.isSpot, "white", "gray"), font_weight=rx.cond(cls.isSpot, "bold", "normal")),
                    
                    rx.box(width="20px"),
                    
                    # 💡 FITUR BARU: Dropdown Data Type (Sangat rapi di sebelah Spot/Futures)
                    rx.select(
                        list(DATA_LABELS),
                        value=cls.data_type,
                        on_change=cls.set_data_type,
                        width="140px"
                    ),
                    
                    align="center",
                    margin_bottom="4"
                ),
                 
                # --- KETERANGAN JENIS DATA ---
                rx.text(
                    rx.match(
                        cls.data_type,
                        ("aggTrades", "Transaksi per hari UTC. Satu hari BTCUSDT puluhan MB. Hari yang sudah ada dilewati."),
                        ("openInterest", "Open interest tiap 5 menit, futures saja. Hari yang sudah ada dilewati. Holdout 1 Mei sampai 25 Des 2026 terkunci."),
                        ("optionGex", "Arsip opsi Binance untuk gamma exposure, per hari UTC. Hanya ada 18 Mei sampai 23 Okt 2023 (Binance berhenti menerbitkannya); 8 sampai 18 dan 25 Sep 2023 memang tidak ada. Hari yang sudah ada dilewati."),
                        ("funding", "Funding rate futures. Sebelum holdout dari arsip bulanan Binance (checksum dicek), sesudahnya dari REST publik. Holdout 1 Mei sampai 25 Des 2026 terkunci."),
                        "Candle 1 menit (Monthly dan Daily) dan candle harian (Monthly 1D).",
                    ),
                    size="1", color="gray", max_width="520px",
                ),

                # --- MONTHLY SECTION ---
                rx.hstack(
                    rx.text("Monthly:", font_weight="bold", width="80px"),
                    rx.vstack(
                        rx.text("from", size="1", color="gray"),
                        rx.input(type="month", default_value=cls.selected_from_month, on_blur=cls.set_selected_from_month),
                        spacing="0"
                    ),
                    rx.vstack(
                        rx.text("to", size="1", color="gray"),
                        rx.input(type="month", default_value=cls.selected_to_month, on_blur=cls.set_selected_to_month),
                        spacing="0"
                    ),
                    rx.button("Get Month Data", on_click=cls.fetch_monthly_data, loading=cls.is_downloading, color_scheme="cyan"),
                    align="end", spacing="3",
                ),
                
                # --- MONTHLY 1D SECTION (hanya candle) ---
                rx.cond(cls.data_type == "klines", rx.hstack(
                    rx.text("Monthly 1D:", font_weight="bold", width="80px"),
                    rx.vstack(
                        rx.text("from", size="1", color="gray"),
                        rx.input(type="month", default_value=cls.selected_from_month_1d, on_blur=cls.set_selected_from_month_1d),
                        spacing="0"
                    ),
                    rx.vstack(
                        rx.text("to", size="1", color="gray"),
                        rx.input(type="month", default_value=cls.selected_to_month_1d, on_blur=cls.set_selected_to_month_1d),
                        spacing="0"
                    ),
                    rx.button("Get Month Data", on_click=cls.fetch_monthly_dataSession, loading=cls.is_downloading, color_scheme="cyan"),
                    align="end", spacing="3",
                ), rx.fragment()),
                
                # --- DAILY SECTION ---
                rx.hstack(
                    rx.text("Daily:", font_weight="bold", width="80px"),
                    rx.vstack(
                        rx.text("from", size="1", color="gray"),
                        rx.input(type="date", default_value=cls.selected_from_date, on_blur=cls.set_selected_from_date),
                        spacing="0"
                    ),
                    rx.vstack(
                        rx.text("to", size="1", color="gray"),
                        rx.input(type="date", default_value=cls.selected_to_date, on_blur=cls.set_selected_to_date),
                        spacing="0"
                    ),
                    rx.button("Get Date Data", on_click=cls.fetch_daily_data, loading=cls.is_downloading, color_scheme="blue"),
                    align="end", spacing="3"
                ),
                
                # --- UNDUH SEMUA (open interest, gamma opsi, funding) ---
                rx.hstack(
                    rx.text("Semua:", font_weight="bold", width="80px"),
                    *[
                        rx.button(
                            rx.icon("download", size=14), label,
                            on_click=cls.download_all(key), loading=cls.is_downloading,
                            color_scheme="cyan", variant="soft",
                        )
                        for key, label in FULL_BUTTONS
                    ],
                    align="center", spacing="3", wrap="wrap",
                ),
                rx.text(FULL_GUIDE, size="1", color="gray", max_width="520px"),

                # --- STATUS MESSAGE ---
                rx.text(
                    cls.status_message, 
                    color=rx.match(
                        cls.download_state,
                        ("running", "yellow"),
                        ("warning", "orange"),
                        ("failed", "tomato"),
                        "green",
                    ),
                    max_width="520px",
                    font_weight="bold",
                    margin_top="10px"
                ),
                
                spacing="4",
                align_items="start"
            ),
            padding="20px",
            border="1px solid #2b2b43",
            border_radius="10px",
            background="#131722",
            width="fit-content"
        )