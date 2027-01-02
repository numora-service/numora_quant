"""State sub-tab Simulasi: trade arsip digambar di atas candle, dengan indikator yang dipilih dari daftar.

Sub-tab ini PENAMPIL. Ia tidak menjalankan strategi dan tidak menulis ke test tracker; semua angka berasal dari
`sim_view` (trade arsip + candle store). Tidak ada rumus di sini: state hanya menyimpan pilihan pemilik (catatan,
nomor trade, jumlah candle, indikator terpasang) lalu mengirim hasil `sim_view.build` ke chart.

Panel Setting (dock kaca, tata letak panel setting tab Research) mengatur profil session: Footprint, TPO, Volume
Profile, Volume Delta, ditambah CVD. Seperti di Research, setting profil disimpan di browser (tombol Simpan atau
Simpan otomatis). Indikator lain (EMA, RSI, skrip, CVD, ...) disimpan sebagai setting BERNAMA lewat `sim_presets`.

Alur profil rentang: tombol "Profil rentang" menyalakan alat di chart (`NumoraLive.setTool`). Setelah pemilik
selesai menyeret, chart mengeklik tombol tersembunyi ber-id `<chart>-range-event`; state lalu mengambil rentangnya
(`NumoraLive.takeRange`), menyimpannya sebagai indikator terpasang, dan mengirim ulang chart dengan profil baru.
"""

from __future__ import annotations

import json
from typing import Any

import reflex as rx

from numora_quant._quant_core_calculation._1_data_n_research.io import coin_store
from numora_quant._quant_core_calculation._2_strategy import chart_indicators as ci
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import sim_presets as presets
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import sim_view as sim
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import strategy_view as stv
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_chart_opt import (
    Chart_State,
    drill_block_minutes,
    drill_blocks,
    remap_blocks,
)

CHART_ID = "numora-sim-chart"
HOUR_CHART_ID = "numora-sim-hour-chart"  # panel per jam: satu session dari navigator tanggal
MINUTE_CHART_ID = "numora-sim-minute-chart"  # panel per menit: blok terpilih dari session itu
DRILL_HOUR_TF = 60  # bawaan panel per jam (menit), sama dengan `Hr_TF_Min` tab Research
DRILL_MINUTE_TF = 1  # bawaan panel per menit, sama dengan `Mn_TF_Min` tab Research
RANGE_EVENT_ID = f"{CHART_ID}-range-event"
RANGE_KEY = "range"
SESSION_KEY = "session"
CVD_KEY = "cvd"
# Lencana di samping tombol Setting: (teks, saklar profil session yang menyalakannya).
BADGES = (
    ("Footprint", ("fp_segment", "fp_session")),
    ("TPO", ("tpo",)),
    ("VP", ("vp",)),
    ("Delta", ("delta",)),
)
TOOL_RANGE = "range"
WAIT_TRIES = 60  # x 100 ms: menunggu pustaka chart selesai dimuat setelah sub-tab dibuka


def chart_script(payload: dict[str, Any], tool: str = "", chart_id: str = CHART_ID) -> str:
    """JavaScript yang mengirim data ke chart. Menunggu sebentar bila pustaka chart atau kotaknya belum siap."""
    chart, data = json.dumps(chart_id), json.dumps(payload, allow_nan=False)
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


MODE_TEST = "Pengujian"
MODE_FREE = "Bebas"
MODES = [MODE_FREE, MODE_TEST]


