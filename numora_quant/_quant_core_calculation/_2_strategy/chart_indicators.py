"""Katalog indikator untuk chart simulasi (sub-tab Simulasi di halaman Strategy).

Cara kerjanya meniru tombol Indikator di TradingView: layar menampilkan daftar dari katalog ini, pemilik memilih
satu, lalu mengubah angkanya (mis. periode) di panel setting. Satu indikator boleh dipasang lebih dari sekali
dengan angka berbeda (mis. EMA 20 dan EMA 50).

Indikator di sini HANYA untuk dilihat. Backtest dan engine live tidak membacanya, jadi memasang atau mengubah
indikator bukan pengujian baru dan tidak mengubah satu pun trade yang sudah tercatat.

Rumus tidak ditulis ulang. Tiap indikator memanggil fungsi batch M2 (`features/incremental/batch.py`), yaitu
fungsi yang sama dengan yang dipakai strategi dan yang lulus uji paritas terhadap mode inkremental; EMA dan VWAP
memakai fungsi lama di `features/_examples`. Nilai di candle t hanya memakai candle sampai t.

CARA MENAMBAH INDIKATOR BARU (contoh lengkap ada di `docs/SIMULATION_CHART.md`):

1. Tulis fungsi kecil `(bars, params) -> {nama garis: deret angka}`. `bars` adalah tabel candle dengan kolom
   `open_time, open, high, low, close, volume, taker_buy_base`. Deret harus sepanjang `bars`.
2. Daftarkan dengan `register(ChartIndicator(...))` di bagian bawah file ini.

Setelah itu indikatornya langsung muncul di daftar; layar tidak perlu diubah.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np
import pandas as pd

from .._1_data_n_research.features._examples.ema import ema as _ema_frame
from .._1_data_n_research.features._examples.vwap import vwap as _vwap_frame
from .._1_data_n_research.features.incremental import batch
from .._1_data_n_research.features.kit import examples as _script_examples  # noqa: F401  (mendaftarkan skrip contoh)
from .._1_data_n_research.features.kit import library as _script_library  # noqa: F401  (skrip siap pakai)
from .._1_data_n_research.features.kit import script as kit_script

PANE_PRICE = "price"  # digambar di atas candle
PANE_OWN = "own"  # digambar di panel sendiri di bawah chart
KIND_LINES = "lines"  # garis biasa dari `function`
KIND_PROFILE = "profile"  # Volume Profile atau TPO harian (dihitung `sim_view` lewat `Segmented_TPO`)
KIND_SERIES = "series"  # batang bawaan chart (volume, delta); tidak punya `function`
KIND_RANGE = "range"  # profil rentang: dipilih dari daftar lalu ditarik dengan mouse di chart
KIND_SESSION = "session"  # profil tiap session di layar, tata letak tab Research (hitungan = profil rentang)
KIND_STRATEGY = "strategy"  # garis milik strategi yang diuji (`StrategySpec.plots`), dengan parameter catatannya
KIND_STRIKES = "strikes"  # profil gamma per strike (batang mendatar di harga strike), dihitung `sim_view`
KIND_SCRIPT = "script"  # skrip kit indikator (`features/kit`): plot dan gambar, lihat docs/INDICATOR_MANUAL.md
SCRIPT_PREFIX = "skrip_"  # kunci katalog skrip = awalan ini + key skrip, supaya tidak bertabrakan dengan bawaan
SCRIPT_GROUP = "Skrip"
INT, FLOAT, BOOL = "int", "float", "bool"
_DAY_MS = 86_400_000  # satu session: 00.00 UTC sampai 00.00 UTC (08.00 WITA)
MAX_PERIOD = 5000  # periode di atas ini butuh riwayat yang terlalu panjang untuk satu layar
OI_COLUMN = "sum_open_interest"  # kolom arsip metrics (`io/metrics_store.py`) yang ditempel `sim_view` ke candle
OI_VALUE_COLUMN = "sum_open_interest_value"
# Indikator yang butuh kolom arsip metrics di `bars`.
METRICS_KEYS = frozenset({"open_interest", "oi_change", "long_short_ratio"})
# Tiga kolom rasio arsip metrics. Artinya dicocokkan 31 Des 2026 dengan REST `/futures/data/*` untuk 30 Des 2026:
# selisih terbesar 0,0005 pada cap waktu yang sama (lihat docs/DATA_OPEN_INTEREST.md).
RATIO_TOP_ACCOUNTS = "count_toptrader_long_short_ratio"  # topLongShortAccountRatio
RATIO_TOP_POSITIONS = "sum_toptrader_long_short_ratio"  # topLongShortPositionRatio
RATIO_ALL_ACCOUNTS = "count_long_short_ratio"  # globalLongShortAccountRatio
GEX_KEYS = frozenset({"gex", "gex_walls"})  # indikator yang butuh kolom `io/option_store.py` di `bars`
GEX_STRIKES = "gex_strikes"  # profil per strike; datanya tabel kontrak, bukan kolom di `bars`
GEX_NET, GEX_TOTAL, GEX_CALL_WALL, GEX_PUT_WALL = "net_gex", "total_gex", "call_oi_wall", "put_oi_wall"
GEX_MISSING = (
    "data opsi belum ada di komputer ini untuk tanggal ini. Jalankan `python scripts/sync_option_gex.py` sekali "
    "(arsip Binance: 18 Mei 2023 pukul 09.00 WITA sampai 23 Okt 2023). Di luar rentang itu hanya ada potret yang "
    "kamu kumpulkan sendiri dengan `python scripts/collect_option_gex.py`"
)
OI_MISSING = (
    "arsip open interest belum ada untuk tanggal ini; unduh dengan `python scripts/sync_open_interest.py` "
    "(hanya futures)"
)

Params = Mapping[str, Any]
LineFunction = Callable[[pd.DataFrame, Params], Mapping[str, pd.Series]]


class IndicatorError(ValueError):
    """Indikator tidak dikenal atau angkanya tidak bisa dipakai. Pesannya ditampilkan apa adanya di layar."""


@dataclass(frozen=True)
class ParamSpec:
    """Satu angka yang bisa diubah pemilik di panel setting indikator.

    Args:
        key: Nama di kode (kunci `params`).
        label: Nama di layar.
        default: Nilai bawaan.
        kind: `INT`, `FLOAT`, atau `BOOL` (saklar).
        minimum, maximum: Batas isi (termasuk). Di luar batas ditolak dengan pesan, tidak dibulatkan diam-diam.
        hint: Satu kalimat: apa artinya angka ini dan apa akibat membesarkan atau mengecilkannya.
        group: Judul kelompok di panel setting (mis. "Profil", "Footprint"). Isian berurutan dengan judul yang
            sama ditampilkan di bawah satu judul. Kosong = tanpa judul.
    """

    key: str
    label: str
    default: Any
    kind: str = INT
    minimum: float = 1
    maximum: float = MAX_PERIOD
    hint: str = ""
    group: str = ""


@dataclass(frozen=True)
class Level:
    """Garis mendatar tetap di panel indikator (mis. 70 dan 30 pada RSI)."""

    value: float
    title: str = ""


@dataclass(frozen=True)
class ChartIndicator:
    """Satu indikator di daftar.

    Args:
        key: Nama unik di kode.
        name: Nama di daftar.
        group: Kelompok di daftar (lihat `GROUPS`).
        use: Kegunaan, satu atau dua kalimat.
        read: Cara membaca.
        limits: Batasan.
        pane: `PANE_PRICE` atau `PANE_OWN`.
        kind: `KIND_LINES`, `KIND_PROFILE`, `KIND_SERIES`, `KIND_RANGE`, `KIND_SESSION`, `KIND_STRATEGY`,
            `KIND_SCRIPT`, atau `KIND_STRIKES`.
        params: Angka yang bisa diubah.
        function: `(bars, params) -> {nama garis: deret}` untuk `KIND_LINES`.
        warmup: `(params) -> jumlah candle` sebelum layar yang perlu ikut dihitung supaya nilai di candle
            pertama layar sudah benar.
        short: `(params) -> teks` ringkas di samping nama pada chart, mis. "20" untuk EMA 20.
        levels: Garis mendatar tetap (panel sendiri).
        level_fn: `(params) -> garis mendatar` yang letaknya bergantung pada angka (mis. ambang lonjakan).
        dashed: Nama garis yang digambar putus-putus.
        single: True = hanya boleh dipasang sekali.
        script: Key skrip kit (`kit.script.SCRIPTS`) untuk `KIND_SCRIPT`.
    """

    key: str
    name: str
    group: str
    use: str
    read: str
    limits: str
    pane: str = PANE_PRICE
    kind: str = KIND_LINES
    params: tuple[ParamSpec, ...] = ()
    function: LineFunction | None = None
    warmup: Callable[[Params], int] = field(default=lambda _: 0)
    short: Callable[[Params], str] | None = None
    levels: tuple[Level, ...] = ()
    level_fn: Callable[[Params], tuple[Level, ...]] | None = None
    dashed: tuple[str, ...] = ()
    single: bool = False
    script: str = ""

    def defaults(self) -> dict[str, Any]:
        """Nilai bawaan semua angka."""
        return {spec.key: spec.default for spec in self.params}

    def clean(self, values: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Angka bawaan ditimpa `values`, diperiksa terhadap jenis dan batasnya.

        `values` boleh berisi teks dari kotak isian (koma desimal diterima). Kunci yang tidak dikenal diabaikan,
        supaya setting lama tetap bisa dibaca setelah sebuah angka dihapus dari indikator.

        Raises:
            IndicatorError: Ada isi yang bukan angka atau di luar batas.
        """
        out = self.defaults()
        for spec in self.params:
            if values is None or spec.key not in values:
                continue
            out[spec.key] = _parse(spec, values[spec.key])
        return out

    def level_lines(self, params: Params) -> tuple[Level, ...]:
        """Semua garis mendatar untuk angka ini."""
        return self.levels + (self.level_fn(params) if self.level_fn is not None else ())

    def label(self, params: Params) -> str:
        """Nama di chart: nama indikator ditambah angka utamanya."""
        if self.short is not None:
            extra = self.short(params)
        else:
            extra = " ".join(_plain(params[spec.key]) for spec in self.params if spec.kind != BOOL)
        return f"{self.name} {extra}".strip()


