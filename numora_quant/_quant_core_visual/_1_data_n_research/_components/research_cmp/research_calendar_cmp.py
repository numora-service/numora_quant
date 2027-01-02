import reflex as rx
import datetime
import calendar

from typing import Any, List, Dict

# ==========================================
# 1. IMPORT GLOBAL STATE
# ==========================================
from numora_quant._quant_core_calculation._1_data_n_research.io import coin_store
from numora_quant._quant_core_visual._1_data_n_research._research_states import Research_State
from .research_chart_opt import Chart_State 


# ==========================================
# 2. STATE KHUSUS KALENDER (Tanpa rx.Base)
# ==========================================
class CalendarViewState(rx.State):
    coin: str = "BTCUSDT"  # coin aktif (pemilih coin); dibaca ulang tiap halaman Research dibuka
    view_date: datetime.date = datetime.date.today()
    
    view_today: datetime.date = datetime.date.today()
    
    data_day:str    = view_date.day
    data_month:str  = view_date.month
    data_year:str   = view_date.year
    
    months_list: list[str] = [
        "Januari", "Februari", "Maret", "April", "Mei", "Juni", 
        "Juli", "Agustus", "September", "Oktober", "November", "Desember"
    ]
    
   
    
    @rx.var
    def date_str(self) -> str:
        return self.view_date.strftime("%Y-%m-%d")
    
    @rx.event
    def set_view_date(self, date_type:str="day", value:str=1):
        int_val = 1
        new_date = None
        
        # global_state = await self.get_state(Research_State)
        # target_date = global_state.research_date
        try:
            if(date_type == "day"):
                int_val         = int(value)
                new_date        = self.view_date.replace(day=int_val) 
            elif(date_type == "month"):
                int_val         = int(value)
                new_date        = self.view_date.replace(month=int_val) 
               
            elif(date_type == "year"):
                int_val         = int(value)
                new_date        = self.view_date.replace(year=int_val) 
        
                # self.view_date  = new_date
        
            # return  Research_State.set_date(self.date_str)
        except:
            
            if(date_type == "month"):
                int_val         = int(value)
                new_date        = self.view_date.replace(month=int_val, day=1) 
            
        self.view_date  = new_date
            
        return  Research_State.set_date(self.date_str)
            

    

    @rx.event
    def restore_view(self):
        """Saat halaman Research dibuka: pakai lagi bulan yang terakhir dipilih di navigator (termasuk dari Simulasi).

        Navigator belum disentuh = perilaku lama (bulan dari empat minggu lalu). Tanpa ini label navigator dan
        chart bulanannya bisa menunjuk bulan yang berbeda sesudah pindah halaman.
        """
        self.coin = coin_store.active()
        if self.view_date == self.view_today:
            return Research_State.set_date()
        return Research_State.set_date(self.date_str)

    # --- VARIABEL UNTUK HEADER & DROPDOWN ---
    @rx.var
    def current_month_name(self) -> str:
        return self.months_list[self.view_today.month - 1]

    @rx.var
    def current_year_str(self) -> str:
        return str(self.view_today.year)
        
    @rx.var
    def decade_range_str_old(self) -> str:
        start_year = self.view_date.year - (self.view_date.year % 10)
        return f"{start_year - 11} - {start_year}"
    
    @rx.var
    def decade_range_str(self) -> str:
        # start_year = self.view_date.year - (self.view_date.year % 10)
        end_year = self.view_today.year
        return f"{end_year - 7} - {end_year}"

    @rx.var
    def years_list(self) -> list[str]:
        current_year = datetime.date.today().year
        return [str(y) for y in range(current_year - 10, current_year + 1)]
    
    
       

    # --- FUNGSI PEMBENTUK GRID (MENGGUNAKAN DICTIONARY MURNI) ---
    @rx.var
    def day_grid(self) -> list[dict[str, Any]]:
        year = self.view_date.year
        month = self.view_date.month
        cal = calendar.monthcalendar(year, month)
        result = []
        
        for week in cal:
            for day in week:
                if day == 0:
                    # Gunakan string "true"/"false" agar aman di-parsing ke UI Reflex
                    result.append({"label": "", "full_date": "", "is_empty": "true", "points": -1})
                else:
                    full_date_str = datetime.date(year, month, day).strftime("%Y-%m-%d")
                    result.append({"label": str(day), "full_date": full_date_str, "is_empty": "false", "points": int(day - 1)})
        return result

    @rx.var
    def month_grid(self) -> list[dict[str, str]]:
        year = self.view_date.year
        result = []
        
        # Current_Year_Month = datetime.date.today().month
        
        
        
        short_months = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Ags", "Sep", "Okt", "Nov", "Des"]
        
        
        
        # print("Current_Year_Month", short_months)
        
        for i, month_name in enumerate(short_months):
            month_number = i + 1
            full_date_str = datetime.date(year, month_number, 1).strftime("%Y-%m-%d")
            
            if(self.view_today.year == year):
                if(i > datetime.date.today().month - 1):
                    activeStat = False
                else:
                    activeStat = True
                result.append({"label": month_name, "full_date": full_date_str, "active": activeStat})
            else:
                result.append({"label": month_name, "full_date": full_date_str, "active": True})
            
        return result


    @rx.var
    def year_grid_old(self) -> list[dict[str, str]]:
        start_year = self.view_date.year - (self.view_date.year % 10)
        result = []
        for y in range(start_year, start_year + 12):
            full_date_str = datetime.date(y, 1, 1).strftime("%Y-%m-%d")
            result.append({"label": str(y), "full_date": full_date_str})
        return result
    
    @rx.var
    def year_grid(self) -> list[dict[str, str]]:
        end_year = self.view_today.year
        start_year = end_year  - 7
        result = []
        for y in range(start_year, end_year + 1):
            full_date_str = datetime.date(y, 1, 1).strftime("%Y-%m-%d")
            result.append({"label": str(y), "full_date": full_date_str})
        return result 


    # --- LOGIKA NAVIGASI YANG MENYESUAIKAN MODE ---
    @rx.event
    def next_view(self, mode: str):
        year = self.view_today.year
        month = self.view_today.month
        if mode == "day":
            self.view_date = datetime.date(year + 1, 1, 1) if month == 12 else datetime.date(year, month + 1, 1)
        elif mode == "month":
            if(datetime.date.today().year != year):
                self.view_today = datetime.date(year + 1, month, 1)
                
        elif mode == "year":
            self.view_today = datetime.date(year + 7, month, 1)

    @rx.event
    def prev_view(self, mode: str):
        year = self.view_today.year
        month = self.view_today.month
        if mode == "day":
            self.view_date = datetime.date(year - 1, 12, 1) if month == 1 else datetime.date(year, month - 1, 1)
        elif mode == "month":
            self.view_today = datetime.date(year - 1, month, 1)
        elif mode == "year":
            self.view_today = datetime.date(year - 7, month, 1)

    @rx.event
    def set_month_from_dropdown(self, month_name: str):
        month_index = self.months_list.index(month_name) + 1
        self.view_date = datetime.date(self.view_today.year, month_index, 1)

    @rx.event
    def set_year_from_dropdown(self, year_str: str):
        self.view_date = datetime.date(int(year_str), self.view_today.month, 1)

    @rx.var
    def view_symbol(self) -> str:
        return f"{self.coin} - {self.view_date.day} {self.months_list[self.view_date.month - 1]} {self.view_date.year}"
    
    

