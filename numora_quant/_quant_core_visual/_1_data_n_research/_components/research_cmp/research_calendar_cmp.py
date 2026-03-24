import reflex as rx
import datetime
import calendar

# ==========================================
# 1. IMPORT GLOBAL STATE
# ==========================================
from numora_quant._quant_core_visual._1_data_n_research._research_states import Research_State


# ==========================================
# 2. STRUKTUR DATA PEMBANTU
# ==========================================
class CalendarDay(rx.Base):
    label: str      
    full_date: str  
    is_empty: bool  


# ==========================================
# 3. STATE KHUSUS TAMPILAN KALENDER (DENGAN DROPDOWN)
# ==========================================
class CalendarViewState(rx.State):
    view_date: datetime.date = datetime.date.today()

    # Daftar nama bulan untuk Dropdown UI
    months_list: list[str] = [
        "Januari", "Februari", "Maret", "April", "Mei", "Juni", 
        "Juli", "Agustus", "September", "Oktober", "November", "Desember"
    ]

    # Dinamis membuat rentang tahun (Contoh: 10 tahun ke belakang, 5 tahun ke depan)
    @rx.var
    def years_list(self) -> list[str]:
        current_year = datetime.date.today().year
        return [str(y) for y in range(current_year - 10, current_year + 5)]

    # Mengambil value untuk ditampilkan di Dropdown saat ini
    @rx.var
    def current_month_name(self) -> str:
        return self.months_list[self.view_date.month - 1]

    @rx.var
    def current_year_str(self) -> str:
        return str(self.view_date.year)

    # --- LOGIKA PENANGKAP PERUBAHAN DROPDOWN ---
    @rx.event
    def set_month_from_dropdown(self, month_name: str):
        # Cari angka bulan (1-12) berdasarkan namanya dari list
        month_index = self.months_list.index(month_name) + 1
        self.view_date = datetime.date(self.view_date.year, month_index, 1)

    @rx.event
    def set_year_from_dropdown(self, year_str: str):
        year_number = int(year_str)
        self.view_date = datetime.date(year_number, self.view_date.month, 1)

    # --- LOGIKA MESIN KALENDER & TOMBOL NEXT/PREV ---
    @rx.var
    def flat_calendar(self) -> list[CalendarDay]:
        year = self.view_date.year
        month = self.view_date.month
        cal = calendar.monthcalendar(year, month)
        
        result = []
        for week in cal:
            for day in week:
                if day == 0:
                    result.append(CalendarDay(label="", full_date="", is_empty=True))
                else:
                    # Format "YYYY-MM-DD" tetap aman untuk dioper ke Research_State
                    full_date_str = datetime.date(year, month, day).strftime("%Y-%m-%d")
                    result.append(CalendarDay(label=str(day), full_date=full_date_str, is_empty=False))
        return result

    @rx.event
    def next_month(self):
        year = self.view_date.year
        month = self.view_date.month
        if month == 12:
            self.view_date = datetime.date(year + 1, 1, 1)
        else:
            self.view_date = datetime.date(year, month + 1, 1)

    @rx.event
    def prev_month(self):
        year = self.view_date.year
        month = self.view_date.month
        if month == 1:
            self.view_date = datetime.date(year - 1, 12, 1)
        else:
            self.view_date = datetime.date(year, month - 1, 1)


# ==========================================
# 4. FUNGSI KOMPONEN UI KALENDER
# ==========================================
def research_calendar(**props):
    return rx.box(
        
        # --- HEADER (Tombol Navigasi & Dropdown Pilihan) ---
        rx.hstack(
            rx.icon_button(rx.icon("chevron-left"), on_click=CalendarViewState.prev_month, variant="soft", color_scheme="gray"),
            
            # Area Dropdown Bulan & Tahun
            rx.hstack(
                rx.select(
                    CalendarViewState.months_list,
                    value=CalendarViewState.current_month_name,
                    on_change=CalendarViewState.set_month_from_dropdown,
                    width="120px", # Lebar disesuaikan agar tulisan "September" muat
                    variant="soft",
                    color_scheme="gray"
                ),
                rx.select(
                    CalendarViewState.years_list,
                    value=CalendarViewState.current_year_str,
                    on_change=CalendarViewState.set_year_from_dropdown,
                    width="90px",
                    variant="soft",
                    color_scheme="gray"
                ),
                spacing="2"
            ),
            
            rx.icon_button(rx.icon("chevron-right"), on_click=CalendarViewState.next_month, variant="soft", color_scheme="gray"),
            justify="between",
            align_items="center",
            margin_bottom="4"
        ),
        
        # --- NAMA HARI ---
        rx.grid(
            rx.foreach(
                ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"],
                lambda day: rx.center(rx.text(day, size="2", color="gray", weight="bold"))
            ),
            columns="7",
            margin_bottom="2"
        ),
        
        # --- KOTAK TANGGAL ---
        rx.grid(
            rx.foreach(
                CalendarViewState.flat_calendar,
                lambda item: rx.center(
                    rx.button(
                        item.label,
                        on_click=Research_State.set_date(item.full_date),
                        variant=rx.cond(item.full_date == Research_State.research_date, "solid", "ghost"),
                        # color_scheme=rx.cond(item.full_date == Research_State.research_date, "cyan", "gray"),
                        width="100%",
                        cursor="pointer",
                    ),
                    visibility=rx.cond(item.is_empty, "hidden", "visible") 
                )
            ),
            columns="7",
            gap="2",
            spacing="4",
            height="250px"
        ),

        width="360px", # Sedikit diperlebar agar dropdown muat bernapas
        padding="20px",
        spacing="2",
        background=rx.color("gray", 2),
        # border_radius="lg",
        **props 
    )