"""Kerangka skrip indikator, meniru `indicator()`, `plot()`, `box.new()`, dan kawan-kawannya di Pine Script.

Satu skrip adalah satu fungsi Python yang menerima `s` (objek `Script`). Lewat `s` skrip membaca candle
(`s.close`, `s.high`, `s.bars`), membaca isian (`s.inputs["period"]`), lalu menggambar (`s.plot`, `s.box`, ...).
Dekorator `@indicator` mendaftarkannya, dan chart Simulasi menampilkannya di daftar indikator kelompok "Skrip".

BEDA TERPENTING DENGAN PINE: Pine menjalankan skrip sekali per candle. Di sini skrip dijalankan SEKALI untuk
seluruh tabel candle, dan tiap `s.close`, `s.high`, dan hasil `ta.*` adalah deret (satu angka per candle).

ATURAN TANPA LOOK-AHEAD. Keluaran per candle (`s.plot`, `s.fill`, `s.bgcolor`, `s.plotshape`) di candle t hanya
boleh memakai candle sampai t; tes memotong tabel dan menolak skrip yang nilainya berubah. Objek gambar (`s.box`,
`s.line`, `s.label`, `s.polyline`) boleh bergantung pada ujung data, sama seperti di Pine. Skrip yang keluaran
per candle-nya memang bergantung pada ujung data wajib ditandai `repaints=True`.

Skrip HANYA untuk dilihat. Backtest dan engine live tidak membacanya.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from . import barstate as _barstate
from . import color as _color
from . import timeframe as _timeframe
from ._time import MINUTE_MS, open_times_ms
from .inputs import Input, InputError

MAX_OBJECTS = 500  # per jenis gambar per skrip, sama dengan batas atas Pine; yang tertua dibuang
PLOT_STYLES = ("line", "stepline", "histogram", "columns", "area", "circles")
LINE_STYLES = ("solid", "dashed", "dotted")
EXTENDS = ("none", "left", "right", "both")
XLOCS = ("bar_index", "bar_time")
SHAPES = (
    "triangleup",
    "triangledown",
    "arrowup",
    "arrowdown",
    "circle",
    "square",
    "diamond",
    "cross",
    "xcross",
    "labelup",
    "labeldown",
)
LOCATIONS = ("abovebar", "belowbar", "top", "bottom", "absolute")
SIZES = ("tiny", "small", "normal", "large", "huge")
LABEL_STYLES = ("label_down", "label_up", "label_left", "label_right", "label_center", "none")
YLOCS = ("price", "abovebar", "belowbar")
HALIGNS = ("left", "center", "right")
VALIGNS = ("top", "center", "bottom")
REQUIRED = ("open", "high", "low", "close", "volume")
DEFAULT_GROUP = "Skrip"

Row = dict[str, Any]


class ScriptError(ValueError):
    """Skrip indikator salah dipakai. Pesannya menyebut apa yang salah dan pilihan yang sah."""


def _choice(name: str, value: Any, options: Sequence[str]) -> str:
    if not isinstance(value, str) or value not in options:
        raise ScriptError(f"{name}={value!r} tidak dikenal. Pilihan: {', '.join(options)}.")
    return value


def _number(name: str, value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, np.integer, np.floating)):
        raise ScriptError(f"{name} harus satu angka, dapat {value!r}.")
    number = float(value)
    if not math.isfinite(number):
        raise ScriptError(f"{name} harus angka yang ada nilainya, dapat {value!r} (kosong atau tak hingga).")
    return number


def _width(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)) or not 1 <= value <= 10:
        raise ScriptError(f"{name} diisi bilangan bulat 1 sampai 10, dapat {value!r}.")
    return int(value)


def _paint(name: str, value: Any) -> str:
    try:
        return _color.check(value)
    except _color.ColorError as exc:
        raise ScriptError(f"{name}: {exc}") from None


def _text(name: str, value: Any) -> str:
    if not isinstance(value, str):
        raise ScriptError(f'{name} harus teks, dapat {value!r}. Angka diubah dulu, mis. f"{{nilai:.2f}}".')
    return value


@dataclass(frozen=True)
class PlotRef:
    """Pegangan satu plot, hasil `s.plot(...)`. Dipakai `s.fill`."""

    index: int


@dataclass(frozen=True)
class HlineRef:
    """Pegangan satu garis mendatar, hasil `s.hline(...)`. Dipakai `s.fill`."""

    index: int


@dataclass
class ScriptResult:
    """Semua yang digambar satu skrip. Waktu dalam milidetik (UTC); `kit.render` mengubahnya untuk chart."""

    key: str
    overlay: bool
    times: np.ndarray
    plots: list[Row] = field(default_factory=list)
    hlines: list[Row] = field(default_factory=list)
    fills: list[Row] = field(default_factory=list)
    bgcolors: list[Row] = field(default_factory=list)
    shapes: list[Row] = field(default_factory=list)
    boxes: list[Row] = field(default_factory=list)
    lines: list[Row] = field(default_factory=list)
    labels: list[Row] = field(default_factory=list)
    polylines: list[Row] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def frame(self) -> pd.DataFrame:
        """Tabel nilai semua plot, satu kolom per plot (nama kolom = `title` plot), sepanjang tabel candle."""
        return pd.DataFrame({plot["title"]: plot["values"] for plot in self.plots})


class _BarState:
    """`s.barstate.islast` dan kawan-kawan: `kit.barstate` yang sudah diisi tabel candle skrip ini."""

    def __init__(self, bars: pd.DataFrame, now_ms: int | None, minutes: int) -> None:
        self._bars, self._now, self._minutes = bars, now_ms, minutes

    @property
    def isfirst(self) -> pd.Series:
        return _barstate.isfirst(self._bars)

    @property
    def islast(self) -> pd.Series:
        return _barstate.islast(self._bars)

    @property
    def isnew(self) -> pd.Series:
        return _barstate.isnew(self._bars)

    @property
    def isconfirmed(self) -> pd.Series:
        return _barstate.isconfirmed(self._bars, now_ms=self._now, tf=self._minutes)

    @property
    def ishistory(self) -> pd.Series:
        return _barstate.ishistory(self._bars, now_ms=self._now, tf=self._minutes)

    @property
    def isrealtime(self) -> pd.Series:
        return _barstate.isrealtime(self._bars, now_ms=self._now, tf=self._minutes)

    @property
    def islastconfirmedhistory(self) -> pd.Series:
        return _barstate.islastconfirmedhistory(self._bars, now_ms=self._now, tf=self._minutes)


class Script:
    """Objek `s` yang diterima fungsi skrip: candle, isian, dan semua fungsi gambar.

    Data (semuanya deret sepanjang tabel candle, kecuali disebut lain):
        `s.bars` tabel candle; `s.open`, `s.high`, `s.low`, `s.close`, `s.volume`; `s.time` waktu buka (ms, UTC);
        `s.bar_index` nomor candle 0, 1, 2, ...; `s.n` jumlah candle (satu angka); `s.last` nomor candle
        terakhir (satu angka); `s.inputs` isian (`s.inputs["period"]`); `s.barstate` (`s.barstate.islast`, ...);
        `s.timeframe_minutes` timeframe chart dalam menit (satu angka).
    """

    def __init__(
        self,
        spec: ScriptSpec,
        bars: pd.DataFrame,
        values: Mapping[str, Any],
        *,
        now_ms: int | None = None,
        timeframe_minutes: int | None = None,
    ) -> None:
        if not isinstance(bars, pd.DataFrame):
            raise ScriptError("bars harus tabel candle (DataFrame).")
        missing = [name for name in REQUIRED if name not in bars.columns]
        if missing:
            raise ScriptError(f"Tabel candle tidak punya kolom: {', '.join(missing)}.")
        self.bars = bars.reset_index(drop=True)
        try:
            self.time = open_times_ms(self.bars)
        except KeyError as exc:
            raise ScriptError(str(exc.args[0])) from None
        self.n = len(self.bars)
        self.last = self.n - 1
        self.open = self.bars["open"].astype("float64")
        self.high = self.bars["high"].astype("float64")
        self.low = self.bars["low"].astype("float64")
        self.close = self.bars["close"].astype("float64")
        self.volume = self.bars["volume"].astype("float64")
        self.bar_index = pd.Series(np.arange(self.n, dtype="int64"))
        self.inputs = dict(values)
        if timeframe_minutes is None:
            timeframe_minutes = _timeframe.of(self.bars) if self.n >= 2 else 1
        if isinstance(timeframe_minutes, bool) or not isinstance(timeframe_minutes, (int, np.integer)):
            raise ScriptError(f"timeframe_minutes harus bilangan bulat menit, dapat {timeframe_minutes!r}.")
        if timeframe_minutes < 1:
            raise ScriptError(f"timeframe_minutes minimal 1, dapat {timeframe_minutes}.")
        self.timeframe_minutes = int(timeframe_minutes)
        self.barstate = _BarState(self.bars, now_ms, self.timeframe_minutes)
        self._spec = spec
        self._times = self.time.to_numpy(dtype="int64")
        self._step = self.timeframe_minutes * MINUTE_MS
        self._dropped: set[str] = set()
        self.result = ScriptResult(spec.key, spec.overlay, self._times)

    # ------------------------------------------------------------------ pembantu
    def _values(self, name: str, source: Any) -> np.ndarray:
        """Deret angka sepanjang tabel candle. Satu angka dibentangkan ke semua candle."""
        if isinstance(source, pd.DataFrame):
            raise ScriptError(f"{name} harus satu deret (mis. s.close), bukan seluruh tabel.")
        if isinstance(source, (int, float, np.integer, np.floating)) and not isinstance(source, bool):
            return np.full(self.n, float(source), dtype="float64")
        try:
            values = np.asarray(source, dtype="float64")
        except (TypeError, ValueError):
            raise ScriptError(f"{name} harus deret angka sepanjang tabel candle.") from None
        if values.ndim != 1 or len(values) != self.n:
            raise ScriptError(f"{name} harus sepanjang tabel candle ({self.n} candle), dapat {values.shape}.")
        return np.where(np.isfinite(values), values, np.nan)

    def _flags(self, name: str, source: Any) -> np.ndarray:
        if isinstance(source, (bool, np.bool_)):
            return np.full(self.n, bool(source), dtype=bool)
        try:
            values = _color.as_flags(source).to_numpy()
        except (TypeError, ValueError):
            raise ScriptError(f"{name} harus deret benar/salah.") from None
        if len(values) != self.n:
            raise ScriptError(f"{name} harus deret benar/salah sepanjang tabel candle ({self.n} candle).")
        return values

    def _colors(self, name: str, value: Any) -> str | list[str | None]:
        """Satu warna, atau warna per candle (`None` = tidak digambar di candle itu)."""
        if isinstance(value, str):
            return _paint(name, value)
        if value is None or isinstance(value, (int, float, bool)):
            raise ScriptError(f"{name} harus warna (mis. color.blue) atau deret warna per candle (color.where).")
        items = list(value)
        if len(items) != self.n:
            raise ScriptError(f"{name} per candle harus sepanjang tabel candle ({self.n} candle), dapat {len(items)}.")
        known: dict[str, str] = {}
        out: list[str | None] = []
        for item in items:
            if item is None or (isinstance(item, float) and math.isnan(item)):
                out.append(None)
                continue
            if item not in known:
                known[item] = _paint(name, item)
            out.append(known[item])
        return out

    def _x(self, name: str, value: Any, xloc: str) -> int:
        """Letak mendatar sebagai waktu (ms). Nomor candle di luar tabel diteruskan dengan jarak satu timeframe."""
        if isinstance(value, bool) or not isinstance(value, (int, float, np.integer, np.floating)):
            raise ScriptError(f"{name} harus satu angka (nomor candle atau waktu ms), dapat {value!r}.")
        if not math.isfinite(float(value)) or float(value) != int(value):
            raise ScriptError(f"{name} harus bilangan bulat, dapat {value!r}.")
        number = int(value)
        if xloc == "bar_time":
            return number
        if self.n == 0:
            raise ScriptError("Tabel candle kosong; tidak ada nomor candle untuk dipakai.")
        if 0 <= number < self.n:
            return int(self._times[number])
        if number < 0:
            return int(self._times[0]) + number * self._step
        return int(self._times[-1]) + (number - self.last) * self._step

    def _add(self, kind: str, item: Row) -> Row:
        store: list[Row] = getattr(self.result, kind)
        store.append(item)
        if len(store) > MAX_OBJECTS:
            del store[0]
            if kind not in self._dropped:
                self._dropped.add(kind)
                self.result.notes.append(
                    f"Lebih dari {MAX_OBJECTS} {kind}: yang paling lama dibuang, hanya {MAX_OBJECTS} terakhir digambar."
                )
        return item

    def _pane(self, force_overlay: bool) -> bool:
        return bool(self._spec.overlay or force_overlay)

    # ------------------------------------------------------------------ keluaran per candle
    def plot(
        self,
        series: Any,
        title: str = "",
        color: Any = _color.blue,
        *,
        linewidth: int = 2,
        style: str = "line",
        linestyle: str = "solid",
        histbase: float = 0.0,
        force_overlay: bool = False,
    ) -> PlotRef:
        """Gambar satu deret angka: garis, tangga, batang, area, atau titik.

        Pine: `plot(series, title, color, linewidth, style, histbase, force_overlay)`

        Args:
            series: Deret angka sepanjang tabel candle (mis. `ta.sma(s.close, 20)`). Satu angka = garis datar.
            title: Nama plot. Muncul di keterangan chart dan menjadi nama kolom di `hasil.frame()`. Harus unik
                dalam satu skrip.
            color: Satu warna, atau warna per candle dari `color.where(...)`.
            linewidth: Tebal garis 1 sampai 10.
            style: `"line"`, `"stepline"` (tangga), `"histogram"`, `"columns"` (batang), `"area"`, `"circles"`
                (titik).
            linestyle: `"solid"`, `"dashed"`, `"dotted"`. Hanya untuk `line` dan `stepline`.
            histbase: Nilai dasar batang untuk `histogram` dan `columns`, bawaan 0.
            force_overlay: True = digambar di atas candle walau skripnya `overlay=False`.

        Returns:
            Pegangan plot (`PlotRef`), untuk `s.fill`.

        Contoh:
            rata = s.plot(ta.sma(s.close, 20), "SMA 20", color.orange)
            s.plot(s.close - s.open, "Badan", color.where(s.close >= s.open, color.teal, color.red),
                   style="columns")

        Catatan:
            - Candle yang nilainya kosong (NaN) tidak digambar; garis terputus di situ.
            - Nilai di candle t hanya boleh memakai candle sampai t. Tes menolak plot yang melihat ke depan.
            - Gaya Pine `cross`, `areabr`, `linebr`, `stepline_diamond`, dan `steplinebr` belum ada.
        """
        name = _text("title", title) or f"Plot {len(self.result.plots) + 1}"
        if any(plot["title"] == name for plot in self.result.plots):
            raise ScriptError(f"Sudah ada plot bernama '{name}'. Beri tiap plot title yang berbeda.")
        item = {
            "title": name,
            "values": self._values("series", series),
            "color": self._colors("color", color),
            "linewidth": _width("linewidth", linewidth),
            "style": _choice("style", style, PLOT_STYLES),
            "linestyle": _choice("linestyle", linestyle, LINE_STYLES),
            "histbase": _number("histbase", histbase),
            "overlay": self._pane(force_overlay),
        }
        self.result.plots.append(item)
        if len(self.result.plots) > 64:
            raise ScriptError("Satu skrip paling banyak 64 plot (sama dengan Pine).")
        return PlotRef(len(self.result.plots) - 1)

    def hline(
        self,
        price: float,
        title: str = "",
        color: str = _color.gray,
        *,
        linestyle: str = "dashed",
        linewidth: int = 1,
        force_overlay: bool = False,
    ) -> HlineRef:
        """Garis mendatar tetap selebar chart, mis. batas 70 dan 30 pada RSI.

        Pine: `hline(price, title, color, linestyle, linewidth)`

        Args:
            price: Tinggi garis (satu angka).
            title: Tulisan kecil di ujung kanan garis.
            color: Warna garis.
            linestyle: `"solid"`, `"dashed"` (bawaan), `"dotted"`.
            linewidth: Tebal garis 1 sampai 10.
            force_overlay: True = digambar di atas candle walau skripnya `overlay=False`.

        Returns:
            Pegangan garis (`HlineRef`), untuk `s.fill`.

        Contoh:
            atas = s.hline(70, "Jenuh beli", color.red)
            bawah = s.hline(30, "Jenuh jual", color.teal)
            s.fill(atas, bawah, color.new(color.purple, 92))

        Catatan:
            - Untuk garis yang tingginya berubah tiap candle pakai `s.plot`; untuk garis antara dua titik pakai
              `s.line`.
        """
        self.result.hlines.append(
            {
                "price": _number("price", price),
                "title": _text("title", title),
                "color": _paint("color", color),
                "linestyle": _choice("linestyle", linestyle, LINE_STYLES),
                "linewidth": _width("linewidth", linewidth),
                "overlay": self._pane(force_overlay),
            }
        )
        if len(self.result.hlines) > 64:
            raise ScriptError("Satu skrip paling banyak 64 hline.")
        return HlineRef(len(self.result.hlines) - 1)

    def fill(self, a: PlotRef | HlineRef, b: PlotRef | HlineRef, color: Any = None, title: str = "") -> None:
        """Warnai daerah di antara dua plot, atau di antara dua garis mendatar.

        Pine: `fill(plot1, plot2, color, title)` dan `fill(hline1, hline2, color, title)`

        Args:
            a: Hasil `s.plot(...)` atau `s.hline(...)` yang pertama.
            b: Yang kedua, harus sejenis dengan `a` (plot dengan plot, hline dengan hline).
            color: Warna isi; pakai warna tembus pandang, mis. `color.new(color.blue, 85)`. Untuk dua plot boleh
                warna per candle dari `color.where(...)`. Kosong = biru tembus pandang.
            title: Nama isi (hanya catatan untukmu).

        Returns:
            Tidak ada.

        Contoh:
            atas = s.plot(ta.highest(s.high, 20), "Atas", color.teal)
            bawah = s.plot(ta.lowest(s.low, 20), "Bawah", color.red)
            s.fill(atas, bawah, color.new(color.blue, 90))

        Catatan:
            - Di candle yang salah satu plot-nya kosong, isi tidak digambar.
            - Kedua plot harus berada di panel yang sama.
        """
        tint = _color.new(_color.blue, 85) if color is None else color
        if isinstance(a, PlotRef) and isinstance(b, PlotRef):
            first, second = self._ref(a, self.result.plots, "plot"), self._ref(b, self.result.plots, "plot")
            kind, paint = "plot", self._colors("color", tint)
        elif isinstance(a, HlineRef) and isinstance(b, HlineRef):
            first, second = self._ref(a, self.result.hlines, "hline"), self._ref(b, self.result.hlines, "hline")
            if not isinstance(tint, str):
                raise ScriptError("fill antara dua hline hanya menerima satu warna.")
            kind, paint = "hline", _paint("color", tint)
        else:
            raise ScriptError("fill butuh dua plot (hasil s.plot) ATAU dua garis mendatar (hasil s.hline).")
        if first["overlay"] != second["overlay"]:
            raise ScriptError("fill: kedua plot atau garis harus di panel yang sama.")
        self._add(
            "fills",
            {
                "kind": kind,
                "a": a.index,
                "b": b.index,
                "color": paint,
                "title": _text("title", title),
                "overlay": first["overlay"],
            },
        )

    def _ref(self, ref: PlotRef | HlineRef, store: list[Row], what: str) -> Row:
        if not 0 <= ref.index < len(store):
            raise ScriptError(f"fill: {what} itu bukan milik skrip ini.")
        return store[ref.index]

    def bgcolor(self, color: Any, *, force_overlay: bool = False) -> None:
        """Warnai latar di belakang candle tertentu, setinggi panel.

        Pine: `bgcolor(color, force_overlay)`

        Args:
            color: Warna per candle dari `color.where(syarat, warna)`. Candle yang syaratnya salah tidak diwarnai.
                Satu warna = semua candle diwarnai.
            force_overlay: True = di panel harga walau skripnya `overlay=False`.

        Returns:
            Tidak ada.

        Contoh:
            akhir_pekan = timeframe.dayofweek(s.bars) >= 6
            s.bgcolor(color.where(akhir_pekan, color.new(color.gray, 88)))

        Catatan:
            - Pakai warna yang sangat tembus pandang (transp 85 sampai 95) supaya candle tetap terbaca.
        """
        paint = self._colors("color", color)
        colors = [paint] * self.n if isinstance(paint, str) else paint
        self._add("bgcolors", {"colors": colors, "overlay": self._pane(force_overlay)})

    def plotshape(
        self,
        when: Any,
        title: str = "",
        *,
        style: str = "triangleup",
        location: str = "abovebar",
        color: Any = _color.blue,
        text: str = "",
        textcolor: str = _color.white,
        size: str = "small",
        price: Any = None,
        force_overlay: bool = False,
    ) -> None:
        """Gambar tanda kecil (segitiga, panah, lingkaran, ...) di tiap candle yang syaratnya benar.

        Pine: `plotshape(series, title, style, location, color, text, textcolor, size, force_overlay)`

        Args:
            when: Deret benar/salah sepanjang tabel candle; tanda digambar di candle yang True.
            title: Nama tanda (hanya catatan untukmu).
            style: `"triangleup"`, `"triangledown"`, `"arrowup"`, `"arrowdown"`, `"circle"`, `"square"`,
                `"diamond"`, `"cross"`, `"xcross"`, `"labelup"`, `"labeldown"`.
            location: `"abovebar"` (di atas candle), `"belowbar"` (di bawah candle), `"top"` (tepi atas panel),
                `"bottom"` (tepi bawah panel), `"absolute"` (di harga `price`).
            color: Satu warna atau warna per candle.
            text: Tulisan pendek di dekat tanda.
            textcolor: Warna tulisan.
            size: `"tiny"`, `"small"`, `"normal"`, `"large"`, `"huge"`.
            price: Deret tinggi tanda, wajib untuk `location="absolute"`.
            force_overlay: True = di panel harga walau skripnya `overlay=False`.

        Returns:
            Tidak ada.

        Contoh:
            naik = ta.crossover(s.close, ta.sma(s.close, 20))
            s.plotshape(naik, "Potong naik", style="triangleup", location="belowbar", color=color.teal)

        Catatan:
            - `abovebar` dan `belowbar` butuh candle, jadi hanya untuk panel harga (`overlay=True` atau
              `force_overlay=True`).
            - Tanda tidak dibatasi 500: yang dikirim ke chart hanya tanda di candle yang tampil di layar.
        """
        flags = self._flags("when", when)
        place = _choice("location", location, LOCATIONS)
        on_price = self._pane(force_overlay)
        if place in ("abovebar", "belowbar") and not on_price:
            raise ScriptError(
                f"location='{place}' butuh candle. Pakai force_overlay=True, atau location top/bottom/absolute."
            )
        heights = None
        if place == "absolute":
            if price is None:
                raise ScriptError("location='absolute' butuh price= (deret tinggi tanda).")
            heights = self._values("price", price)
        paint = self._colors("color", color)
        points: list[Row] = []
        item: Row = {
            "title": _text("title", title),
            "style": _choice("style", style, SHAPES),
            "location": place,
            "text": _text("text", text),
            "textcolor": _paint("textcolor", textcolor),
            "size": _choice("size", size, SIZES),
            "overlay": on_price,
            "points": points,
        }
        positions = np.flatnonzero(flags)
        for position in positions:
            tint = paint if isinstance(paint, str) else paint[position]
            if tint is None:
                continue
            point: Row = {"time": int(self._times[position]), "color": tint}
            if heights is not None:
                if not math.isfinite(heights[position]):
                    continue
                point["price"] = float(heights[position])
            points.append(point)
        self.result.shapes.append(item)

    # ------------------------------------------------------------------ objek gambar
    def box(
        self,
        left: Any,
        top: float,
        right: Any,
        bottom: float,
        *,
        border_color: str = _color.blue,
        border_width: int = 1,
        border_style: str = "solid",
        bgcolor: str | None = None,
        extend: str = "none",
        xloc: str = "bar_index",
        text: str = "",
        text_color: str = _color.white,
        text_size: str = "normal",
        text_halign: str = "center",
        text_valign: str = "center",
        force_overlay: bool = False,
    ) -> Row:
        """Gambar satu kotak dari candle `left` sampai candle `right`, antara harga `top` dan `bottom`.

        Pine: `box.new(left, top, right, bottom, border_color, border_width, border_style, extend, xloc, bgcolor,
        text, text_size, text_color, text_halign, text_valign, force_overlay)`

        Args:
            left: Tepi kiri: nomor candle (bawaan) atau waktu ms bila `xloc="bar_time"`.
            top: Harga tepi atas.
            right: Tepi kanan: nomor candle atau waktu ms. Boleh melewati candle terakhir.
            bottom: Harga tepi bawah.
            border_color: Warna garis tepi.
            border_width: Tebal garis tepi 1 sampai 10.
            border_style: `"solid"`, `"dashed"`, `"dotted"`.
            bgcolor: Warna isi. Kosong = biru tembus pandang.
            extend: `"none"`, `"left"`, `"right"`, `"both"`: kotak diteruskan sampai tepi chart.
            xloc: `"bar_index"` (nomor candle) atau `"bar_time"` (waktu ms UTC).
            text: Tulisan di dalam kotak.
            text_color: Warna tulisan.
            text_size: `"tiny"`, `"small"`, `"normal"`, `"large"`, `"huge"`.
            text_halign: `"left"`, `"center"`, `"right"`.
            text_valign: `"top"`, `"center"`, `"bottom"`.
            force_overlay: True = di panel harga walau skripnya `overlay=False`.

        Returns:
            Catatan kotak (dict). Boleh diubah sesudahnya, mis. `kotak["right"]`; biasanya tidak perlu.

        Contoh:
            # Kotak dari candle 10 sampai 30, antara harga tertinggi dan terendah rentang itu.
            s.box(10, float(s.high.iloc[10:31].max()), 30, float(s.low.iloc[10:31].min()),
                  bgcolor=color.new(color.blue, 88), text="Rentang")

        Catatan:
            - Nomor candle dihitung dari candle pertama yang DIMUAT (0), bukan dari candle pertama di layar.
            - Paling banyak 500 kotak; yang lebih lama dibuang.
        """
        mode = _choice("xloc", xloc, XLOCS)
        start, end = self._x("left", left, mode), self._x("right", right, mode)
        high, low = _number("top", top), _number("bottom", bottom)
        return self._add(
            "boxes",
            {
                "left": min(start, end),
                "right": max(start, end),
                "top": max(high, low),
                "bottom": min(high, low),
                "border_color": _paint("border_color", border_color),
                "border_width": _width("border_width", border_width),
                "border_style": _choice("border_style", border_style, LINE_STYLES),
                "bgcolor": _paint("bgcolor", _color.new(_color.blue, 85) if bgcolor is None else bgcolor),
                "extend": _choice("extend", extend, EXTENDS),
                "text": _text("text", text),
                "text_color": _paint("text_color", text_color),
                "text_size": _choice("text_size", text_size, SIZES),
                "text_halign": _choice("text_halign", text_halign, HALIGNS),
                "text_valign": _choice("text_valign", text_valign, VALIGNS),
                "overlay": self._pane(force_overlay),
            },
        )

    def line(
        self,
        x1: Any,
        y1: float,
        x2: Any,
        y2: float,
        *,
        color: str = _color.blue,
        width: int = 1,
        style: str = "solid",
        extend: str = "none",
        xloc: str = "bar_index",
        force_overlay: bool = False,
    ) -> Row:
        """Gambar satu garis lurus dari titik (x1, y1) ke titik (x2, y2).

        Pine: `line.new(x1, y1, x2, y2, xloc, extend, color, style, width, force_overlay)`

        Args:
            x1: Candle titik pertama: nomor candle (bawaan) atau waktu ms bila `xloc="bar_time"`.
            y1: Harga titik pertama.
            x2: Candle titik kedua. Boleh melewati candle terakhir.
            y2: Harga titik kedua.
            color: Warna garis.
            width: Tebal garis 1 sampai 10.
            style: `"solid"`, `"dashed"`, `"dotted"`.
            extend: `"none"`, `"left"`, `"right"`, `"both"`: garis diteruskan dengan kemiringan yang sama.
            xloc: `"bar_index"` atau `"bar_time"`.
            force_overlay: True = di panel harga walau skripnya `overlay=False`.

        Returns:
            Catatan garis (dict).

        Contoh:
            # Garis mendatar di harga tutup terakhir, dari 50 candle lalu sampai 10 candle ke depan.
            harga = float(s.close.iloc[-1])
            s.line(s.last - 50, harga, s.last + 10, harga, color=color.orange, style="dashed")

        Catatan:
            - Gaya panah Pine (`style_arrow_left` dan sejenisnya) belum ada.
            - Paling banyak 500 garis; yang lebih lama dibuang.
        """
        mode = _choice("xloc", xloc, XLOCS)
        return self._add(
            "lines",
            {
                "x1": self._x("x1", x1, mode),
                "y1": _number("y1", y1),
                "x2": self._x("x2", x2, mode),
                "y2": _number("y2", y2),
                "color": _paint("color", color),
                "width": _width("width", width),
                "style": _choice("style", style, LINE_STYLES),
                "extend": _choice("extend", extend, EXTENDS),
                "overlay": self._pane(force_overlay),
            },
        )

    def label(
        self,
        x: Any,
        y: float,
        text: str,
        *,
        color: str = _color.blue,
        textcolor: str = _color.white,
        style: str = "label_down",
        size: str = "normal",
        yloc: str = "price",
        xloc: str = "bar_index",
        force_overlay: bool = False,
    ) -> Row:
        """Gambar satu label: tulisan di dalam kotak kecil yang menunjuk ke satu titik.

        Pine: `label.new(x, y, text, xloc, yloc, color, style, textcolor, size, force_overlay)`

        Args:
            x: Candle tempat label: nomor candle (bawaan) atau waktu ms bila `xloc="bar_time"`.
            y: Harga yang ditunjuk. Diabaikan bila `yloc` bukan `"price"`.
            text: Isi label. Baris baru ditulis `\\n`.
            color: Warna kotak label.
            textcolor: Warna tulisan.
            style: `"label_down"` (kotak di atas titik, menunjuk ke bawah), `"label_up"` (kotak di bawah titik),
                `"label_left"` (kotak di kanan titik), `"label_right"` (kotak di kiri titik), `"label_center"`
                (kotak tepat di titik), `"none"` (tulisan saja tanpa kotak).
            size: `"tiny"`, `"small"`, `"normal"`, `"large"`, `"huge"`.
            yloc: `"price"` (di harga `y`), `"abovebar"` (di atas candle), `"belowbar"` (di bawah candle).
            xloc: `"bar_index"` atau `"bar_time"`.
            force_overlay: True = di panel harga walau skripnya `overlay=False`.

        Returns:
            Catatan label (dict).

        Contoh:
            tertinggi = int(s.high.to_numpy().argmax())
            s.label(tertinggi, float(s.high.iloc[tertinggi]), f"High {s.high.iloc[tertinggi]:,.1f}",
                    color=color.red)

        Catatan:
            - `tooltip` (tulisan saat kursor di atas label) dan `textalign` dari Pine belum ada.
            - Paling banyak 500 label; yang lebih lama dibuang.
        """
        mode = _choice("xloc", xloc, XLOCS)
        place = _choice("yloc", yloc, YLOCS)
        on_price = self._pane(force_overlay)
        if place != "price" and not on_price:
            raise ScriptError(f"yloc='{place}' butuh candle. Pakai force_overlay=True atau yloc='price'.")
        return self._add(
            "labels",
            {
                "x": self._x("x", x, mode),
                "y": _number("y", y) if place == "price" else None,
                "text": _text("text", text),
                "color": _paint("color", color),
                "textcolor": _paint("textcolor", textcolor),
                "style": _choice("style", style, LABEL_STYLES),
                "size": _choice("size", size, SIZES),
                "yloc": place,
                "overlay": on_price,
            },
        )

    def polyline(
        self,
        points: Iterable[Sequence[Any]],
        *,
        line_color: str = _color.blue,
        fill_color: str | None = None,
        line_style: str = "solid",
        line_width: int = 1,
        closed: bool = False,
        curved: bool = False,
        xloc: str = "bar_index",
        force_overlay: bool = False,
    ) -> Row:
        """Gambar garis yang menyambung banyak titik berurutan, mis. zigzag.

        Pine: `polyline.new(points, curved, closed, xloc, line_color, fill_color, line_style, line_width,
        force_overlay)`

        Args:
            points: Daftar titik `(x, y)`: x = nomor candle (bawaan) atau waktu ms, y = harga. Minimal dua titik.
            line_color: Warna garis.
            fill_color: Warna isi bentuk. Kosong = tidak diisi.
            line_style: `"solid"`, `"dashed"`, `"dotted"`.
            line_width: Tebal garis 1 sampai 10.
            closed: True = titik terakhir disambung kembali ke titik pertama.
            curved: True = sambungan dilengkungkan.
            xloc: `"bar_index"` atau `"bar_time"`.
            force_overlay: True = di panel harga walau skripnya `overlay=False`.

        Returns:
            Catatan polyline (dict).

        Contoh:
            titik = [(0, float(s.low.iloc[0])), (s.last // 2, float(s.high.max())), (s.last, float(s.low.iloc[-1]))]
            s.polyline(titik, line_color=color.yellow, line_width=2)

        Catatan:
            - Titik dipasang sebagai pasangan `(x, y)`, pengganti `chart.point.from_index(x, y)` di Pine.
            - Satu polyline paling banyak 10.000 titik; paling banyak 500 polyline per skrip.
        """
        mode = _choice("xloc", xloc, XLOCS)
        pairs = []
        for index, point in enumerate(points):
            if isinstance(point, (str, bytes)) or len(point) != 2:
                raise ScriptError(f"Titik ke-{index + 1} harus pasangan (x, y), dapat {point!r}.")
            pairs.append(
                (self._x(f"x titik ke-{index + 1}", point[0], mode), _number(f"y titik ke-{index + 1}", point[1]))
            )
        if len(pairs) < 2:
            raise ScriptError("polyline butuh minimal dua titik.")
        if len(pairs) > 10_000:
            raise ScriptError("Satu polyline paling banyak 10.000 titik.")
        return self._add(
            "polylines",
            {
                "points": pairs,
                "line_color": _paint("line_color", line_color),
                "fill_color": None if fill_color is None else _paint("fill_color", fill_color),
                "line_style": _choice("line_style", line_style, LINE_STYLES),
                "line_width": _width("line_width", line_width),
                "closed": bool(closed),
                "curved": bool(curved),
                "overlay": self._pane(force_overlay),
            },
        )


ScriptFunction = Callable[[Script], None]


@dataclass(frozen=True)
class ScriptSpec:
    """Satu skrip terdaftar: nama, penjelasan, isian, dan fungsinya."""

    key: str
    name: str
    function: ScriptFunction
    use: str
    read: str
    limits: str
    overlay: bool = True
    group: str = DEFAULT_GROUP
    inputs: tuple[Input, ...] = ()
    warmup: int | Callable[[Mapping[str, Any]], int] = 0
    repaints: bool = False

    def defaults(self) -> dict[str, Any]:
        """Nilai bawaan semua isian."""
        return {item.key: item.default for item in self.inputs}

    def clean(self, values: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Nilai bawaan ditimpa `values`, diperiksa terhadap jenis dan batasnya (`InputError` bila salah)."""
        out = self.defaults()
        for item in self.inputs:
            if values is not None and item.key in values:
                out[item.key] = item.parse(values[item.key])
        return out

    def warmup_bars(self, values: Mapping[str, Any]) -> int:
        """Jumlah candle sebelum layar yang perlu ikut dihitung."""
        return int(self.warmup(values)) if callable(self.warmup) else int(self.warmup)


SCRIPTS: dict[str, ScriptSpec] = {}


def indicator(
    name: str,
    *,
    use: str,
    read: str,
    limits: str,
    key: str | None = None,
    overlay: bool = True,
    inputs: Sequence[Input] = (),
    warmup: int | Callable[[Mapping[str, Any]], int] = 0,
    repaints: bool = False,
    group: str = DEFAULT_GROUP,
) -> Callable[[ScriptFunction], ScriptFunction]:
    """Daftarkan satu fungsi sebagai indikator. Ditulis sebagai dekorator di atas fungsi skrip.

    Pine: `indicator(title, shorttitle, overlay, ...)`

    Args:
        name: Nama di daftar indikator.
        use: Kegunaan, satu atau dua kalimat. WAJIB.
        read: Cara membaca gambarnya. WAJIB.
        limits: Batasannya (apa yang TIDAK bisa disimpulkan). WAJIB.
        key: Nama unik di kode. Kosong = nama fungsinya.
        overlay: True = digambar di atas candle; False = di panel sendiri di bawah chart.
        inputs: Isian yang bisa diubah di panel setting: `inputs.int(...)`, `inputs.float(...)`,
            `inputs.bool(...)`.
        warmup: Jumlah candle SEBELUM layar yang perlu ikut dihitung supaya nilai di candle pertama layar sudah
            benar (mis. 20 untuk SMA 20). Boleh fungsi `lambda p: p["period"]`.
        repaints: True = keluaran per candle skrip ini memang bergantung pada ujung data. Tes tanpa look-ahead
            dilewati dan namanya diberi tanda di chart. Biarkan False kecuali benar-benar perlu.
        group: Kelompok di daftar indikator, bawaan "Skrip".

    Returns:
        Dekorator. Fungsi skripnya dikembalikan apa adanya.

    Contoh:
        @indicator(
            "SMA sederhana",
            use="Rata-rata harga tutup N candle terakhir.",
            read="Harga di atas garis dan garis menanjak: tren naik.",
            limits="Selalu terlambat dari harga. Belum pernah diuji sebagai sinyal.",
            inputs=(inputs.int("period", 20, "Periode", minval=2),),
            warmup=lambda p: p["period"],
        )
        def sma_sederhana(s):
            s.plot(ta.sma(s.close, s.inputs["period"]), "SMA", color.orange)

    Catatan:
        - `use`, `read`, dan `limits` wajib diisi: itu yang tampil di panel setting indikator.
        - Skrip `overlay=False` wajib punya paling sedikit satu `s.plot`, supaya panelnya punya sumbu.
        - Dua skrip tidak boleh memakai `key` yang sama.
    """
    for label, value in (("name", name), ("use", use), ("read", read), ("limits", limits)):
        if not isinstance(value, str) or not value.strip():
            raise ScriptError(f"@indicator: {label} wajib diisi teks.")
    chosen = tuple(inputs)
    for item in chosen:
        if not isinstance(item, Input):
            raise ScriptError("@indicator: inputs diisi hasil inputs.int, inputs.float, atau inputs.bool.")
    names = [item.key for item in chosen]
    if len(set(names)) != len(names):
        raise ScriptError(f"@indicator '{name}': ada key isian yang ganda: {', '.join(names)}.")

    def decorate(function: ScriptFunction) -> ScriptFunction:
        script_key = key or function.__name__
        if not script_key.isidentifier():
            raise ScriptError(f"@indicator: key '{script_key}' harus teks tanpa spasi.")
        existing = SCRIPTS.get(script_key)
        same = (
            existing is not None
            and existing.function.__module__ == function.__module__
            and existing.function.__qualname__ == function.__qualname__
        )
        if existing is not None and not same:  # modul yang dimuat ulang boleh mendaftar lagi
            raise ScriptError(f"Skrip '{script_key}' sudah terdaftar. Pakai key lain.")
        SCRIPTS[script_key] = ScriptSpec(
            key=script_key,
            name=name.strip(),
            function=function,
            use=use.strip(),
            read=read.strip(),
            limits=limits.strip(),
            overlay=bool(overlay),
            group=group,
            inputs=chosen,
            warmup=warmup,
            repaints=bool(repaints),
        )
        return function

    return decorate


def get(key: Any) -> ScriptSpec:
    """Ambil skrip terdaftar."""
    if not isinstance(key, str) or key not in SCRIPTS:
        raise ScriptError(f"Skrip '{key}' tidak terdaftar. Yang ada: {', '.join(sorted(SCRIPTS)) or '(belum ada)'}.")
    return SCRIPTS[key]


def run(
    key: str,
    bars: pd.DataFrame,
    params: Mapping[str, Any] | None = None,
    *,
    now_ms: int | None = None,
    timeframe_minutes: int | None = None,
) -> ScriptResult:
    """Jalankan satu skrip terdaftar pada tabel candle dan kembalikan semua yang digambarnya.

    Pine: tidak ada padanan (di TradingView skrip dijalankan oleh chart)

    Args:
        key: Nama skrip (`key` pada `@indicator`, bawaan nama fungsinya).
        bars: Tabel candle dengan kolom `open_time` (ms) atau `datetime`, `open`, `high`, `low`, `close`,
            `volume`.
        params: Nilai isian, mis. `{"period": 50}`. Kosong = nilai bawaan.
        now_ms: Waktu sekarang (ms UTC) untuk `s.barstate`. Kosong = semua candle sudah tutup.
        timeframe_minutes: Timeframe tabel dalam menit. Kosong = dibaca dari jarak antar candle.

    Returns:
        `ScriptResult`: `plots`, `hlines`, `fills`, `bgcolors`, `shapes`, `boxes`, `lines`, `labels`,
        `polylines`, `notes`. `hasil.frame()` memberi tabel nilai semua plot.

    Contoh:
        hasil = run("sma_sederhana", df, {"period": 50})
        print(hasil.frame().tail())      # nilai plot di lima candle terakhir
        print(len(hasil.boxes))          # jumlah kotak yang digambar

    Catatan:
        - Ini cara tercepat memeriksa skrip tanpa membuka aplikasi: jalankan di notebook atau di tes.
    """
    spec = get(key)
    try:
        values = spec.clean(params)
    except InputError as exc:
        raise ScriptError(str(exc)) from None
    script = Script(spec, bars, values, now_ms=now_ms, timeframe_minutes=timeframe_minutes)
    spec.function(script)
    result = script.result
    if not spec.overlay and not any(not plot["overlay"] for plot in result.plots):
        raise ScriptError(
            f"Skrip '{spec.name}' memakai overlay=False tetapi tidak punya s.plot di panelnya. Tambahkan paling "
            "sedikit satu s.plot."
        )
    return result


__all__ = [
    "MAX_OBJECTS",
    "SCRIPTS",
    "HlineRef",
    "PlotRef",
    "Script",
    "ScriptError",
    "ScriptResult",
    "ScriptSpec",
    "get",
    "indicator",
    "run",
]
