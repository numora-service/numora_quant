"""State sub-tab Simulasi: trade arsip digambar di atas candle, dengan indikator yang dipilih dari daftar.

Sub-tab ini PENAMPIL. Ia tidak menjalankan strategi dan tidak menulis ke test tracker; semua angka berasal dari
`sim_view` (trade arsip + candle store). Tidak ada rumus di sini: state hanya menyimpan pilihan pemilik (catatan,
nomor trade, jumlah candle, indikator terpasang) lalu mengirim hasil `sim_view.build` ke chart.

Alur profil rentang: tombol "Profil rentang" menyalakan alat di chart (`NumoraLive.setTool`). Setelah pemilik
selesai menyeret, chart mengeklik tombol tersembunyi ber-id `<chart>-range-event`; state lalu mengambil rentangnya
(`NumoraLive.takeRange`), menyimpannya sebagai indikator terpasang, dan mengirim ulang chart dengan profil baru.
"""

from __future__ import annotations

import json
from typing import Any

import reflex as rx

from numora_quant._quant_core_calculation._2_strategy import chart_indicators as ci
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import sim_view as sim
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import strategy_view as stv
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_chart_opt import (
    Chart_State,
)

CHART_ID = "numora-sim-chart"
RANGE_EVENT_ID = f"{CHART_ID}-range-event"
RANGE_KEY = "range"
TOOL_RANGE = "range"
WAIT_TRIES = 60  # x 100 ms: menunggu pustaka chart selesai dimuat setelah sub-tab dibuka


def chart_script(payload: dict[str, Any], tool: str = "") -> str:
    """JavaScript yang mengirim data ke chart. Menunggu sebentar bila pustaka chart atau kotaknya belum siap."""
    chart, data = json.dumps(CHART_ID), json.dumps(payload, allow_nan=False)
    return (
        "(async () => {"
        f"  for (let i = 0; i < {WAIT_TRIES}; i++) {{"
        f"    if (window.NumoraLive && window.NumoraLive.setData({chart}, {data}) === 'ok') {{"
        f"      window.NumoraLive.setTool({chart}, {json.dumps(tool)});"
        "      return 'ok';"
        "    }"
        "    await new Promise((done) => setTimeout(done, 100));"
        "  }"
        "  return 'need_full';"
        "})()"
    )


def _whole(text: Any, label: str) -> int:
    """Isian bilangan bulat bebas. Pesan salahnya untuk pemilik."""
    try:
        number = float(str(text).strip().replace(",", "."))
    except ValueError:
        raise sim.SimError(f"{label}: isi dengan bilangan bulat.") from None
    if number != int(number):
        raise sim.SimError(f"{label}: isi dengan bilangan bulat.")
    return int(number)