# ==========================================
# 4A. PRIVATE COMPONENTS: HEADERS
# ==========================================
def _header_day() -> rx.Component:
    return rx.hstack(
        rx.select(
            CalendarViewState.months_list, 
            value=CalendarViewState.current_month_name, 
            on_change=CalendarViewState.set_month_from_dropdown, 
            width="115px", 
            variant="soft", 
            color_scheme="gray"
            
        ),
        # rx.select(CalendarViewState.years_list, value=CalendarViewState.current_year_str, on_change=CalendarViewState.set_year_from_dropdown, width="90px", variant="soft", color_scheme="gray"),
        spacing="2"
    )

def _header_month() -> rx.Component:
    return rx.select(
            CalendarViewState.years_list, 
            value=CalendarViewState.current_year_str, 
            on_change=[
                CalendarViewState.set_year_from_dropdown,
                # Research_State.set_date(item["full_date"])
                ], 
            width="120px", 
            variant="soft", 
            color_scheme="gray",
            z_index="100"
        )

def _header_year() -> rx.Component:
    return rx.text(CalendarViewState.decade_range_str, weight="bold", size="4")


# ==========================================
# 4B. PRIVATE COMPONENTS: BODIES
# ==========================================
def _body_day() -> rx.Component:
    return rx.vstack(
        rx.grid(rx.foreach(["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"], lambda day: rx.center(rx.text(day, size="2", color="gray", weight="bold"))), columns="7", margin_bottom="2", width="100%"),
        rx.grid(
            rx.foreach(
                CalendarViewState.day_grid,
                lambda item: rx.center(
                    rx.button(
                        item["label"],
                        on_click=lambda: CalendarViewState.set_view_date("day", item['label']),
                            # Research_State.set_date(item["full_date"]),
                            
                        
                        # variant=rx.cond(item["full_date"] == Research_State.research_date, "solid", "soft"),
                        variant=rx.cond(item["full_date"] == CalendarViewState.date_str, "solid", "soft"),
                        width="100%", cursor="pointer",
                    ),
                    visibility=rx.cond(item["is_empty"] == "true", "hidden", "visible") 
                )
            ),
            columns="7", 
            spacing="2", 
            width="100%",
          
        ),
        width="100%"
        
    )
    