def _plain(value: Any) -> str:
    """Angka tanpa nol di belakang koma: 2.0 -> "2", 2.5 -> "2,5"."""
    if isinstance(value, float):
        return f"{value:g}".replace(".", ",")
    return str(value)


def _parse(spec: ParamSpec, raw: Any) -> Any:
    if spec.kind == BOOL:
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, str) and raw.strip().lower() in ("1", "true", "ya", "0", "false", "tidak", ""):
            return raw.strip().lower() in ("1", "true", "ya")
        raise IndicatorError(f"{spec.label}: pilih nyala atau mati.")
    if isinstance(raw, bool):
        raise IndicatorError(f"{spec.label}: isi dengan angka.")
    try:
        number = float(raw.strip().replace(",", ".")) if isinstance(raw, str) else float(raw)
    except (TypeError, ValueError, AttributeError):
        raise IndicatorError(f"{spec.label}: isi dengan angka.") from None
    if not math.isfinite(number):
        raise IndicatorError(f"{spec.label}: isi dengan angka.")
    if spec.kind == INT and number != int(number):
        raise IndicatorError(f"{spec.label}: isi dengan bilangan bulat.")
    if not spec.minimum <= number <= spec.maximum:
        raise IndicatorError(f"{spec.label}: isi antara {_plain(spec.minimum)} dan {_plain(spec.maximum)}.")
    return int(number) if spec.kind == INT else number


CATALOG: dict[str, ChartIndicator] = {}
GROUPS = ("Strategi", "Tren", "Volatilitas", "Momentum", "Order flow", "Profil", "Level", SCRIPT_GROUP)


def register(indicator: ChartIndicator) -> ChartIndicator:
    """Daftarkan indikator. Nama ganda dan kelompok yang tidak dikenal ditolak."""
    if indicator.key in CATALOG:
        raise ValueError(f"Indikator '{indicator.key}' sudah terdaftar.")
    if indicator.group not in GROUPS:
        raise ValueError(f"Kelompok '{indicator.group}' tidak dikenal. Yang ada: {', '.join(GROUPS)}")
    if indicator.kind == KIND_LINES and indicator.function is None:
        raise ValueError(f"Indikator '{indicator.key}' berjenis garis tetapi tidak punya fungsi.")
    CATALOG[indicator.key] = indicator
    return indicator


def sync_scripts() -> list[str]:
    """Masukkan skrip kit yang terdaftar (`@indicator`) ke katalog. Mengembalikan kunci katalog yang baru masuk.

    Dipanggil tiap kali katalog dibaca, jadi skrip yang didaftarkan setelah modul ini dimuat tetap muncul. Isian
    skrip (`inputs.int` dan sejenisnya) menjadi `ParamSpec`, sehingga panel setting tidak perlu tahu bedanya.
    Skrip yang kelompoknya tidak dikenal masuk kelompok "Skrip".
    """
    added = []
    for spec in kit_script.SCRIPTS.values():
        key = SCRIPT_PREFIX + spec.key
        if key in CATALOG:
            continue
        CATALOG[key] = ChartIndicator(
            key=key,
            name=spec.name,
            group=spec.group if spec.group in GROUPS else SCRIPT_GROUP,
            use=spec.use,
            read=spec.read,
            limits=spec.limits,
            pane=PANE_PRICE if spec.overlay else PANE_OWN,
            kind=KIND_SCRIPT,
            params=tuple(
                ParamSpec(item.key, item.title, item.default, item.kind, item.minval, item.maxval, item.tooltip)
                for item in spec.inputs
            ),
            warmup=spec.warmup_bars,
            script=spec.key,
        )
        added.append(key)
    return added


def get(key: Any) -> ChartIndicator:
    """Ambil indikator dari katalog."""
    sync_scripts()
    if not isinstance(key, str) or key not in CATALOG:
        raise IndicatorError(f"Indikator '{key}' tidak ada di katalog.")
    return CATALOG[key]


def listing(search: str = "") -> list[dict[str, str]]:
    """Baris daftar indikator untuk layar, urut kelompok lalu nama. `search` menyaring nama dan kegunaan."""
    sync_scripts()
    needle = search.strip().lower()
    rows = []
    for indicator in sorted(CATALOG.values(), key=lambda item: (GROUPS.index(item.group), item.name.lower())):
        if needle and needle not in f"{indicator.name} {indicator.group} {indicator.use}".lower():
            continue
        where = "di atas candle" if indicator.pane == PANE_PRICE else "panel sendiri"
        rows.append(
            {
                "key": indicator.key,
                "name": indicator.name,
                "group": indicator.group,
                "use": indicator.use,
                "where": where,
            }
        )
    return rows