class Sim_State(rx.State):
    """Pilihan dan teks siap tampil sub-tab Simulasi."""

    Busy: bool = False
    Error: str = ""
    Runs: list[str] = []
    Run: str = ""
    Total: int = 0
    Trade_No: int = 1
    Trade_Text: str = "1"
    Date_Text: str = ""
    Bars_Text: str = str(sim.DEFAULT_BARS)
    Bars_Max: int = sim.MAX_BARS  # batas jumlah candle untuk timeframe yang sedang tampil
    Timeframe_Text: str = ""  # timeframe chart dalam menit (bebas); diisi timeframe yang sedang tampil
    Wheel: bool = True
    Tool: str = ""

    Head: dict[str, str] = {}
    Legend: list[dict[str, str]] = []
    Rows: list[dict[str, str]] = []
    Notes: list[str] = []

    Picker_Open: bool = False
    Search: str = ""
    Listing: list[dict[str, str]] = []

    Edit_Id: str = ""
    Edit: dict[str, str] = {}
    Edit_Fields: list[dict[str, str]] = []
    Edit_Error: str = ""

    _records: list[dict[str, Any]] = []
    _ids: dict[str, str] = {}  # teks pilihan -> nomor catatan
    _strategies: dict[str, str] = {}  # teks pilihan -> nama strategi
    _active: list[dict[str, Any]] = []  # indikator terpasang (`sim_view.new_item`)
    _bars: int = sim.DEFAULT_BARS
    _tf: int = 0  # timeframe chart pilihan pemilik (menit); 0 = ikut timeframe catatan
    _own_tf: int = 0  # timeframe catatan yang sedang tampil
    _window: list[int] = []  # [awal, akhir) ms dari navigator tanggal; kosong = jendela di sekitar trade
    _started: bool = False

    # ------------------------------------------------------------------ bantuan
    def _list(self) -> None:
        """Daftar indikator untuk kotak pilih. Indikator sekali-pasang yang sudah terpasang ditandai."""
        used = {item["key"] for item in self._active}
        rows, group = [], ""
        for row in ci.listing(self.Search):
            taken = ci.get(row["key"]).single and row["key"] in used
            rows.append({**row, "first": "1" if row["group"] != group else "0", "taken": "1" if taken else "0"})
            group = row["group"]
        self.Listing = rows

    def _edit(self, item_id: str) -> None:
        """Buka panel setting untuk indikator `item_id`; tutup bila indikatornya sudah tidak ada."""
        item = next((row for row in self._active if row["id"] == item_id), None)
        if item is None:
            self.Edit_Id, self.Edit, self.Edit_Fields, self.Edit_Error = "", {}, [], ""
            return
        self.Edit_Id = item_id
        self.Edit = {**sim.about(item["key"]), "title": ci.get(item["key"]).label(item["params"])}
        self.Edit_Fields = sim.edit_fields(item)
        self.Edit_Error = ""

    def _empty(self, message: str) -> None:
        self.Error, self.Busy = message, False
        self.Head, self.Legend, self.Rows, self.Notes, self.Total = {}, [], [], [], 0

    def _draw(self):
        """Susun layar dari pilihan sekarang dan kirim ke chart. Pesan salah ditulis ke `Error`; chart lama tetap."""
        self.Busy = False
        run_id = self._ids.get(self.Run)
        if run_id is None:
            self._empty(
                "Belum ada catatan backtest atau walk-forward yang arsip trade-nya tersimpan. Jalankan "
                "`python scripts/run_backtest.py ...` di terminal, lalu tekan Muat ulang."
            )
            return None
        try:
            view = sim.build(
                self._records,
                run_id,
                trade_no=self.Trade_No,
                bars=self._bars,
                active=self._active,
                wheel=self.Wheel,
                window=(self._window[0], self._window[1]) if len(self._window) == 2 else None,
                timeframe=self._tf or None,
            )
            script = chart_script(view["payload"], self.Tool)
        except (sim.SimError, ci.IndicatorError) as exc:
            self.Error = str(exc)
            return None
        except Exception as exc:
            self.Error = f"Chart simulasi tidak bisa disusun ({type(exc).__name__})."
            return None
        self.Error = ""
        self.Total, self.Trade_No = int(view["total"]), int(view["trade_no"])
        self.Trade_Text = str(self.Trade_No)
        self._own_tf, self.Bars_Max = int(view["own_timeframe"]), int(view["bars_limit"])
        self.Timeframe_Text = str(view["timeframe"])
        if not self._window:  # jumlah candle bisa dikecilkan `sim_view` ke batas timeframe itu
            self._bars = int(view["bars"])
            self.Bars_Text = str(self._bars)
        self.Head = dict(view["head"])
        self.Rows = list(view["rows"])
        self.Notes = list(view["notes"])
        self.Legend = [
            {
                "id": str(row["id"]),
                "title": str(row["title"]),
                "detail": str(row["detail"]),
                "color": str(row["color"]),
                "visible": "1" if row["visible"] else "0",
                "settings": "1" if row["settings"] else "0",
            }
            for row in view["legend"]
        ]
        return rx.call_script(script, callback=Sim_State.chart_ack)

    def _goto(self, number: int):
        """Pindah ke trade `number`. Bila chart gagal disusun, nomor kembali ke trade yang sedang tampil."""
        before = (self.Trade_No, list(self._window))
        self.Trade_No, self._window = number, []
        event = self._draw()
        if self.Error:
            self.Trade_No, self._window = before
        return event

    def _read(self) -> bool:
        """Baca catatan pengujian dan daftar arsip yang bisa digambar. False = tracker tidak terbaca."""
        try:
            records = stv.read_records()
            found = sim.sources(records)
        except stv.StrategyViewError as exc:
            self._records, self._ids, self._strategies, self.Runs, self.Run = [], {}, {}, [], ""
            self._empty(str(exc))
            return False
        self._records = records
        self._ids = {row["label"]: row["id"] for row in found}
        self._strategies = {row["label"]: row["strategy"] for row in found}
        self.Runs = list(self._ids)
        if self.Run not in self._ids:
            self.Run = self.Runs[0] if self.Runs else ""
            self.Trade_No, self._started = 1, False
        if not self._started and self.Run:
            self._active = sim.default_active(self._strategies[self.Run])
            self._started = True
        return True

    # ------------------------------------------------------------------ kejadian: buka dan navigasi
    @rx.event
    def open(self):
        """Sub-tab dibuka (kotak chart baru terpasang): baca catatan lalu gambar."""
        readable = self._read()
        self._list()
        return self._draw() if readable else None  # pesan tracker rusak tidak ditimpa

    @rx.event
    def chart_ack(self, result: str = ""):
        """Jawaban chart. 'need_full' = pustaka chart tidak kunjung siap; pemilik diminta menekan Muat ulang."""
        if result == "need_full":
            self.Error = "Chart belum siap menerima data. Tekan tombol Muat ulang di kartu chart."

    @rx.event
    def set_run(self, label: str):
        """Ganti catatan. Garis strategi diganti milik catatan baru; indikator lain dan setting-nya tetap."""
        if label not in self._ids or label == self.Run:
            return None
        self.Run, self.Trade_No, self._window = label, 1, []
        kept = [item for item in self._active if item["key"] not in ("strategy", RANGE_KEY)]
        fresh = [item for item in sim.default_active(self._strategies[label]) if item["key"] == "strategy"]
        self._active = [*fresh, *kept]
        self._edit("")
        self._list()
        return self._draw()

    @rx.event
    def step(self, by: int):
        """Tombol trade sebelumnya (-1) dan berikutnya (+1)."""
        target = self.Trade_No + int(by)
        if self.Total and 1 <= target <= self.Total:
            return self._goto(target)
        return None

    @rx.event
    def set_text(self, name: str, value: str):
        """Isian bebas: nomor trade, tanggal, jumlah candle, timeframe. Baru dipakai saat tombolnya ditekan."""
        if name in ("Trade_Text", "Date_Text", "Bars_Text", "Timeframe_Text"):
            setattr(self, name, value)

    @rx.event
    def go(self):
        """Tombol Tampilkan: pakai nomor trade, jumlah candle, dan timeframe (menit) yang diisi.

        Timeframe kosong = timeframe catatan. Bila chart sedang dibuka dari navigator tanggal dan hanya timeframe
        yang diganti, chart tetap di tanggal itu; selain itu chart kembali ke satu trade.
        """
        try:
            number = _whole(self.Trade_Text, "Nomor trade")
            bars = _whole(self.Bars_Text, "Jumlah candle")
            minutes = _whole(self.Timeframe_Text, "Timeframe (menit)") if self.Timeframe_Text.strip() else 0
        except sim.SimError as exc:
            self.Error = str(exc)
            return None
        if self.Timeframe_Text.strip() and not 1 <= minutes <= sim.MAX_TIMEFRAME:
            self.Error = f"Timeframe diisi bilangan bulat 1 sampai {sim.MAX_TIMEFRAME} menit."
            return None
        minutes = 0 if minutes == self._own_tf else minutes
        before = (self.Trade_No, self._bars, list(self._window), self._tf)
        only_timeframe = minutes != self._tf and number == self.Trade_No and bars == self._bars
        self.Trade_No, self._bars, self._tf = number, bars, minutes
        if not only_timeframe:
            self._window = []
        event = self._draw()
        if self.Error:  # isian ditolak: kembali ke pilihan yang sedang tampil
            self.Trade_No, self._bars, self._window, self._tf = before
        return event

    @rx.event
    async def open_days(self):
        """Navigator tanggal (drawer kaca dari Research): buka chart dari tanggal pertama sampai terakhir yang dipilih.

        Pilihan tanggalnya milik `Chart_State` halaman Research, jadi tanggal yang sama juga terpilih di sana.
        """
        chart = await self.get_state(Chart_State)
        days = list(chart.Selected_Days)
        if not days:  # semua tanggal dilepas: chart yang sedang tampil dibiarkan
            return None
        try:
            window = sim.days_window(days)
        except sim.SimError as exc:
            self.Error = str(exc)
            return None
        before = list(self._window)
        self._window = [int(window[0]), int(window[1])]
        event = self._draw()
        if self.Error:
            self._window = before
        return event

    @rx.event
    def go_date(self):
        """Tombol Cari: lompat ke trade pertama pada atau sesudah tanggal WITA yang diisi."""
        run_id = self._ids.get(self.Run)
        if run_id is None:
            return None
        try:
            number = sim.trade_at(self._records, run_id, self.Date_Text)
        except sim.SimError as exc:
            self.Error = str(exc)
            return None
        return self._goto(number)

    @rx.event
    def pick(self, number: str):
        """Klik baris tabel trade."""
        if number.isdigit() and 1 <= int(number) <= self.Total:
            return self._goto(int(number))
        return None

    @rx.event
    def set_wheel(self, value: bool):
        self.Wheel = bool(value)
        return self._draw()

    # ------------------------------------------------------------------ kejadian: indikator
    @rx.event
    def set_picker(self, value: bool):
        self.Picker_Open = bool(value)
        if value:
            self.Search = ""
            self._list()

    @rx.event
    def set_search(self, value: str):
        self.Search = value
        self._list()

    @rx.event
    def add(self, key: str):
        """Pilih satu indikator dari daftar. Profil rentang tidak langsung dipasang: alat seretnya dinyalakan."""
        self.Picker_Open = False
        if key == RANGE_KEY:
            return self._tool(TOOL_RANGE)
        try:
            item = sim.new_item(key, self._active)
        except ci.IndicatorError as exc:
            self.Error = str(exc)
            return None
        self._active = [*self._active, item]
        self._list()
        if ci.get(key).params:
            self._edit(item["id"])
        return self._draw()

    @rx.event
    def toggle(self, item_id: str):
        """Ikon mata: sembunyikan atau tampilkan lagi tanpa menghapus setting."""
        self._active = [
            {**item, "visible": not item.get("visible", True)} if item["id"] == item_id else item
            for item in self._active
        ]
        return self._draw()

    @rx.event
    def remove(self, item_id: str):
        self._active = [item for item in self._active if item["id"] != item_id]
        if self.Edit_Id == item_id:
            self._edit("")
        self._list()
        return self._draw()

    @rx.event
    def edit(self, item_id: str):
        """Ikon gerigi: buka atau tutup panel setting indikator itu."""
        self._edit("" if self.Edit_Id == item_id else item_id)

    @rx.event
    def close_edit(self):
        self._edit("")

    @rx.event
    def set_field(self, key: str, value: str):
        self.Edit_Fields = [{**row, "value": value} if row["key"] == key else row for row in self.Edit_Fields]

    @rx.event
    def set_switch(self, key: str, value: bool):
        self.Edit_Fields = [
            {**row, "value": "1" if value else "0"} if row["key"] == key else row for row in self.Edit_Fields
        ]

    def _apply(self, values: dict[str, Any]):
        try:
            self._active = sim.with_params(self._active, self.Edit_Id, values)
        except ci.IndicatorError as exc:
            self.Edit_Error = str(exc)
            return None
        self._edit(self.Edit_Id)
        return self._draw()

    @rx.event
    def apply_edit(self):
        """Tombol Terapkan: angka diperiksa dulu; yang di luar batas ditolak dengan pesan."""
        return self._apply({row["key"]: row["value"] for row in self.Edit_Fields})

    @rx.event
    def reset_edit(self):
        """Tombol Bawaan: kembalikan semua angka indikator ini ke nilai bawaan."""
        return self._apply({})

    # ------------------------------------------------------------------ kejadian: profil rentang
    def _tool(self, name: str):
        self.Tool = name
        script = f"window.NumoraLive && window.NumoraLive.setTool({json.dumps(CHART_ID)}, {json.dumps(name)})"
        return rx.call_script(script)

    @rx.event
    def toggle_range(self):
        """Tombol Profil rentang: nyalakan alat seret, atau batalkan bila sedang menyala."""
        return self._tool("" if self.Tool == TOOL_RANGE else TOOL_RANGE)

    @rx.event
    def range_event(self):
        """Chart selesai menyeret (tombol tersembunyi diklik): ambil rentangnya."""
        script = f"(window.NumoraLive ? window.NumoraLive.takeRange({json.dumps(CHART_ID)}) : '')"
        return rx.call_script(script, callback=Sim_State.range_taken)

    @rx.event
    def range_taken(self, text: str = ""):
        """Rentang dari chart (teks JSON, waktu UTC dalam detik). Isinya diperiksa karena datang dari browser."""
        self.Tool = ""
        try:
            data = json.loads(text) if text else {}
        except ValueError:
            data = {}
        if not isinstance(data, dict) or data.get("cancel") or "from" not in data or "to" not in data:
            return self._draw()  # alat dibatalkan: gambar ulang supaya kotak sementara hilang
        try:
            start, end = int(data["from"]) * 1000, int(data["to"]) * 1000
            item_id = data.get("id")
            self._active = sim.place_range(self._active, item_id if isinstance(item_id, str) else None, start, end)
        except (ci.IndicatorError, TypeError, ValueError) as exc:
            event = self._draw()
            self.Error = str(exc) if isinstance(exc, ci.IndicatorError) else "Rentang dari chart tidak terbaca."
            return event
        self._list()
        return self._draw()