def _body_day2_point_picker(on_pick: Any = None)-> rx.Component:
    """`on_pick`: kejadian tambahan sesudah pilihan tanggal berubah (dipakai sub-tab Simulasi). None = tanpa tambahan."""
    def picked(index):
        chosen = Chart_State.set_session_selection_date(index)
        return chosen if on_pick is None else [chosen, on_pick]

    return rx.vstack(
            rx.grid(
                rx.foreach(
                    ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"], 
                    lambda day: rx.center(rx.text(day, size="2", color="gray", weight="bold"))
                ), 
                columns="7", 
                margin_bottom="2", 
                width="100%"
            ),
            rx.grid(
                rx.foreach(
                    CalendarViewState.day_grid,
                    lambda item: 
                        rx.text(
                            rx.checkbox(
                                # item["label"],
                                id = f"{item["label"]}",
                                as_child=True,
                                on_change=lambda: picked(item["points"]),
                                
                                # variant=rx.cond(item["full_date"] == Research_State.research_date, "solid", "soft"),
                                # variant=rx.cond(Chart_State.Session_PointIndex.contains(item["points"]), "solid", "soft"),
                                checked=rx.cond(Chart_State.Session_PointIndex.contains(item["points"]), True, False),
                                
                                display="none"
                            ),
                            
                            rx.el.style("""
                                        .label {
                                            background: rgba(0, 150, 95, 0.2);
                                            border-radius: 5px;
                                            padding:5px 0px;
                                            cursor:pointer;
                                            opacity:0.7;
                                            display:grid;
                                            place-items:center;
                                        }
                                        .label:hover {
                                            background: rgba(39, 163, 131, 1);
                                            transition: opacity 0.2s ease-in-out;
                                        
                                        }
                                        .label:has(button[data-state="checked"]) {
                                            background: rgba(39, 163, 131, 1);
                                            color: rgba(255, 255, 255, 1);
                                        }
                                        """), 
                            
                            
                            f"{item["label"]}", 
                            as_             = "label", 
                            html_for        = f"{item["label"]}",
                            
                            size            = "3",
                            weight          = "medium",
                            color_scheme    = "jade",
                            variant         = "soft",
                            class_name      ="label",
                            
                            opacity         = rx.cond(Chart_State.Session_PointIndex.contains(item["points"]), 1, 0.7),
                            visibility      = rx.cond(item["is_empty"] == "true", "hidden", "visible"),
                            
                            on_mouse_enter  = lambda: Chart_State.hover_session_selection_date(item["points"]),
                            on_mouse_leave  = lambda: Chart_State.hover_session_selection_date(-1),
                        ),
                        
                     
                ),
                columns="7", 
                spacing="2", 
                width="100%",
              
            ),
            width="100%"
            
        )