def compute(key: str, bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    """Hitung garis satu indikator berjenis garis. Tiap deret sepanjang `bars`.

    Raises:
        IndicatorError: Indikator bukan berjenis garis, atau fungsinya mengembalikan deret yang panjangnya salah.
    """
    indicator = get(key)
    if indicator.kind != KIND_LINES or indicator.function is None:
        raise IndicatorError(f"Indikator '{key}' tidak berupa garis.")
    lines = {str(name): series for name, series in indicator.function(bars, params).items()}
    for name, series in lines.items():
        if len(series) != len(bars):
            raise IndicatorError(f"Garis '{name}' indikator '{key}' tidak sepanjang tabel candle.")
    return lines


# ---------------------------------------------------------------------- fungsi indikator
def _ema(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    period = int(params["period"])
    return {"EMA": _ema_frame(bars, periods=[period])[f"ema_{period}"]}


def _sma(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    period = int(params["period"])
    return {"SMA": batch.rolling_mean_std(bars["close"].astype(float), period, period)[0]}


def _vwap(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    frame = bars.assign(datetime=pd.to_datetime(bars["open_time"], unit="ms", utc=True))
    out = _vwap_frame(frame, anchor="day", num_dev=float(params["num_dev"]))
    return {"VWAP": out["vwap"], "Atas": out["vwap_upper"], "Bawah": out["vwap_lower"]}


def _bollinger(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    out = batch.bollinger(bars, period=int(params["period"]), num_dev=float(params["num_dev"]))
    return {"Tengah": out["bb_mid"], "Atas": out["bb_upper"], "Bawah": out["bb_lower"]}


def _donchian(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    out = batch.donchian(bars, period=int(params["period"]))
    return {"Atas": out["dc_upper"], "Bawah": out["dc_lower"], "Tengah": out["dc_mid"]}


def _atr(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    return {"ATR": batch.atr(bars, period=int(params["period"]))["atr"]}


def _rsi(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    return {"RSI": batch.rsi(bars, period=int(params["period"]))["rsi"]}


def _realized_vol(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    out = batch.realized_vol(bars, window=int(params["window"]))
    return {"Vol %": out["realized_vol"] * 100.0}


def _momentum(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    close = bars["close"].astype(float)
    return {"Momentum %": (close / close.shift(int(params["lookback"])) - 1.0) * 100.0}


def _aggression(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    frame = bars.rename(columns={"taker_buy_base": "taker_buy_base_asset_volume"})
    out = batch.aggression_zscore(
        frame, lookback=int(params["lookback"]), spike_threshold=float(params["spike_threshold"])
    )
    return {"Z-score": out["delta_zscore"]}


def _cvd(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    """Delta kumulatif: jumlah berjalan (volume beli agresif - volume jual agresif) tiap candle.

    Delta satu candle = 2 x taker buy - volume, dari kolom taker buy candle (sisi agresor yang dicatat bursa).
    `reset` nyala = hitungan mulai lagi dari nol di awal tiap session (00.00 UTC = 08.00 WITA).
    """
    if "taker_buy_base" not in bars.columns:
        raise IndicatorError("kolom taker buy tidak ada di candle store")
    volume = pd.to_numeric(bars["volume"], errors="coerce").fillna(0.0)
    taker = pd.to_numeric(bars["taker_buy_base"], errors="coerce")
    delta = (2.0 * taker - volume).where(taker.notna(), 0.0)
    if params["reset"]:
        day = pd.to_numeric(bars["open_time"]).astype("int64") // _DAY_MS
        return {"CVD": delta.groupby(day).cumsum()}
    return {"CVD": delta.cumsum()}


def cvd_candles(
    bars: pd.DataFrame, params: Params, minute_rows: Sequence[Mapping[str, Any]] = (), tf_ms: int | None = None
) -> pd.DataFrame:
    """CVD sebagai candle, rumusnya sama dengan panel CVD di tab Research.

    Tiap candle chart: open = CVD di awal candle, close = CVD di akhir candle (nilai `compute("cvd", ...)`),
    high dan low = CVD tertinggi dan terendah yang dicapai di DALAM candle itu, dari delta candle 1 menit.

    Args:
        bars: Candle chart (kolom `open_time`, `volume`, `taker_buy_base`), urut waktu.
        params: Setting indikator `cvd` (`reset`).
        minute_rows: Candle 1 menit (`open_time`, `volume`, `taker_buy_base`), urut waktu. Candle chart yang menit
            pertamanya tidak ada di sini (atau taker buy-nya kosong) memakai high = max(open, close) dan
            low = min(open, close), jadi tanpa sumbu.
        tf_ms: Panjang satu candle chart. Diisi supaya menit di dalam celah data tidak ikut ke candle sebelumnya.

    Mengembalikan tabel `open`, `high`, `low`, `close` sepanjang `bars`.

    Raises:
        IndicatorError: Kolom taker buy tidak ada.
    """
    close = _cvd(bars, params)["CVD"].astype(float).to_numpy()
    volume = pd.to_numeric(bars["volume"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
    taker = pd.to_numeric(bars["taker_buy_base"], errors="coerce").to_numpy(dtype=float)
    start = close - np.where(np.isnan(taker), 0.0, 2.0 * taker - volume)
    high, low = np.maximum(start, close), np.minimum(start, close)
    times = pd.to_numeric(bars["open_time"]).to_numpy(dtype="int64")
    if len(times) and len(minute_rows):
        m_time = np.asarray([int(row["open_time"]) for row in minute_rows], dtype="int64")
        m_volume = np.asarray([float(row["volume"]) for row in minute_rows], dtype=float)
        m_taker = pd.to_numeric(
            pd.Series([row.get("taker_buy_base") for row in minute_rows]), errors="coerce"
        ).to_numpy(dtype=float)
        bucket = np.searchsorted(times, m_time, side="right") - 1
        held = bucket >= 0
        if tf_ms is not None:
            held &= m_time < times[np.clip(bucket, 0, None)] + int(tf_ms)
        minute = pd.DataFrame({"bucket": bucket, "time": m_time, "delta": 2.0 * m_taker - m_volume})[held]
        if not minute.empty:
            groups = minute.groupby("bucket", sort=True)
            first = groups["time"].first()
            # Hanya candle yang menit pertamanya ada dan semua menitnya punya taker buy: jalur CVD-nya utuh.
            whole = (first.to_numpy() == times[first.index.to_numpy()]) & (
                groups["delta"].count().to_numpy() == groups.size().to_numpy()
            )
            path = groups["delta"].cumsum() + start[minute["bucket"].to_numpy()]
            peaks = path.groupby(minute["bucket"], sort=True).agg(["max", "min"])[whole]
            index = peaks.index.to_numpy()
            high[index] = np.maximum(high[index], peaks["max"].to_numpy())
            low[index] = np.minimum(low[index], peaks["min"].to_numpy())
    return pd.DataFrame({"open": start, "high": high, "low": low, "close": close}, index=bars.index)


def _oi_series(bars: pd.DataFrame, column: str) -> pd.Series:
    """Kolom open interest yang ditempel `sim_view`; galat yang bisa dibaca bila arsipnya belum diunduh."""
    if column not in bars.columns:
        raise IndicatorError(OI_MISSING)
    series = pd.to_numeric(bars[column], errors="coerce")
    if not series.notna().any():
        raise IndicatorError(OI_MISSING)
    return series


def _open_interest(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    """Open interest saat candle tutup: potret 5 menit terakhir sebelum candle itu tutup."""
    if params["usdt"]:
        return {"OI (USDT)": _oi_series(bars, OI_VALUE_COLUMN)}
    return {"OI (koin)": _oi_series(bars, OI_COLUMN)}


def _oi_change(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    """Perubahan open interest (dalam koin) dibanding N candle sebelumnya, dalam persen.

    Kosong bila salah satu dari dua potret itu tidak ada di arsip; lubang tidak ditambal.
    """
    series = _oi_series(bars, OI_COLUMN)
    return {"Perubahan OI (%)": (series / series.shift(int(params["period"])) - 1.0) * 100.0}


def _long_short_ratio(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    """Rasio long/short akun dan posisi dari arsip metrics: potret 5 menit terakhir sebelum candle tutup."""
    chosen = (
        ("Trader besar, akun", RATIO_TOP_ACCOUNTS, "top_accounts"),
        ("Trader besar, posisi", RATIO_TOP_POSITIONS, "top_positions"),
        ("Semua akun", RATIO_ALL_ACCOUNTS, "all_accounts"),
    )
    lines = {name: _oi_series(bars, column) for name, column, key in chosen if params[key]}
    if not lines:
        raise IndicatorError("nyalakan paling sedikit satu garis rasio")
    return lines


def _taker_ratio(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    """Volume beli agresif dibagi volume jual agresif tiap candle, dari kolom taker buy candle.

    Untuk candle 5 menit angkanya cocok dengan kolom `sum_taker_long_short_vol_ratio` arsip metrics pada potret
    bercap AKHIR candle (15 Agu 2023 dan 10 Mar 2025: selisih median 0,0000 dan 0,0005, terbesar 0,08 dan 0,03),
    tetapi dihitung dari candle supaya benar untuk timeframe berapa pun. Kosong bila volume jual agresif nol.
    """
    if "taker_buy_base" not in bars.columns:
        raise IndicatorError("kolom taker buy tidak ada di candle store")
    buy = pd.to_numeric(bars["taker_buy_base"], errors="coerce")
    sell = pd.to_numeric(bars["volume"], errors="coerce") - buy
    ratio = (buy / sell).where(sell > 0)
    period = int(params["period"])
    if period > 1:
        buy_sum, sell_sum = buy.rolling(period).sum(), sell.rolling(period).sum()
        ratio = (buy_sum / sell_sum).where(sell_sum > 0)
    return {"Beli/jual taker": ratio}


def _gex_series(bars: pd.DataFrame, column: str) -> pd.Series:
    """Kolom GEX yang ditempel `sim_view`; galat yang bisa dibaca bila arsip opsi tanggal itu tidak ada."""
    if column not in bars.columns:
        raise IndicatorError(GEX_MISSING)
    series = pd.to_numeric(bars[column], errors="coerce")
    if not series.notna().any():
        raise IndicatorError(GEX_MISSING)
    return series


def _gex(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    """Net GEX (call dikurangi put) dan, bila diminta, total GEX, dalam juta USDT per gerak harga 1%."""
    lines = {"Net GEX (juta USDT per 1%)": _gex_series(bars, GEX_NET) / 1e6}
    if params["total"]:
        lines["Total GEX"] = _gex_series(bars, GEX_TOTAL) / 1e6
    return lines


def _gex_walls(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    """Strike dengan open interest call terbesar dan strike dengan open interest put terbesar.

    Wall yang jaraknya dari harga tutup candle lebih dari `max_distance` persen tidak digambar (garis terputus),
    supaya skala harga tidak ikut melebar sampai candle sulit dibaca.
    """
    close = pd.to_numeric(bars["close"], errors="coerce")
    limit = float(params["max_distance"]) / 100.0
    lines = {}
    for name, column in (("Call wall", GEX_CALL_WALL), ("Put wall", GEX_PUT_WALL)):
        wall = _gex_series(bars, column)
        lines[name] = wall.where((wall - close).abs() <= close * limit)
    return lines


def _session_levels(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    out = batch.session_stats(bars)
    lines = {
        "High kemarin": out["prev_session_high"],
        "Low kemarin": out["prev_session_low"],
        "Close kemarin": out["prev_session_close"],
    }
    if params["median"]:
        lines["Median berjalan"] = out["session_median"]
    return lines


def _period(label: str = "Periode", default: int = 20, hint: str = "") -> ParamSpec:
    text = hint or "Jumlah candle yang dihitung. Makin besar, garis makin halus tetapi makin lambat mengikuti harga."
    return ParamSpec("period", label, default, INT, 1, MAX_PERIOD, text)


_PROFILE_PARAMS = (
    ParamSpec(
        "ticks_per_row",
        "Tick per baris",
        200,
        INT,
        1,
        100_000,
        "Tinggi satu baris harga dalam tick (BTCUSDT: 1 tick = 0,1). 200 = baris setinggi 20 USDT. Makin besar, "
        "profil makin kasar.",
    ),
    ParamSpec(
        "va_percent",
        "Value area (%)",
        70,
        INT,
        1,
        100,
        "Bagian volume atau TPO di sekitar POC yang dihitung sebagai value area. Bawaan 70.",
    ),
    ParamSpec("levels", "Garis POC, VAH, VAL", True, BOOL, hint="Gambar garis level di atas profil."),
)
_PROFILE_LIMITS = (
    "Dihitung dari candle 1 menit, bukan dari tiap transaksi: volume satu candle dibagi rata ke baris harga yang "
    "dilewatinya. Hari mulai 08.00 WITA. Profil satu hari baru lengkap saat hari itu selesai; strategi yang "
    "memakai level hari yang sama sebelum hari selesai berarti melihat masa depan."
)

register(
    ChartIndicator(
        key="strategy",
        name="Garis strategi",
        group="Strategi",
        use="Garis yang dibandingkan strategi dengan harga saat mengambil keputusan, dihitung dengan parameter yang "
        "tercatat di pengujian (walk-forward: parameter tiap lipatan).",
        read="donchian_breakout: harga tutup di luar garis masuk = sinyal masuk; tutup melewati garis keluar = "
        "posisi ditutup. tsmom: harga memotong garis ke atas = LONG, ke bawah = SHORT.",
        limits="Hanya strategi yang mendaftarkan garisnya (`plots`). Sinyal masuk bisa ditolak aturan risiko, jadi "
        "tidak semua tembusan garis menjadi trade. Order terisi di harga buka candle BERIKUTNYA.",
        kind=KIND_STRATEGY,
        single=True,
        short=lambda _: "",
    )
)
register(
    ChartIndicator(
        key="ema",
        name="EMA",
        group="Tren",
        use="Rata-rata harga tutup yang memberi bobot lebih besar ke candle terbaru. Dipakai melihat arah tren.",
        read="Harga di atas garis dan garis menanjak: tren naik. Harga bolak-balik memotong garis: tidak ada tren.",
        limits="Selalu terlambat dari harga. Memotong garis bukan sinyal yang terbukti; di sini belum pernah diuji.",
        params=(_period(),),
        function=_ema,
        warmup=lambda p: 5 * int(p["period"]),
    )
)
register(
    ChartIndicator(
        key="sma",
        name="SMA",
        group="Tren",
        use="Rata-rata sederhana harga tutup N candle terakhir, semua candle berbobot sama.",
        read="Sama dengan EMA, tetapi lebih lambat berbelok. Kosong sampai ada N candle.",
        limits="Selalu terlambat dari harga. Belum pernah diuji sebagai sinyal di proyek ini.",
        params=(_period(),),
        function=_sma,
        warmup=lambda p: int(p["period"]),
    )
)
register(
    ChartIndicator(
        key="vwap",
        name="VWAP harian",
        group="Tren",
        use="Harga rata-rata tertimbang volume sejak awal hari (08.00 WITA): kira-kira harga rata-rata semua "
        "transaksi hari itu.",
        read="Harga di atas VWAP: pembeli hari itu rata-rata sedang untung. Pita atas dan bawah = VWAP ditambah "
        "dan dikurangi sekian simpangan baku tertimbang volume.",
        limits="Dihitung dari candle (harga tipikal x volume), bukan tiap transaksi. Mulai lagi dari nol tiap "
        "awal hari, jadi di jam-jam pertama garisnya masih liar.",
        params=(
            ParamSpec("num_dev", "Lebar pita (simpangan baku)", 1.0, FLOAT, 0.1, 10, "Jarak pita dari VWAP. Bawaan 1."),
        ),
        function=_vwap,
        warmup=lambda _: 0,
        dashed=("Atas", "Bawah"),
        short=lambda p: f"±{_plain(float(p['num_dev']))}",
    )
)
register(
    ChartIndicator(
        key="bollinger",
        name="Bollinger Bands",
        group="Volatilitas",
        use="Rata-rata N candle ditambah dan dikurangi sekian simpangan baku. Menunjukkan lebar gerak harga yang "
        "biasa.",
        read="Pita menyempit: pasar tenang. Pita melebar: pasar ramai. Harga di luar pita: gerak yang tidak biasa "
        "terhadap N candle terakhir.",
        limits="Harga bisa berjalan lama di sepanjang pita; menyentuh pita bukan tanda berbalik. Belum pernah diuji "
        "sebagai sinyal di proyek ini.",
        params=(
            _period(),
            ParamSpec("num_dev", "Simpangan baku", 2.0, FLOAT, 0.1, 10, "Jarak pita dari garis tengah. Bawaan 2."),
        ),
        function=_bollinger,
        warmup=lambda p: int(p["period"]),
        dashed=("Tengah",),
    )
)
register(
    ChartIndicator(
        key="donchian",
        name="Donchian Channel",
        group="Volatilitas",
        use="High tertinggi dan low terendah N candle terakhir, TERMASUK candle itu sendiri.",
        read="Harga menempel di garis atas: sedang membuat high baru. Lebar channel = rentang harga N candle.",
        limits="Channel ini sudah memuat candle yang sedang dilihat, jadi harga tidak bisa tutup di luarnya. "
        "Strategi donchian_breakout membandingkan dengan channel candle SEBELUMNYA; untuk itu lihat 'Garis "
        "strategi'.",
        params=(_period(),),
        function=_donchian,
        warmup=lambda p: int(p["period"]),
        dashed=("Tengah",),
    )
)
register(
    ChartIndicator(
        key="atr",
        name="ATR",
        group="Volatilitas",
        use="Rata-rata rentang gerak satu candle (Wilder), dalam satuan harga. Semua strategi di sini memakai ATR "
        "untuk menaruh stop.",
        read="ATR 300 berarti satu candle rata-rata bergerak 300 USDT. Stop 2 ATR = 600 USDT dari harga masuk.",
        limits="Tidak menunjukkan arah. Kosong sampai ada N candle.",
        pane=PANE_OWN,
        params=(_period(default=14),),
        function=_atr,
        warmup=lambda p: 10 * int(p["period"]),
    )
)
register(
    ChartIndicator(
        key="realized_vol",
        name="Realized volatility",
        group="Volatilitas",
        use="Simpangan baku return per candle pada N candle terakhir, dalam persen per candle.",
        read="0,5 berarti satu candle biasanya bergerak sekitar setengah persen. Naik: pasar makin ramai.",
        limits="Tidak disetahunkan dan tidak menunjukkan arah. Kosong sampai ada N return.",
        pane=PANE_OWN,
        params=(ParamSpec("window", "Jendela (candle)", 60, INT, 2, MAX_PERIOD, "Jumlah return yang dihitung."),),
        function=_realized_vol,
        warmup=lambda p: int(p["window"]) + 1,
    )
)
register(
    ChartIndicator(
        key="rsi",
        name="RSI",
        group="Momentum",
        use="Perbandingan rata-rata kenaikan dan penurunan N candle terakhir (Wilder), skala 0 sampai 100.",
        read="Di atas 70: kenaikan mendominasi. Di bawah 30: penurunan mendominasi. 50: seimbang.",
        limits="Di tren kuat RSI bisa lama di atas 70 atau di bawah 30; itu bukan tanda harga akan berbalik. Belum "
        "pernah diuji sebagai sinyal di proyek ini.",
        pane=PANE_OWN,
        params=(_period(default=14),),
        function=_rsi,
        warmup=lambda p: 10 * int(p["period"]),
        levels=(Level(70.0, "70"), Level(30.0, "30")),
    )
)
register(
    ChartIndicator(
        key="momentum",
        name="Momentum (return N candle)",
        group="Momentum",
        use="Return harga tutup terhadap N candle sebelumnya, dalam persen. Ini angka yang dipakai strategi tsmom.",
        read="Di atas nol: harga lebih tinggi dari N candle lalu (tsmom condong LONG). Di bawah nol: sebaliknya. "
        "Memotong nol = tsmom berganti arah.",
        limits="Berkisar di sekitar nol menghasilkan banyak sinyal bolak-balik, dan tiap sinyal membayar biaya.",
        pane=PANE_OWN,
        params=(ParamSpec("lookback", "Lookback (candle)", 168, INT, 1, MAX_PERIOD, "Jarak pembanding ke belakang."),),
        function=_momentum,
        warmup=lambda p: int(p["lookback"]),
        levels=(Level(0.0, "0"),),
    )
)
register(
    ChartIndicator(
        key="aggression",
        name="Aggression z-score",
        group="Order flow",
        use="Seberapa tidak biasa selisih beli agresif dan jual agresif (delta) candle ini dibanding N candle "
        "terakhir.",
        read="Di atas ambang: lonjakan beli agresif. Di bawah minus ambang: lonjakan jual agresif. Sekitar nol: "
        "biasa saja.",
        limits="Lonjakan agresi tidak selalu menggerakkan harga (bisa diserap order pasif). Delta dihitung dari "
        "kolom taker buy candle; kosong bila kolom itu tidak ada.",
        pane=PANE_OWN,
        params=(
            ParamSpec("lookback", "Lookback (candle)", 100, INT, 10, MAX_PERIOD, "Jumlah candle pembanding."),
            ParamSpec("spike_threshold", "Ambang lonjakan", 3.0, FLOAT, 0.5, 20, "Garis batas di panel. Bawaan 3."),
        ),
        function=_aggression,
        warmup=lambda p: int(p["lookback"]),
        levels=(Level(0.0, "0"),),
        level_fn=lambda p: (
            Level(float(p["spike_threshold"]), "lonjakan beli"),
            Level(-float(p["spike_threshold"]), "lonjakan jual"),
        ),
        short=lambda p: f"{int(p['lookback'])}",
    )
)
register(
    ChartIndicator(
        key="delta",
        name="Volume delta",
        group="Order flow",
        use="Volume beli agresif dikurangi volume jual agresif per candle, sebagai batang di panel sendiri.",
        read="Batang hijau: pembeli agresif lebih banyak. Batang merah: penjual agresif lebih banyak.",
        limits="Dari kolom taker buy candle, bukan tiap transaksi. Delta besar tanpa gerak harga berarti agresi itu "
        "diserap.",
        pane=PANE_OWN,
        kind=KIND_SERIES,
        single=True,
    )
)
register(
    ChartIndicator(
        key="cvd",
        name="CVD (delta kumulatif)",
        group="Order flow",
        use="Jumlah berjalan volume beli agresif dikurangi volume jual agresif, sebagai candle di panel sendiri "
        "(seperti di tab Research). Menunjukkan sisi mana yang lebih agresif sepanjang session, bukan hanya di "
        "satu candle.",
        read="Satu candle CVD = satu candle chart: buka = CVD di awal candle, tutup = CVD di akhirnya, sumbu = "
        "titik tertinggi dan terendah yang dicapai di dalam candle itu. Candle hijau (naik): pembeli agresif "
        "lebih banyak. Candle merah (turun): penjual agresif lebih banyak. Harga naik tetapi CVD turun (atau "
        "sebaliknya) = divergensi: gerak harga tidak didukung sisi yang agresif.",
        limits="Dari kolom taker buy candle 1 menit (sisi agresor yang dicatat bursa), digabung ke timeframe chart. "
        "Sumbu candle dihitung dari candle 1 menit; bila candle 1 menitnya tidak ada (mis. timeframe chart 1 menit, "
        "atau sesi live tanpa candle dasar 1 menit), candle CVD digambar tanpa sumbu. Dengan reset per session, "
        "nol ada di 08.00 WITA. Tanpa reset, nol ada di candle pertama yang dimuat, jadi baca bentuknya, bukan "
        "angkanya.",
        pane=PANE_OWN,
        params=(
            ParamSpec(
                "reset",
                "Reset per session",
                True,
                BOOL,
                hint="Nyala: hitungan mulai dari nol tiap 08.00 WITA. Mati: terus menumpuk sepanjang layar.",
            ),
        ),
        function=_cvd,
        single=True,
        short=lambda p: "per session" if p["reset"] else "tanpa reset",
    )
)
register(
    ChartIndicator(
        key="open_interest",
        name="Open interest (futures)",
        group="Order flow",
        use="Jumlah kontrak futures yang masih terbuka, sebagai garis di panel sendiri. Dipakai untuk mempelajari "
        "apakah sebuah gerak harga disertai posisi baru (OI naik) atau penutupan posisi (OI turun).",
        read="OI naik: ada posisi baru yang dibuka. OI turun: posisi ditutup atau dilikuidasi. Harga bergerak "
        "sambil OI naik = gerak itu ditopang posisi baru; harga bergerak sambil OI turun = gerak itu berasal dari "
        "posisi yang keluar. Bandingkan bentuk garis dengan candle di atasnya.",
        limits="Dari arsip publik Binance, satu potret tiap 5 menit: chart di bawah 5 menit mengulang angka yang "
        "sama, dan potret yang hilang di arsip membuat garis terputus (tidak ditambal). Tiap kontrak punya satu "
        "long dan satu short, jadi OI tidak mengatakan sisi mana yang masuk. Hanya ada untuk futures, mulai 1 Sep "
        "2020, dan harus diunduh dulu. Belum pernah diuji sebagai sinyal; hanya untuk dilihat.",
        pane=PANE_OWN,
        params=(
            ParamSpec(
                "usdt",
                "Tampilkan dalam USDT",
                False,
                BOOL,
                hint="Mati: jumlah koin (tidak ikut naik turun karena harga). Nyala: nilai dalam USDT.",
            ),
        ),
        function=_open_interest,
        single=True,
        short=lambda p: "USDT" if p["usdt"] else "koin",
    )
)
register(
    ChartIndicator(
        key="oi_change",
        name="Perubahan open interest",
        group="Order flow",
        use="Perubahan open interest futures dibanding N candle sebelumnya, dalam persen. Memudahkan melihat "
        "candle mana yang disertai lonjakan posisi baru atau penutupan posisi besar.",
        read="Di atas 0: posisi terbuka bertambah dalam N candle terakhir. Di bawah 0: berkurang. Turun tajam "
        "saat harga bergerak cepat sering berarti likuidasi atau stop yang kena.",
        limits="Dihitung dari jumlah koin, bukan USDT, supaya perubahan harga tidak ikut terhitung. Kosong bila "
        "salah satu dari dua potret pembandingnya hilang di arsip. Di chart di bawah 5 menit sebagian besar "
        "candle bernilai 0 karena potret hanya ada tiap 5 menit. Belum pernah diuji sebagai sinyal.",
        pane=PANE_OWN,
        params=(_period("Pembanding (candle)", 1, "Dibanding berapa candle sebelumnya. Bawaan 1."),),
        function=_oi_change,
        warmup=lambda p: int(p["period"]),
        levels=(Level(0.0, "0"),),
        single=True,
    )
)
register(
    ChartIndicator(
        key="long_short_ratio",
        name="Rasio long/short (futures)",
        group="Order flow",
        use="Perbandingan akun atau posisi long terhadap short di futures Binance, di panel sendiri. Untuk melihat "
        "ke sisi mana trader condong, dan apakah trader besar berbeda dari kebanyakan akun.",
        read='Di atas 1: lebih banyak long daripada short. Di bawah 1: lebih banyak short. "Trader besar" = 20% '
        'akun dengan saldo margin terbesar. "akun" menghitung jumlah akun (tiap akun sekali), "posisi" '
        'menghitung besar posisi. "Semua akun" = jumlah akun long dibagi akun short di seluruh bursa.',
        limits="Ini bukan long dibanding short seluruh pasar: tiap kontrak selalu punya satu long dan satu short, "
        "jadi rasio ini hanya mengatakan sisi mana yang dipegang lebih banyak AKUN atau oleh trader BESAR. Dari "
        "arsip yang sama dengan open interest (potret 5 menit, unduh dengan `python scripts/sync_open_interest.py`); "
        "sekitar 14% potret trader besar kosong di arsip, dan garis terputus di sana. Belum pernah diuji sebagai "
        "sinyal.",
        pane=PANE_OWN,
        params=(
            ParamSpec("top_accounts", "Trader besar, akun", True, BOOL, hint="Rasio jumlah akun trader besar."),
            ParamSpec("top_positions", "Trader besar, posisi", True, BOOL, hint="Rasio besar posisi trader besar."),
            ParamSpec("all_accounts", "Semua akun", True, BOOL, hint="Rasio jumlah akun seluruh trader."),
        ),
        function=_long_short_ratio,
        levels=(Level(1.0, "1"),),
        dashed=("Semua akun",),
        single=True,
    )
)
register(
    ChartIndicator(
        key="taker_ratio",
        name="Rasio taker beli/jual",
        group="Order flow",
        use="Volume beli agresif dibagi volume jual agresif, di panel sendiri. Bentuk rasio dari Volume delta.",
        read="Di atas 1: pembeli agresif (yang mengambil harga jual) lebih banyak daripada penjual agresif pada "
        "candle itu. Di bawah 1: sebaliknya. Periode di atas 1 menjumlahkan beberapa candle dulu supaya lebih halus.",
        limits="Dihitung dari kolom taker buy candle, bukan dari arsip, supaya benar untuk timeframe berapa pun; "
        "untuk candle 5 menit angkanya cocok dengan kolom rasio taker di arsip metrics (selisih median 0, terbesar "
        "0,08 pada dua hari yang dicek). Rasio bisa sangat besar "
        "pada candle bervolume kecil. Belum pernah diuji sebagai sinyal.",
        pane=PANE_OWN,
        params=(_period("Periode (candle)", 1, "Jumlah candle yang dijumlahkan. Bawaan 1 = candle itu saja."),),
        function=_taker_ratio,
        warmup=lambda p: int(p["period"]),
        levels=(Level(1.0, "1"),),
    )
)
register(
    ChartIndicator(
        key="gex",
        name="Gamma exposure (opsi Binance)",
        group="Order flow",
        use="Taksiran gamma exposure dari opsi BTC di Binance, di panel sendiri. Untuk mempelajari apakah "
        "gerak harga berbeda saat net GEX positif dan saat negatif.",
        read="Net GEX = GEX call dikurangi GEX put, dalam juta USDT per gerak harga 1%. Menurut teorinya, net "
        "positif berarti lindung nilai dealer cenderung meredam gerak, net negatif cenderung memperbesar gerak. "
        "Total GEX (garis putus-putus) = call ditambah put: besar posisi opsi tanpa anggapan arah.",
        limits="Riwayat: arsip Binance 18 Mei sampai 23 Okt 2023 (per jam, 12 hari tanpa berkas), lalu hanya "
        "potret yang kamu kumpulkan sendiri dengan `python scripts/collect_option_gex.py`; di antaranya kosong. "
        "Tanda net GEX adalah KONVENSI (anggapan dealer memegang call dan menjual put), bukan "
        "posisi dealer yang teramati; untuk kripto anggapan itu belum terbukti. Binance hanya sebagian kecil "
        "pasar opsi BTC. Angka melonjak menjelang kedaluwarsa 16.00 WITA bila ada strike di dekat harga. Belum "
        "pernah diuji sebagai sinyal; `gamma_exposure` di Method Library tetap BLOCKED.",
        pane=PANE_OWN,
        params=(
            ParamSpec(
                "total",
                "Tampilkan total GEX",
                True,
                BOOL,
                hint="Nyala: garis kedua (call ditambah put), yang tidak bergantung pada anggapan arah dealer.",
            ),
        ),
        function=_gex,
        levels=(Level(0.0, "0"),),
        dashed=("Total GEX",),
        single=True,
        short=lambda p: "net dan total" if p["total"] else "net",
    )
)
register(
    ChartIndicator(
        key="gex_walls",
        name="Option walls (OI terbesar, opsi Binance)",
        group="Order flow",
        use="Dua garis di atas candle: strike dengan open interest call terbesar (call wall) dan strike dengan open "
        "interest put terbesar (put wall). Untuk mempelajari apakah harga bereaksi di strike yang posisinya paling "
        "besar.",
        read="Call wall di atas harga sering dibaca sebagai calon penahan naik, put wall di bawah harga sebagai "
        "calon penahan turun. Garis berpindah saat strike terbesar berganti, biasanya sesudah kedaluwarsa. Wall "
        "bisa jauh dari harga (di arsip 2023 jarak median 10% untuk call dan 4,6% untuk put).",
        limits="Riwayat: arsip Binance 18 Mei sampai 23 Okt 2023, lalu hanya potret yang kamu kumpulkan sendiri. "
        "Dihitung dari opsi Binance saja, yang hanya sebagian kecil pasar opsi BTC, jadi strike terbesar di sini "
        "belum tentu strike terbesar di pasar. Open interest tidak mengatakan siapa yang membeli dan siapa yang "
        "menjual. Wall menurut GEX terbesar dibuang karena di arsip itu call dan put jatuh di strike yang sama "
        "pada 53,8% potret (strike terdekat dengan harga). Belum pernah diuji sebagai sinyal.",
        params=(
            ParamSpec(
                "max_distance",
                "Jarak terjauh dari harga (%)",
                25.0,
                FLOAT,
                1.0,
                100.0,
                "Wall yang lebih jauh dari ini tidak digambar, supaya skala harga tidak melebar. Di arsip 2023, "
                "14% potret put wall berjarak lebih dari 20%. Isi 100 untuk menggambar semuanya.",
            ),
        ),
        function=_gex_walls,
        short=lambda p: f"maks {float(p['max_distance']):g}%",
        dashed=("Put wall",),
        single=True,
    )
)
register(
    ChartIndicator(
        key=GEX_STRIKES,
        name="Gamma per strike (opsi Binance)",
        group="Order flow",
        use="Profil gamma exposure per strike di sisi kanan chart: satu batang mendatar di tiap harga strike. Untuk "
        "melihat di strike mana gamma menumpuk pada satu saat, bukan hanya jumlahnya sepanjang waktu.",
        read="Batang hijau ke kanan = net GEX positif di strike itu (GEX call lebih besar), merah ke kiri = negatif "
        "(GEX put lebih besar). Satuan: juta USDT per gerak harga 1%. Batang terpanjang selalu selebar kolomnya, "
        "jadi baca besarnya dari angka di judul. Garis putus-putus = harga acuan opsi saat potret. Yang digambar "
        "adalah potret untuk candle di bawah kursor; tanpa kursor, candle terakhir di layar yang punya potret. "
        "Jumlah semua batang = net GEX di indikator Gamma exposure.",
        limits="Riwayat: arsip Binance 18 Mei sampai 23 Okt 2023 (per jam), lalu hanya potret yang kamu kumpulkan "
        "sendiri. Potret dipakai oleh candle yang tutup sesudah potret itu diambil, tidak pernah sebaliknya. Tanda "
        "hijau dan merah adalah KONVENSI (anggapan dealer memegang call dan menjual put), bukan posisi dealer yang "
        "teramati. Binance hanya sebagian kecil pasar opsi BTC, jadi bentuknya bisa berbeda dari situs yang memakai "
        "bursa lain. Satuan di situs saham (saham per gerak 1 dolar) tidak sama dengan di sini. Belum pernah diuji "
        "sebagai sinyal.",
        kind=KIND_STRIKES,
        params=(
            ParamSpec(
                "span",
                "Jarak strike terjauh dari harga (%)",
                15.0,
                FLOAT,
                1.0,
                100.0,
                "Strike yang lebih jauh dari ini tidak digambar. Strike di luar layar harga juga tidak terlihat.",
            ),
            ParamSpec(
                "width",
                "Lebar kolom (% lebar chart)",
                22.0,
                FLOAT,
                5.0,
                60.0,
                "Lebar seluruh kolom profil di sisi kanan; setengahnya untuk batang positif, setengahnya negatif.",
            ),
            ParamSpec(
                "split",
                "Pisahkan call dan put",
                False,
                BOOL,
                hint="Nyala: tiap strike punya dua batang, GEX call (hijau, ke kanan) dan GEX put (merah, ke kiri), "
                "bukan selisihnya. Tampilan ini tidak bergantung pada anggapan arah dealer.",
            ),
            ParamSpec(
                "fit",
                "Lebarkan skala harga",
                False,
                BOOL,
                hint="Nyala: skala harga melebar sampai strike terendah dan tertinggi terlihat, jadi candle tampak "
                "lebih pendek. Mati: skala mengikuti candle dan hanya strike di dalam layar yang terlihat.",
            ),
        ),
        short=lambda p: f"maks {float(p['span']):g}%" + (" call dan put" if p["split"] else " net"),
        single=True,
    )
)
register(
    ChartIndicator(
        key="volume",
        name="Volume",
        group="Order flow",
        use="Volume transaksi per candle, sebagai batang di dasar panel harga.",
        read="Batang tinggi: candle itu ramai. Warna mengikuti arah candle.",
        limits="Tidak membedakan pembeli dan penjual agresif; untuk itu pakai Volume delta.",
        kind=KIND_SERIES,
        single=True,
    )
)
register(
    ChartIndicator(
        key="vp",
        name="Volume Profile harian",
        group="Profil",
        use="Volume yang terjadi di tiap baris harga selama satu hari. Menunjukkan di harga mana pasar paling "
        "banyak bertransaksi.",
        read="Batang terpanjang = POC (harga paling ramai). Value area (VAH sampai VAL) = rentang berisi 70% volume. "
        "Hijau = volume dari candle naik, merah = dari candle turun.",
        limits=_PROFILE_LIMITS,
        kind=KIND_PROFILE,
        params=_PROFILE_PARAMS,
        single=True,
        short=lambda p: f"{int(p['ticks_per_row'])} tick · VA {int(p['va_percent'])}%",
    )
)
register(
    ChartIndicator(
        key="tpo",
        name="TPO harian",
        group="Profil",
        use="Berapa blok 30 menit yang menyentuh tiap baris harga selama satu hari. Menunjukkan di harga mana pasar "
        "paling lama berada.",
        read="Batang terpanjang = POC (harga paling lama dikunjungi). Value area = rentang berisi 70% TPO.",
        limits=_PROFILE_LIMITS,
        kind=KIND_PROFILE,
        params=_PROFILE_PARAMS,
        single=True,
        short=lambda p: f"{int(p['ticks_per_row'])} tick · VA {int(p['va_percent'])}%",
    )
)
_RANGE_PROFILE = "Profil"
_RANGE_FOOTPRINT = "Footprint"
_RANGE_SOURCE = "Sumber volume"
_SESSION_LINES = "Garis developing dan median"
_SESSION_LAYOUT = "Tata letak"
MAX_GAP_BARS = 50  # jarak antar session paling lebar, dalam candle (harus di bawah 60 detik; lihat chart JS)
_RANGE_PARAMS = (
    replace(_PROFILE_PARAMS[0], group=_RANGE_PROFILE),
    replace(_PROFILE_PARAMS[1], group=_RANGE_PROFILE),
    ParamSpec(
        "vp",
        "Volume total (batang kanan)",
        True,
        BOOL,
        hint="Batang ke kanan dari garis tegak: volume total tiap baris harga.",
        group=_RANGE_PROFILE,
    ),
    ParamSpec(
        "delta",
        "Delta (batang kiri)",
        True,
        BOOL,
        hint="Batang ke kiri dari garis tegak: volume sisi Bull dikurangi sisi Bear tiap baris. Hijau = Bull "
        "lebih besar, merah = Bear lebih besar.",
        group=_RANGE_PROFILE,
    ),
    ParamSpec("tpo", "TPO", False, BOOL, hint="Gambar TPO rentang ini di sisi kanan rentang.", group=_RANGE_PROFILE),
    replace(_PROFILE_PARAMS[2], group=_RANGE_PROFILE),
    ParamSpec(
        "fp_segment",
        "Footprint segment (tiap candle)",
        False,
        BOOL,
        hint="Angka Bear | Bull per baris harga di tiap candle dalam rentang. Baru terlihat saat chart diperbesar "
        "sampai candle cukup lebar.",
        group=_RANGE_FOOTPRINT,
    ),
    ParamSpec(
        "fp_ticks",
        "Tick per baris segment",
        1000,
        INT,
        1,
        100_000,
        "Tinggi baris footprint tiap candle dalam tick. 1000 = baris setinggi 100 USDT.",
        _RANGE_FOOTPRINT,
    ),
    ParamSpec(
        "fp_session",
        "Footprint session (seluruh rentang)",
        False,
        BOOL,
        hint="Satu tabel Bear | Bull per baris harga untuk seluruh rentang, digambar tepat di kanan rentang.",
        group=_RANGE_FOOTPRINT,
    ),
    ParamSpec(
        "fp_session_ticks",
        "Tick per baris session",
        1000,
        INT,
        1,
        100_000,
        "Tinggi baris footprint session dalam tick. Diperbesar otomatis bila rentang menjadi terlalu banyak baris.",
        _RANGE_FOOTPRINT,
    ),
    ParamSpec(
        "imb_pct",
        "Threshold imbalance (%)",
        300,
        INT,
        100,
        10_000,
        "Satu sisi ditandai bila volumenya minimal sekian persen dari sisi lawan di baris sebelahnya (diagonal). "
        "300 = tiga kali lipat.",
        _RANGE_FOOTPRINT,
    ),
    ParamSpec(
        "trades",
        "Pakai data transaksi (aggTrades) bila ada",
        True,
        BOOL,
        hint="Nyala: untuk tanggal yang berkas aggTrades-nya sudah diunduh, volume, delta, dan footprint dihitung "
        "dari tiap transaksi (Bull = pembeli agresif, Bear = penjual agresif). Tanggal lain tetap dari candle 1 "
        "menit. Mati: semuanya dari candle 1 menit. Sumber yang dipakai ditulis di legenda.",
        group=_RANGE_SOURCE,
    ),
)
_SOURCE_LIMIT = (
    "Sumber volume: bila berkas transaksi (aggTrades) tanggal itu sudah diunduh dan saklarnya nyala, volume per "
    "baris, delta, dan footprint dihitung dari tiap transaksi, dan Bull dan Bear = pembeli agresif dan penjual "
    "agresif. Bila berkasnya tidak ada (atau tidak cocok dengan candle), dihitung dari candle 1 menit dan Bull dan "
    "Bear = arah candle 1 menit (naik = Bull, turun = Bear), jadi delta dan footprint saat itu perkiraan. Legenda "
    "menulis sumber yang dipakai. Hitungan pertama satu hari dari transaksi butuh beberapa detik. "
)
# Profil session: sama dengan profil rentang, ditambah tick TPO sendiri (di tab Research tiap indikator punya
# tick per baris sendiri). Bawaannya sama dengan tick Volume Profile, jadi satu hitungan cukup untuk keduanya.
_SESSION_PARAMS = (
    *_RANGE_PARAMS[:5],
    ParamSpec(
        "tpo_ticks",
        "Tick per baris TPO",
        200,
        INT,
        1,
        100_000,
        "Tinggi satu baris TPO dalam tick. Boleh berbeda dari tick Volume Profile; bila berbeda, TPO dihitung "
        "sendiri dan garis levelnya ikut memakai baris TPO.",
        _RANGE_PROFILE,
    ),
    *_RANGE_PARAMS[5:-1],
    ParamSpec(
        "imb_zone",
        "Zona imbalance di chart",
        False,
        BOOL,
        hint="Kotak di chart pada baris harga yang imbalance, dari blok 30 menit tempat imbalance terbentuk sampai "
        "blok tempat imbalance itu hilang (atau akhir session). Merah = Bear, hijau = Bull. Memakai tick per baris "
        "footprint session dan threshold imbalance.",
        group=_RANGE_FOOTPRINT,
    ),
    ParamSpec(
        "fp_dynamic",
        "Footprint dinamis (lebar sel mengikuti volume)",
        False,
        BOOL,
        hint="Mati (Statis): tiap sel footprint berupa kotak penuh, besar volume dibaca dari kepekatan warna. Nyala "
        "(Dinamis, gaya TradingView): lebar sel mengikuti volumenya dibanding sel terbesar, baris POC putih penuh. "
        "Angkanya sama; hanya cara gambarnya yang berbeda.",
        group=_RANGE_FOOTPRINT,
    ),
    _RANGE_PARAMS[-1],  # sumber volume (data transaksi)
    ParamSpec(
        "dev_vp",
        "Developing Volume Profile",
        False,
        BOOL,
        hint="Garis POC, VAH, dan VAL Volume Profile yang berjalan: nilainya sampai tiap candle ditutup.",
        group=_SESSION_LINES,
    ),
    ParamSpec(
        "dev_vp_bull",
        "Developing Volume Profile Bull",
        False,
        BOOL,
        hint="Garis POC, VAH, dan VAL yang berjalan dari volume sisi Bull saja (sama dengan Developing Bullish di tab "
        "Research). Kosong selama session itu belum punya volume sisi Bull.",
        group=_SESSION_LINES,
    ),
    ParamSpec(
        "dev_vp_bear",
        "Developing Volume Profile Bear",
        False,
        BOOL,
        hint="Garis POC, VAH, dan VAL yang berjalan dari volume sisi Bear saja (sama dengan Developing Bearish di tab "
        "Research). Kosong selama session itu belum punya volume sisi Bear.",
        group=_SESSION_LINES,
    ),
    ParamSpec(
        "dev_tpo",
        "Developing TPO",
        False,
        BOOL,
        hint="Garis POC, VAH, dan VAL TPO yang berjalan: nilainya sampai tiap candle ditutup.",
        group=_SESSION_LINES,
    ),
    ParamSpec(
        "median",
        "Median session",
        False,
        BOOL,
        hint="Garis datar di tengah rentang harga session: (High - Low) / 2 + Low.",
        group=_SESSION_LINES,
    ),
    ParamSpec(
        "dev_median",
        "Developing median",
        False,
        BOOL,
        hint="Median yang berjalan: (High - Low) / 2 + Low dari awal session sampai tiap candle ditutup.",
        group=_SESSION_LINES,
    ),
    ParamSpec(
        "open_line",
        "Garis open session",
        False,
        BOOL,
        hint="Garis putus-putus mendatar di harga buka tiap session (08.00 WITA). Hijau bila harga penutupan session "
        "itu (session berjalan: harga saat ini) di atas atau sama dengan harga bukanya, merah bila di bawahnya. "
        "Tidak butuh candle 1 menit dan tetap digambar walau TPO dan Volume Profile dimatikan.",
        group=_SESSION_LINES,
    ),
    ParamSpec(
        "gap",
        "Beri jarak antar session",
        False,
        BOOL,
        hint="Mati (Menyatu): profil digambar di atas candle seperti biasa. Nyala (Berjarak): di awal dan di akhir "
        "tiap session disisipkan ruang kosong, dan Volume Profile, Delta, TPO, serta tabel footprint session "
        "digambar di ruang itu sehingga tidak menutup candle.",
        group=_SESSION_LAYOUT,
    ),
    ParamSpec(
        "gap_bars",
        "Lebar jarak (candle)",
        12,
        INT,
        2,
        MAX_GAP_BARS,
        "Lebar ruang kosong untuk TIAP bagian profil yang menyala, dalam jumlah candle: Volume Profile dan Delta "
        "satu bagian, TPO satu bagian, tabel footprint session dua kali lebih lebar. Perbesar bila profil terlihat "
        "sempit atau angka footprint belum muat.",
        _SESSION_LAYOUT,
    ),
    ParamSpec(
        "gap_lanes_end",
        "Volume Profile dan Delta di akhir session",
        False,
        BOOL,
        hint="Hanya untuk mode Berjarak. Mati (Awal): Volume Profile dan Delta digambar di ruang kosong sebelum "
        "candle pertama session. Nyala (Akhir): di ruang kosong sesudah candle terakhirnya.",
        group=_SESSION_LAYOUT,
    ),
    ParamSpec(
        "gap_tpo_end",
        "TPO di akhir session",
        True,
        BOOL,
        hint="Hanya untuk mode Berjarak. Mati (Awal): TPO digambar di ruang kosong sebelum candle pertama session. "
        "Nyala (Akhir): di ruang kosong sesudah candle terakhirnya.",
        group=_SESSION_LAYOUT,
    ),
    ParamSpec(
        "gap_fp_end",
        "Footprint session di akhir session",
        True,
        BOOL,
        hint="Hanya untuk mode Berjarak. Mati (Awal): tabel footprint session digambar di ruang kosong sebelum candle "
        "pertama session. Nyala (Akhir): di ruang kosong sesudah candle terakhirnya.",
        group=_SESSION_LAYOUT,
    ),
)
# Mode Berjarak: saklar posisi tiap bagian profil session (nyala = akhir session), dan lebar tiap bagian dalam
# kelipatan "Lebar jarak". Pembagian yang sama dipakai chart (`GAP_SHARE` di assets/numora_live_chart.js).
GAP_POSITION = {"fp": "gap_fp_end", "tpo": "gap_tpo_end", "lanes": "gap_lanes_end"}
GAP_SHARE = {"fp": 2, "tpo": 1, "lanes": 1}
# Teks bersama dock Simulasi dan dock live (halaman Execution), supaya kedua chart menjelaskan hal yang sama.
# Saklar profil session yang ditampilkan sebagai pilihan dua keadaan: (teks saat mati, teks saat nyala).
SESSION_CHOICES = {
    "fp_dynamic": ("Statis", "Dinamis"),
    "gap": ("Menyatu", "Berjarak"),
    "gap_lanes_end": ("Awal", "Akhir"),
    "gap_tpo_end": ("Awal", "Akhir"),
    "gap_fp_end": ("Awal", "Akhir"),
}
FP_STYLE_NOTE = (
    "Statis: tiap sel kotak penuh, besar volume dibaca dari kepekatan warna, POC kuning. Dinamis (gaya TradingView, "
    "sama dengan tab Research): lebar sel mengikuti volumenya dibanding sel terbesar, Bear tumbuh ke kiri dan Bull "
    "ke kanan, baris POC putih. Angkanya sama; hanya cara gambarnya yang berbeda."
)
LAYOUT_NOTE = (
    "Menyatu: profil digambar di atas candle (tampilan lama). Berjarak: tiap bagian profil mendapat ruang kosong "
    "sendiri selebar angka di atas (tabel footprint dua kali lebih lebar karena berisi angka), jadi tidak ada yang "
    "bertumpuk dengan candle. Posisi tiap bagian bisa dipilih: Awal = sebelum candle pertama session, Akhir = "
    "sesudah candle terakhirnya. Bila awal session sudah tergulir keluar layar, bagian yang di Awal ditempel di "
    "tepi kiri layar di atas latar gelap supaya tetap terbaca. Session terakhir memakai ruang kosong di kanan "
    "chart untuk bagian yang di Akhir. Bila profil terlihat sempit, perbesar lebar jarak atau zoom chart. Jarak "
    "ini hanya tampilan: tidak ada candle atau waktu yang ditambahkan ke data."
)
DEV_SIDE_NOTE = (
    "Developing Bull dan Bear: garis POC, VAH, VAL berjalan yang dihitung dari volume satu sisi saja (hitungan tab "
    "Research). Kegunaan: melihat di harga mana pembeli dan penjual masing-masing paling aktif sepanjang session. "
    "Cara baca: POC oranye (Bull garis utuh, Bear putus-putus), VAH Bull hijau, VAH Bear merah, VAL ungu. "
    "Batasan: kosong selama sisi itu belum punya volume, dan selalu dihitung dari candle 1 menit. Hanya gambaran, "
    "bukan sinyal yang teruji."
)
PROFILE_KEYS = ("vp", "tpo", "range", "session")  # indikator profil: settingnya tidak ikut setting bernama

register(
    ChartIndicator(
        key="range",
        name="Profil rentang (seret di chart)",
        group="Profil",
        use="Volume Profile, delta, TPO, dan footprint untuk rentang waktu yang kamu tarik sendiri di chart, seperti "
        "Fixed Range Volume Profile di TradingView. Tata letaknya sama dengan tab Research: delta di kiri, volume "
        "total di kanan.",
        read="Pilih, lalu seret dari candle awal ke candle akhir. Dari garis tegak di kiri rentang: batang ke kanan "
        "= volume total (kuning = POC, hijau tua = value area), batang ke kiri = delta (hijau = sisi Bull lebih "
        "besar, merah = sisi Bear lebih besar). Footprint: kiri = Bear, kanan = Bull; makin pekat makin besar, "
        "tepi terang atau bintang = imbalance. Seret tepi kiri atau kanan untuk mengubah rentang, seret batang "
        "judul untuk memindahkan.",
        limits=_SOURCE_LIMIT + "Rentang lebih dari 24 jam = gabungan potongan 24 jam. Paling panjang 92 hari. Bila "
        "rentang "
        "menjadi lebih dari 800 baris harga, tick per baris diperbesar otomatis dan ditulis di legenda. Footprint "
        "segment hanya untuk rentang sampai 300 candle.",
        kind=KIND_RANGE,
        params=_RANGE_PARAMS,
        short=lambda p: f"{int(p['ticks_per_row'])} tick · VA {int(p['va_percent'])}%",
    )
)
register(
    ChartIndicator(
        key="session",
        name="Profil session (tata letak Research)",
        group="Profil",
        use="Volume Profile, delta, TPO, dan footprint untuk TIAP session di layar (session = 08.00 WITA sampai 08.00 "
        "WITA esok hari), otomatis, dengan tata letak tab Research: delta di kiri, volume total di kanan. Tidak "
        "perlu menyeret rentang satu per satu.",
        read="Dari garis tegak di awal tiap session: batang ke kanan = volume total (kuning = POC, hijau tua = value "
        "area), batang ke kiri = delta (hijau = sisi Bull lebih besar, merah = sisi Bear lebih besar). TPO di sisi "
        "kanan session. Footprint: kiri = Bear, kanan = Bull; makin pekat makin besar, tepi terang atau bintang = "
        "imbalance. Garis developing = garis berundak yang mengikuti POC, VAH, VAL, atau median dari candle ke "
        "candle: garis yang lama datar berarti level itu bertahan, garis yang melompat berarti nilai pindah. Zona "
        "imbalance = kotak merah (Bear) atau hijau (Bull) pada baris harga yang satu sisinya jauh lebih besar. Garis "
        "open session = garis putus-putus di harga buka session: hijau bila harga penutupan session itu (session "
        "berjalan: harga saat ini) di atas atau sama dengan harga bukanya, merah bila di bawahnya. Developing Bull "
        "dan Bear = garis developing dari volume satu sisi saja. Footprint dinamis = lebar sel mengikuti volume "
        "(statis = kepekatan warna). Beri jarak antar session = profil digambar di ruang kosong sesudah tiap "
        "session, tidak di atas candle.",
        limits=_SOURCE_LIMIT + "Paling banyak 31 session terakhir di layar. Session di tepi kanan layar dihitung "
        "sampai candle terakhir di layar, jadi belum tentu satu hari penuh. Footprint segment hanya untuk session "
        "yang berisi sampai 300 candle chart. Garis developing = nilai POC, VAH, VAL, atau median yang SUDAH "
        "terbentuk sampai candle itu ditutup (tidak memakai data sesudahnya); garis developing Volume Profile selalu "
        "dihitung dari candle 1 menit, jadi ujung kanannya bisa sedikit berbeda dari garis level bila sumbernya "
        "transaksi. Zona imbalance digambar mulai awal blok 30 menit tempat imbalance terbentuk, padahal baru pasti "
        "di akhir blok itu, dan paling banyak 400 zona per session. Jarak antar session hanya tampilan (slot kosong "
        "di sumbu waktu, bukan candle), tidak dipakai di panel per jam dan per menit, dan bila ruangnya sempit angka "
        "footprint session tidak ditulis.",
        kind=KIND_SESSION,
        params=_SESSION_PARAMS,
        single=True,
        short=lambda p: f"{int(p['ticks_per_row'])} tick · VA {int(p['va_percent'])}%",
    )
)
register(
    ChartIndicator(
        key="session_levels",
        name="Level session kemarin",
        group="Level",
        use="High, low, dan close session sebelumnya (session = 08.00 WITA sampai 08.00 WITA esok hari).",
        read="Garis mendatar sepanjang hari. Dipakai melihat apakah harga hari ini di atas atau di bawah rentang "
        "kemarin.",
        limits="Kosong bila session tepat sebelumnya tidak ada di data. Median berjalan memakai high dan low hari "
        "ini SAMPAI candle itu, jadi nilainya berubah sepanjang hari.",
        params=(
            ParamSpec(
                "median",
                "Median session berjalan",
                False,
                BOOL,
                hint="Tambah garis (High - Low) / 2 + Low session hari ini sampai candle itu.",
            ),
        ),
        function=_session_levels,
        warmup=lambda _: 0,
        short=lambda _: "",
    )
)

__all__ = [
    "BOOL",
    "CATALOG",
    "FLOAT",
    "GROUPS",
    "INT",
    "KIND_LINES",
    "KIND_PROFILE",
    "KIND_RANGE",
    "KIND_SERIES",
    "KIND_SESSION",
    "KIND_STRATEGY",
    "PANE_OWN",
    "PANE_PRICE",
    "PROFILE_KEYS",
    "ChartIndicator",
    "IndicatorError",
    "Level",
    "ParamSpec",
    "compute",
    "get",
    "listing",
    "register",
]