class Sim_State(rx.State):
    """Pilihan dan teks siap tampil sub-tab Simulasi."""

    Busy: bool = False
    Mode: str = MODE_TEST  # "Pengujian" = trade arsip satu catatan; "Bebas" = candle saja, tanggal bebas
    Free: bool = False
    Ready: bool = False  # chart sudah pernah tergambar di mode yang sedang dipilih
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
    Legend_Open: bool = True  # daftar indikator di kiri atas chart bisa dilipat agar chart lega
    Rows: list[dict[str, str]] = []
    Notes: list[str] = []

    Picker_Open: bool = False
    Search: str = ""
    Listing: list[dict[str, str]] = []

    Edit_Id: str = ""
    Edit: dict[str, str] = {}
    Edit_Fields: list[dict[str, str]] = []
    Edit_Error: str = ""

    # Panel Setting (dock): angka profil session sebagai teks (saklar "1" atau "0"), CVD, dan setting bernama.
    Dock_Open: bool = False
    Profile: dict[str, str] = {}
    Profile_Rev: int = 0  # dinaikkan saat sebuah angka ditolak, supaya kotak isiannya kembali ke nilai yang berlaku
    Profile_Error: str = ""
    Profile_Notice: str = ""
    Badges: list[str] = []
    Cvd_On: bool = False
    Cvd_Reset: bool = True
    Saved_Profile: str = rx.LocalStorage("", name="numora_sim_profile_v1")
    Auto_Save: str = rx.LocalStorage("False", name="numora_sim_profile_autosave")
    Sets: list[str] = []
    Set_Name: str = ""
    Set_Error: str = ""
    Set_Notice: str = ""

    # Panel per jam dan per menit (seperti `Drill_Charts` tab Research, tetapi chartnya lightweight).
    Drill_Day: str = ""  # tanggal session yang sedang dibuka; kosong = belum ada session dipilih
    Hour_TF_Text: str = str(DRILL_HOUR_TF)
    Minute_TF_Text: str = str(DRILL_MINUTE_TF)
    Blocks: list[int] = []  # nomor blok terpilih untuk panel per menit (boleh banyak, boleh tidak berurutan)
    Block_Buttons: list[dict[str, str]] = []
    Block_Label: str = "Jam:"
    Hour_Error: str = ""
    Minute_Error: str = ""
    Hour_Notes: list[str] = []
    Minute_Notes: list[str] = []

    _records: list[dict[str, Any]] = []
    _drill_day: int = 0  # awal session (ms); 0 = belum ada
    _trade_day: int = 0  # awal session yang memuat trade yang sedang tampil
    _hr_tf: int = DRILL_HOUR_TF
    _mn_tf: int = DRILL_MINUTE_TF
    _hour_sig: str = ""  # sidik pilihan yang terakhir digambar; sama = panel tidak dihitung ulang
    _minute_sig: str = ""
    _ids: dict[str, str] = {}  # teks pilihan -> nomor catatan
    _strategies: dict[str, str] = {}  # teks pilihan -> nama strategi
    _active: list[dict[str, Any]] = []  # indikator terpasang (`sim_view.new_item`)
    _bars: int = sim.DEFAULT_BARS
    _tf: int = 0  # timeframe chart pilihan pemilik (menit); 0 = ikut timeframe catatan
    _own_tf: int = 0  # timeframe catatan yang sedang tampil
    _window: list[int] = []  # [awal, akhir) ms dari navigator tanggal; kosong = jendela di sekitar trade
    _parked: list[Any] = [0, [], sim.DEFAULT_BARS]  # timeframe, jendela, jumlah candle mode yang sedang tidak tampil
    _view: list[int] = []  # [awal, akhir) ms layar yang sedang tampil (dipakai panah geser chart bebas)
    _started: bool = False
    _coin: str = ""  # coin aktif saat terakhir digambar; berubah = jendela chart Bebas kembali ke data terbaru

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

    def _item(self, key: str) -> dict[str, Any] | None:
        """Indikator terpasang pertama dengan kunci `key`."""
        return next((item for item in self._active if item["key"] == key), None)

    def _sync_dock(self) -> None:
        """Isi panel Setting dari indikator terpasang, supaya panel dan chart selalu menunjukkan hal yang sama."""
        session = self._item(SESSION_KEY)
        params = session["params"] if session is not None else ci.get(SESSION_KEY).defaults()
        self.Profile = {row["key"]: row["value"] for row in sim.edit_fields({"key": SESSION_KEY, "params": params})}
        shown = session is not None and bool(session.get("visible", True))
        badges = [text for text, names in BADGES if shown and any(self.Profile.get(name) == "1" for name in names)]
        cvd = self._item(CVD_KEY)
        self.Cvd_On = cvd is not None and bool(cvd.get("visible", True))
        self.Cvd_Reset = bool(cvd["params"].get("reset", True)) if cvd is not None else True
        self.Badges = [*badges, "CVD"] if self.Cvd_On else badges

    def _load_profile(self) -> None:
        """Pakai setting profil yang tersimpan di browser (bila ada dan masih sah) untuk profil session."""
        session = self._item(SESSION_KEY)
        if session is None or not self.Saved_Profile:
            return
        try:
            data = json.loads(self.Saved_Profile)
            params = ci.get(SESSION_KEY).clean(data if isinstance(data, dict) else {})
        except (ValueError, ci.IndicatorError):
            return  # simpanan lama yang tidak lagi sah diabaikan; bawaan dipakai
        self._active = [{**item, "params": params} if item["id"] == session["id"] else item for item in self._active]

    def _empty(self, message: str) -> None:
        self.Error, self.Busy, self.Ready = message, False, False
        self.Head, self.Legend, self.Rows, self.Notes, self.Total = {}, [], [], [], 0

    def _run_id(self) -> str | None:
        """Nomor catatan yang digambar; chart bebas memakai tanda `sim.FREE_ID` (tanpa catatan)."""
        return sim.FREE_ID if self.Free else self._ids.get(self.Run)

    def _draw(self):
        """Gambar chart utama lalu panel per jam dan per menit (bila ada session yang dibuka)."""
        main = self._draw_main()
        return [event for event in (main, *self._draw_drill()) if event is not None] or None

    def _sync_blocks(self) -> None:
        """Tombol blok mengikuti timeframe panel per jam dan pilihan sekarang."""
        size = drill_block_minutes(self._hr_tf)
        self.Block_Label = "Jam:" if size == 60 else f"Blok {size} menit:"
        self.Block_Buttons = [
            {"i": str(row["i"]), "title": str(row["title"]), "on": "1" if row["i"] in self.Blocks else "0"}
            for row in drill_blocks(self._hr_tf)
        ]

    def _drill_view(self, chart_id: str, run_id: str, active: list[dict[str, Any]], minutes: int, spans: list):
        """Satu panel: `(kejadian kirim ke chart atau None, pesan salah, keterangan)`."""
        try:
            view = sim.build(
                self._records, run_id, active=active, wheel=self.Wheel, timeframe=minutes, spans=spans
            )  # fmt: skip
            script = chart_script(view["payload"], "", chart_id)
        except (sim.SimError, ci.IndicatorError) as exc:
            return None, str(exc), []
        except Exception as exc:
            return None, f"Panel tidak bisa disusun ({type(exc).__name__}).", []
        notes = [f"{view['head']['window']} · {view['head']['candles']} candle {minutes} menit"]
        notes += [f"{row['title']}: {row['detail']}" for row in view["legend"] if row["visible"] and row["detail"]]
        return rx.call_script(script), "", [*notes, *view["notes"]]

    def _draw_drill(self) -> list:
        """Kirim panel per jam dan per menit. Panel yang pilihannya tidak berubah tidak dihitung ulang."""
        self._sync_blocks()
        run_id = self._run_id()
        if run_id is None or not self._drill_day:
            return []
        # Rentang seretan milik chart utama. Garis strategi juga tidak ikut: letaknya bisa jauh dari harga session
        # itu, sehingga candle panel menjadi gepeng; garis itu tetap ada di chart utama.
        active = [item for item in self._active if item["key"] not in (RANGE_KEY, "strategy")]
        base = [run_id, self._drill_day, active, self.Wheel]
        events: list = []
        sig = json.dumps([*base, self._hr_tf], sort_keys=True, default=str)
        if sig != self._hour_sig:
            spans = sim.block_spans(self._drill_day, 1440)
            event, self.Hour_Error, self.Hour_Notes = self._drill_view(
                HOUR_CHART_ID, run_id, active, self._hr_tf, spans
            )
            self._hour_sig = sig if event is not None else ""
            events.append(event)
        sig = json.dumps([*base, self._hr_tf, self._mn_tf, self.Blocks], sort_keys=True, default=str)
        if not self.Blocks:
            self.Minute_Error, self.Minute_Notes, self._minute_sig = "", [], ""
        elif sig != self._minute_sig:
            spans = sim.block_spans(self._drill_day, drill_block_minutes(self._hr_tf), self.Blocks)
            event, self.Minute_Error, self.Minute_Notes = self._drill_view(
                MINUTE_CHART_ID, run_id, active, self._mn_tf, spans
            )
            self._minute_sig = sig if event is not None else ""
            events.append(event)
        return events

    def _open_drill(self, day_ms: int) -> None:
        """Buka session `day_ms` di panel per jam. Pilihan blok dikosongkan (seperti di tab Research)."""
        if day_ms != self._drill_day:
            self.Blocks = []
        self._drill_day = int(day_ms)
        self.Drill_Day = sim.day_text(day_ms)

    def _draw_main(self):
        """Susun layar dari pilihan sekarang dan kirim ke chart. Pesan salah ditulis ke `Error`; chart lama tetap."""
        self.Busy = False
        self._sync_dock()
        run_id = self._run_id()
        if run_id is None:
            self._empty(
                "Belum ada catatan backtest atau walk-forward yang arsip trade-nya tersimpan. Jalankan "
                "`python scripts/run_backtest.py ...` di terminal, lalu tekan Muat ulang. Chart Bebas tetap bisa "
                "dipakai tanpa catatan."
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
        self.Error, self.Ready = "", True
        self._view = [int(view["start_ms"]), int(view["end_ms"]) + int(view["tf_ms"])]
        self.Total, self.Trade_No = int(view["total"]), int(view["trade_no"])
        self.Trade_Text = str(self.Trade_No)
        self._own_tf, self.Bars_Max = int(view["own_timeframe"]), int(view["bars_limit"])
        self._trade_day = int(view["trade_day_ms"])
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
                "problem": "1" if row["problem"] else "0",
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
        self._start()
        return True

    def _start(self) -> None:
        """Pasang indikator bawaan sekali saja. Chart bebas tidak memasang garis strategi."""
        if self._started or not (self.Run or self.Free):
            return
        active = sim.default_active(self._strategies.get(self.Run, ""))
        self._active = [item for item in active if not (self.Free and item["key"] == "strategy")]
        self._load_profile()
        self._started = True

    def _move(self, window: list[int]):
        """Chart bebas: buka jendela `window`. Bila ditolak, layar yang sedang tampil dibiarkan."""
        before = list(self._window)
        self._window = window
        event = self._draw()
        if self.Error:
            self._window = before
        return event

    # ------------------------------------------------------------------ kejadian: buka dan navigasi
    @rx.event
    def open(self):
        """Sub-tab dibuka (kotak chart baru terpasang): baca catatan lalu gambar."""
        readable = self._read()
        self._hour_sig, self._minute_sig = "", ""  # kotak chart baru terpasang: panel digambar ulang
        coin = coin_store.active()
        if coin != self._coin:  # coin diganti lewat pemilih coin: tanggal chart Bebas coin lama belum tentu ada
            if self._coin:
                if self.Free:
                    self._window = []
                else:
                    self._parked = [self._parked[0], [], self._parked[2]]
                self._drill_day, self.Drill_Day, self.Blocks = 0, "", []
            self._coin = coin
        self._list()
        try:
            self.Sets, self.Set_Error = presets.names(), ""
        except presets.PresetError as exc:
            self.Sets, self.Set_Error = [], str(exc)
        if not readable and self.Free:  # chart bebas tidak membutuhkan tracker
            self._start()
            return self._draw()
        return self._draw() if readable else None  # pesan tracker rusak tidak ditimpa

    @rx.event
    def set_mode(self, value: str | list[str]):
        """Saklar Bebas | Pengujian. Indikator dan setting-nya dibawa; garis strategi hanya ada di mode Pengujian.

        Timeframe, jumlah candle, dan tanggal tiap mode diingat sendiri-sendiri, jadi kembali ke mode sebelumnya
        membuka layar yang sama.
        """
        if not isinstance(value, str) or value not in MODES or value == self.Mode:
            return None
        self.Mode, self.Free = value, value == MODE_FREE
        parked = [self._tf, list(self._window), self._bars]
        self._tf, self._window, self._bars = int(self._parked[0]), list(self._parked[1]), int(self._parked[2])
        self._parked = parked
        self.Bars_Text = str(self._bars)
        kept = [item for item in self._active if item["key"] not in ("strategy", RANGE_KEY)]
        fresh: list[dict[str, Any]] = []
        if not self.Free and self.Run:
            fresh = [item for item in sim.default_active(self._strategies[self.Run]) if item["key"] == "strategy"]
        self._active = [*fresh, *kept]
        self._start()
        self._drill_day, self.Drill_Day, self.Blocks = 0, "", []
        self._hour_sig, self._minute_sig = "", ""
        self.Hour_Error, self.Minute_Error, self.Hour_Notes, self.Minute_Notes = "", "", [], []
        self.Ready, self.Tool = False, ""
        self._edit("")
        self._list()
        return self._draw()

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
        """Tombol trade sebelumnya (-1) dan berikutnya (+1). Di chart bebas: geser satu layar ke kiri atau kanan."""
        if self.Free:
            if len(self._view) != 2:
                return None
            tf_ms = (self._tf or sim.FREE_TIMEFRAME) * 60_000
            width = max((self._view[1] - self._view[0]) // tf_ms, 1)  # geser selebar layar yang sedang tampil
            return self._move(list(sim.free_shift(self._view[0], self._view[1], width, tf_ms, int(by))))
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
            number = 1 if self.Free else _whole(self.Trade_Text, "Nomor trade")
            bars = _whole(self.Bars_Text, "Jumlah candle")
            minutes = _whole(self.Timeframe_Text, "Timeframe (menit)") if self.Timeframe_Text.strip() else 0
        except sim.SimError as exc:
            self.Error = str(exc)
            return None
        if self.Timeframe_Text.strip() and not 1 <= minutes <= sim.MAX_TIMEFRAME:
            self.Error = f"Timeframe diisi bilangan bulat 1 sampai {sim.MAX_TIMEFRAME} menit."
            return None
        if self.Free:
            # Tepi kanan layar dijaga; jumlah candle dan timeframe baru dihitung mundur dari situ. Jendela kosong
            # (candle terbaru) tetap candle terbaru.
            kept = (self._bars, list(self._window), self._tf)
            self._bars, self._tf = bars, minutes
            if self._window and len(self._view) == 2:
                edge = self._view[1]
                self._window = [edge - bars * (minutes or sim.FREE_TIMEFRAME) * 60_000, edge]
            event = self._draw()
            if self.Error:
                self._bars, self._window, self._tf = kept
            return event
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
        main = self._draw_main()
        if self.Error:  # tanggal ditolak: chart dan panel yang sedang tampil dibiarkan
            self._window = before
            return None
        # Panel per jam dan per menit memakai tanggal PERTAMA yang diklik, sama dengan chart drill tab Research.
        self._open_drill(sim.days_window(days[:1])[0])
        return [event for event in (main, *self._draw_drill()) if event is not None] or None

    # ------------------------------------------------------------------ kejadian: panel per jam dan per menit
    @rx.event
    def drill_trade(self):
        """Tombol "Session trade ini": buka session yang memuat trade yang sedang tampil."""
        if not self._trade_day:
            return None
        self._open_drill(self._trade_day)
        return self._draw_drill() or None

    @rx.event
    def close_drill(self):
        """Tutup panel per jam dan per menit."""
        self._drill_day, self.Drill_Day, self.Blocks = 0, "", []
        self._hour_sig, self._minute_sig = "", ""
        self.Hour_Error, self.Minute_Error, self.Hour_Notes, self.Minute_Notes = "", "", [], []

    @rx.event
    def set_drill_tf(self, name: str, value: str):
        """Timeframe panel per jam (`hour`) atau per menit (`minute`), bebas 1 sampai 1440 menit.

        Diisi di kartu Umum panel Setting dan diterapkan saat kotaknya ditinggalkan. Bila timeframe per jam
        berubah, ukuran blok ikut berubah; pilihan blok dipindahkan ke ukuran baru tanpa mengubah rentang waktunya
        (`remap_blocks`).
        """
        label = "Timeframe panel per jam" if name == "hour" else "Timeframe panel per menit"
        try:
            minutes = _whole(value, label)
            if not 1 <= minutes <= sim.MAX_TIMEFRAME:
                raise sim.SimError(f"{label}: isi 1 sampai {sim.MAX_TIMEFRAME} menit.")
        except sim.SimError as exc:
            self.Profile_Error, self.Profile_Rev = str(exc), self.Profile_Rev + 1
            return None
        self.Profile_Error = ""
        if name == "hour":
            if minutes != self._hr_tf and self.Blocks:
                self.Blocks = remap_blocks(self.Blocks, self._hr_tf, minutes)
            self._hr_tf, self.Hour_TF_Text = minutes, str(minutes)
        else:
            self._mn_tf, self.Minute_TF_Text = minutes, str(minutes)
        return self._draw_drill() or None

    @rx.event
    def toggle_block(self, number: str):
        """Klik nomor blok: masuk atau keluar dari pilihan panel per menit."""
        if not number.isdigit() or int(number) >= len(drill_blocks(self._hr_tf)):
            return None
        block = int(number)
        self.Blocks = sorted(set(self.Blocks) ^ {block})
        return self._draw_drill() or None

    @rx.event
    def all_blocks(self):
        self.Blocks = list(range(len(drill_blocks(self._hr_tf))))
        return self._draw_drill() or None

    @rx.event
    def clear_blocks(self):
        self.Blocks = []
        return self._draw_drill() or None

    @rx.event
    def go_date(self):
        """Tombol Cari: lompat ke trade pertama pada atau sesudah tanggal WITA yang diisi.

        Di chart bebas: layar dimulai dari tanggal itu.
        """
        run_id = self._run_id()
        if run_id is None:
            return None
        if self.Free:
            try:
                start = sim.date_ms(self.Date_Text)
            except sim.SimError as exc:
                self.Error = str(exc)
                return None
            return self._move([start, start + self._bars * (self._tf or sim.FREE_TIMEFRAME) * 60_000])
        try:
            number = sim.trade_at(self._records, run_id, self.Date_Text)
        except sim.SimError as exc:
            self.Error = str(exc)
            return None
        return self._goto(number)

    @rx.event
    def pick(self, number: str):
        """Klik baris tabel trade."""
        if not self.Free and number.isdigit() and 1 <= int(number) <= self.Total:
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
    def toggle_legend(self):
        """Panah di bawah legenda: lipat atau buka daftar indikator. Chart dan setting tidak berubah."""
        self.Legend_Open = not self.Legend_Open

    @rx.event
    def remove(self, item_id: str):
        self._active = [item for item in self._active if item["id"] != item_id]
        if self.Edit_Id == item_id:
            self._edit("")
        self._list()
        return self._draw()

    @rx.event
    def edit(self, item_id: str):
        """Ikon gerigi: buka atau tutup panel setting indikator itu. Profil session memakai panel Setting (dock)."""
        item = next((row for row in self._active if row["id"] == item_id), None)
        if item is not None and item["key"] == SESSION_KEY:
            self._edit("")
            self.Dock_Open, self.Profile_Error, self.Profile_Notice = True, "", ""
            return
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

    # ------------------------------------------------------------------ kejadian: panel Setting (dock)
    @rx.event
    def toggle_dock(self):
        """Tombol Setting: buka atau tutup dock. Panel setting mengambang ditutup supaya tidak bertumpuk."""
        self.Dock_Open = not self.Dock_Open
        self.Profile_Error, self.Profile_Notice, self.Set_Error, self.Set_Notice = "", "", "", ""
        if self.Dock_Open:
            self._edit("")
            self._sync_dock()

    def _set_profile(self, key: str, value: Any):
        """Ganti satu angka profil session lalu gambar ulang. Profil yang terhapus atau tersembunyi dipasang lagi."""
        session = self._item(SESSION_KEY)
        current = session["params"] if session is not None else ci.get(SESSION_KEY).defaults()
        try:
            params = ci.get(SESSION_KEY).clean({**current, key: value})
            if session is None:
                self._active = [*self._active, sim.new_item(SESSION_KEY, self._active, params)]
            else:
                self._active = [
                    {**item, "params": params, "visible": True} if item["id"] == session["id"] else item
                    for item in self._active
                ]
        except ci.IndicatorError as exc:
            self.Profile_Error, self.Profile_Notice = str(exc), ""
            self.Profile_Rev += 1
            return None
        self.Profile_Error, self.Profile_Notice = "", ""
        if self.Auto_Save == "True":
            self.Saved_Profile = json.dumps(params)
        self._list()
        return self._draw()

    @rx.event
    def set_profile_switch(self, key: str, value: bool):
        """Saklar di dock (Show Segment, Show Session, garis level)."""
        return self._set_profile(key, bool(value))

    @rx.event
    def set_profile_choice(self, key: str, value: str):
        """Pilihan dua keadaan di dock (gaya footprint Statis atau Dinamis, profil Menyatu atau Berjarak)."""
        labels = ci.SESSION_CHOICES.get(key)
        if labels is None or value not in labels:
            return None
        return self._set_profile(key, value == labels[1])

    @rx.event
    def set_profile_number(self, key: str, value: str):
        """Angka di dock, diterapkan saat kotaknya ditinggalkan. Yang di luar batas ditolak dengan pesan."""
        if str(value).strip() == self.Profile.get(key, "") and self._item(SESSION_KEY) is not None:
            return None  # tidak berubah: chart tidak perlu disusun ulang
        return self._set_profile(key, str(value))

    @rx.event
    def save_profile(self):
        """Tombol Simpan: setting profil session disimpan di browser dan dipakai lagi saat sub-tab dibuka."""
        session = self._item(SESSION_KEY)
        params = session["params"] if session is not None else ci.get(SESSION_KEY).defaults()
        self.Saved_Profile = json.dumps(params)
        self.Profile_Error, self.Profile_Notice = "", "Setting profil tersimpan di browser."

    @rx.event
    def reset_profile(self):
        """Tombol Reset: hapus simpanan dan kembalikan profil session ke angka bawaan."""
        self.Saved_Profile = ""
        session = self._item(SESSION_KEY)
        params = ci.get(SESSION_KEY).defaults()
        if session is None:
            self._active = [*self._active, sim.new_item(SESSION_KEY, self._active, params)]
        else:
            self._active = [
                {**item, "params": params, "visible": True} if item["id"] == session["id"] else item
                for item in self._active
            ]
        self.Profile_Rev += 1
        self.Profile_Error, self.Profile_Notice = "", "Setting profil dikembalikan ke bawaan."
        self._list()
        return self._draw()

    @rx.event
    def set_auto_save(self, value: bool):
        """Simpan otomatis: tiap perubahan setting profil langsung disimpan di browser."""
        self.Auto_Save = "True" if value else "False"
        if value:
            session = self._item(SESSION_KEY)
            params = session["params"] if session is not None else ci.get(SESSION_KEY).defaults()
            self.Saved_Profile = json.dumps(params)
            self.Profile_Notice = "Simpan otomatis menyala: setting profil tersimpan di browser."

    def _set_cvd(self, visible: bool, reset: bool):
        cvd = self._item(CVD_KEY)
        try:
            if cvd is None:
                item = sim.new_item(CVD_KEY, self._active, {"reset": reset})
                self._active = [*self._active, {**item, "visible": visible}]
            else:
                self._active = [{**row, "visible": visible} if row["id"] == cvd["id"] else row for row in self._active]
                self._active = sim.with_params(self._active, cvd["id"], {"reset": reset})
        except ci.IndicatorError as exc:
            self.Profile_Error = str(exc)
            return None
        self._list()
        return self._draw()

    @rx.event
    def set_cvd(self, value: bool):
        """Saklar Tampilkan CVD: pasang (atau tampilkan lagi) candle CVD di panel bawah; mati = disembunyikan."""
        if not value and self._item(CVD_KEY) is None:
            return None
        return self._set_cvd(bool(value), self.Cvd_Reset)

    @rx.event
    def set_cvd_reset(self, value: bool):
        """Saklar Reset per session. CVD yang belum terpasang dipasang sekalian."""
        return self._set_cvd(True, bool(value))

    # ------------------------------------------------------------------ kejadian: setting indikator bernama
    @rx.event
    def set_set_name(self, value: str):
        self.Set_Name = value

    @rx.event
    def save_set(self):
        """Simpan indikator terpasang (selain profil dan garis strategi) dengan nama yang diisi."""
        try:
            self.Sets = presets.save_set(self.Set_Name, self._active)
        except presets.PresetError as exc:
            self.Set_Error, self.Set_Notice = str(exc), ""
            return
        saved = presets.clean_name(self.Set_Name)
        self.Set_Error, self.Set_Notice, self.Set_Name = "", f"Setting '{saved}' tersimpan.", ""

    @rx.event
    def load_set(self, name: str):
        """Klik nama setting: indikator selain profil diganti isi setting itu, lalu chart digambar ulang."""
        try:
            self._active, notes = presets.apply_set(name, self._active)
        except presets.PresetError as exc:
            self.Set_Error, self.Set_Notice = str(exc), ""
            return None
        self.Set_Error = " ".join(notes)
        self.Set_Notice = f"Setting '{name}' dimuat."
        self._edit("")
        self._list()
        return self._draw()

    @rx.event
    def delete_set(self, name: str):
        try:
            self.Sets = presets.delete_set(name)
        except presets.PresetError as exc:
            self.Set_Error, self.Set_Notice = str(exc), ""
            return
        self.Set_Error, self.Set_Notice = "", f"Setting '{name}' dihapus."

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