def _body_month() -> rx.Component:
    return rx.grid( 
        rx.foreach(
            CalendarViewState.month_grid,
            lambda item, index: rx.button(
                item["label"],
                on_click=lambda: CalendarViewState.set_view_date("month", index + 1),
                # Research_State.set_date(item["full_date"]), 
                variant=rx.cond(
                    item["full_date"][:7] == Research_State.research_date[:7], "solid", "soft"
                    ),

                width="50px", height="50px", cursor="pointer",
            )
        ),
        columns="4", 
        spacing="3", 
        width="100%",
      
        justify_items="center",
    )

def _body_month2() -> rx.Component:
    return rx.fragment(
        
        _body_year(),
        rx.divider(margin_y="3"),
        rx.grid( 
            rx.foreach(
                CalendarViewState.month_grid,
                lambda item, index: rx.button(
                    index + 1,
                    on_click=lambda: CalendarViewState.set_view_date("month", index + 1),
                    # Research_State.set_date(item["full_date"]), 
                    variant=rx.cond(
                        item["full_date"][:7] == CalendarViewState.date_str[:7], "solid", "soft"
                        ),
                    
                    visibility= rx.cond(
                        item['active'], "visible", "hidden"
                    ),

                    width="100%", 
                    height="100%", 
                    border_radius= "0",
                    cursor="pointer",
                    padding="7px 0",
                    # high_contrast=True,
                    size="3"
                    
                )
            ),
            columns="4", 
            spacing="1", 
            width="100%",
        
            justify_items="center",
        ),
    
        key="_body_month2"
    )

def _comprehensive_date_picker()->rx.components:
    return rx.fragment(
        
        
            _body_month2(),
            _body_day(),
            
        
       
        
        key="comprehensive_date_picker"
    )
    


def _body_year() -> rx.Component:
    return rx.grid(
        rx.foreach(
            CalendarViewState.year_grid,
            lambda item: rx.button(
                item["label"],
                on_click= lambda: [CalendarViewState.set_view_date("year", item['label']),
                    # Research_State.set_date(item["full_date"]),
                   
                    ],
                variant=rx.cond(
                    # item["full_date"][:4] == Research_State.research_date[:4], "solid", "soft"),
                    item["full_date"][:4] == CalendarViewState.date_str[:4], "solid", "soft"),
                
                width="100%", 
                height="50px", 
                cursor="pointer"
                ,
            )
        ),
        columns="4", 
        spacing="3", 
        width="100%",
       
        justify_items="center",
    )

def _headers(mode:str="day") ->rx.Component:
    return rx.fragment(
             
            rx.hstack(
                rx.icon_button(
                        rx.icon("chevron-left"), 
                        on_click=lambda: CalendarViewState.prev_view(mode), 
                        variant="soft", 
                        color_scheme="gray"
                    ),
                
                rx.match(
                    mode,
                    ("day", _header_day()),
                    ("month", _header_month()), 
                    ("year", _header_year()),
                    _header_day() # default
                ),
                
                rx.icon_button(
                    rx.icon("chevron-right"), 
                    on_click=lambda: CalendarViewState.next_view(mode), 
                    variant="soft", 
                    color_scheme="gray"
                ),
                
                justify="between", align_items="center", width="100%"
            ),
            rx.divider(margin_y="3"),
    )


def research_calendar_str():
    return rx.text(CalendarViewState.view_symbol),

# ==========================================
# 5. KOMPONEN UTAMA (REUSABLE)
# ==========================================
def research_calendar(mode: str = "day", include_header:bool=True, on_pick: Any = None, **props):
    """
    Komponen utama kalender. Memilih header dan body berdasarkan mode.
    `on_pick` hanya dipakai mode "point_picker": kejadian tambahan sesudah pilihan tanggal berubah.
    """
    return rx.box(
        rx.vstack(
           
            # --- RENDER HEADER SESUAI MODE ---
            rx.cond(
                include_header, 
                 _headers(mode=mode),
                 rx.fragment(key="header_cmp_cond")
            ),
           
            
            # --- RENDER BODY SESUAI MODE ---
            rx.match(
                mode,
                ("day", _body_day()),
                ("month", _body_month2()),
                ("year", _body_year()),
                ("point_picker", _body_day2_point_picker(on_pick)),
                _body_day() # default
            ),
            
            width="100%"
        ),
        
        
        
        width="360px",
        height="100%",
        # padding="20px",
        # background=rx.color("gray", 2),
        border_radius="6px",
        **props 
    )
    
    
