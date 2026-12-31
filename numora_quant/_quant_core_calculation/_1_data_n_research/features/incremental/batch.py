"""Mode batch indikator M2: menghitung satu DataFrame candle sekaligus.

Setiap fungsi menerima DataFrame candle dan mengembalikan salinannya dengan kolom baru. Nilai pada baris t
hanya memakai baris sampai t (tanpa melihat masa depan).

Baru di M2: ATR, RSI, realized volatility, Donchian, level session. EMA dan VWAP memakai fungsi lama di
`features/_examples`. Bollinger dan Aggression z-score ditulis di sini dengan rumus yang sama dengan fungsi
lama, tetapi simpangan bakunya dihitung eksak (lihat `rolling_mean_std`); fungsi lamanya tidak diubah dan
tetap dipakai chart.

MANUAL MEMBUAT INDIKATOR (ringkas; lengkapnya di `docs/INDICATOR_MANUAL.md`, bergaya referensi Pine Script)
-----------------------------------------------------------------------------------------------------------
Alat berikut sudah diimpor di file ini, dengan nama yang meniru Pine:

    ta          ta.sma, ta.ema, ta.rma, ta.wma, ta.stdev, ta.highest, ta.lowest, ta.change, ta.roc, ta.tr,
                ta.atr, ta.rsi, ta.crossover, ta.crossunder, ta.cross, ta.cum, ta.barssince, ta.valuewhen,
                ta.pivothigh, ta.pivotlow, ta.nz, ta.na
    barstate    barstate.isfirst(df), islast, isconfirmed, isnew, ishistory, isrealtime, islastconfirmedhistory
    timeframe   timeframe.change(df, "D"), period_id, htf (candle timeframe besar tanpa melihat ke depan),
                in_minutes, of, time, time_close, hour, minute, dayofweek
    color       color.blue, ..., color.new(warna, transp), color.rgb(r, g, b, transp), color.where(syarat, a, b)
    inputs      inputs.int, inputs.float, inputs.bool  (isian di panel setting)
    indicator   dekorator pendaftar skrip; di dalam skrip `s` punya:
                s.plot, s.hline, s.fill, s.bgcolor, s.plotshape   (keluaran per candle)
                s.box, s.line, s.label, s.polyline                (objek gambar)

Contoh paling pendek (tulis di bagian "INDIKATOR BUATANMU" di bawah file ini, atau di berkas baru di
`features/custom/`):

    @indicator(
        "SMA ku",
        use="Rata-rata harga tutup N candle terakhir.",
        read="Harga di atas garis dan garis menanjak: tren naik.",
        limits="Selalu terlambat dari harga. Belum pernah diuji sebagai sinyal.",
        inputs=(inputs.int("period", 20, "Periode", minval=2),),
        warmup=lambda p: p["period"],
    )
    def sma_ku(s):
        rata = ta.sma(s.close, s.inputs["period"])
        s.plot(rata, "SMA", color.orange)
        s.plotshape(ta.crossover(s.close, rata), style="triangleup", location="belowbar", color=color.teal)

Setelah aplikasi dijalankan ulang, "SMA ku" muncul di Strategy > Simulasi > Indikator, kelompok "Skrip".

Tiga hal yang berbeda dari Pine:
1. Skrip dijalankan SEKALI untuk seluruh tabel candle. `s.close` adalah deret; candle sebelumnya =
   `s.close.shift(1)`, bukan `close[1]`.
2. Nilai di candle t hanya boleh memakai candle sampai t. `shift(-1)` dan `transform("max")` per hari melihat ke
   depan dan ditolak tes. Objek gambar (box, line, label, polyline) boleh bergantung pada ujung data.
3. Skrip hanya untuk DILIHAT di chart Simulasi. Backtest dan engine live tidak membacanya.

Lima skrip contoh yang bisa disalin: `features/kit/examples.py`.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..kit import barstate, color, indicator, inputs, ta, timeframe  # noqa: F401  (alat membuat indikator)
from ..kit._numeric import rolling_mean_std, true_range, wilder_rsi
from ..kit._numeric import wilder as _wilder
from .bar import open_times_ms

HOUR_MS = 3_600_000
DAY_MS = 86_400_000


def bollinger(df: pd.DataFrame, *, period: int = 20, num_dev: float = 2.0) -> pd.DataFrame:
    """Bollinger Bands dari close, rumus sama dengan `_examples.bollinger` tetapi simpangan bakunya eksak.

    Kolom: `bb_mid` (rata-rata `period` close), `bb_upper` dan `bb_lower` (tengah +/- `num_dev` x simpangan
    baku), `bb_width` ((atas - bawah) / tengah). Mulai keluar sejak `max(2, period // 4)` candle.
    """
    out = df.copy()
    mid, std = rolling_mean_std(out["close"], period, max(2, period // 4))
    out["bb_mid"] = mid
    out["bb_upper"] = mid + num_dev * std
    out["bb_lower"] = mid - num_dev * std
    out["bb_width"] = (out["bb_upper"] - out["bb_lower"]) / mid.where(mid != 0.0)
    return out


def aggression_zscore(df: pd.DataFrame, *, lookback: int = 100, spike_threshold: float = 3.0) -> pd.DataFrame:
    """Aggression z-score, rumus sama dengan `registry._apply_aggression_zscore` tetapi simpangan bakunya eksak.

    delta = volume beli agresif - volume jual agresif. Kolom: `delta_zscore` ((delta - rata-rata) / simpangan
    baku pada `lookback` candle terakhir, termasuk candle ini), `is_buy_spike` (z >= ambang), `is_sell_spike`
    (z <= -ambang). Bila seluruh delta di jendela sama (mis. tidak ada transaksi), z-score kosong dan tanda mati.
    Tanpa kolom `taker_buy_base_asset_volume`, semuanya kosong.
    """
    out = df.copy()
    if "taker_buy_base_asset_volume" in out.columns:
        taker_buy = out["taker_buy_base_asset_volume"].astype("float64")
        delta = taker_buy - (out["volume"] - taker_buy)
    else:
        delta = pd.Series(np.nan, index=out.index)
    mean, std = rolling_mean_std(delta, lookback, max(10, lookback // 4))
    out["delta_zscore"] = (delta - mean) / std.where(std != 0.0)
    out["is_buy_spike"] = out["delta_zscore"] >= spike_threshold
    out["is_sell_spike"] = out["delta_zscore"] <= -spike_threshold
    return out


def atr(df: pd.DataFrame, *, period: int = 14) -> pd.DataFrame:
    """Average True Range (Wilder), dalam satuan harga.

    Kolom: `tr` (true range candle itu; candle pertama memakai high - low) dan `atr` (kosong sampai ada
    `period` candle).
    """
    out = df.copy()
    out["tr"] = true_range(out["high"], out["low"], out["close"])
    out["atr"] = _wilder(out["tr"], period)
    return out


def rsi(df: pd.DataFrame, *, period: int = 14) -> pd.DataFrame:
    """Relative Strength Index (Wilder), skala 0 sampai 100.

    Kolom `rsi` kosong sampai ada `period` perubahan harga. Bila harga tidak bergerak sama sekali, nilainya 50.
    """
    out = df.copy()
    out["rsi"] = wilder_rsi(out["close"], period)
    return out


def realized_vol(df: pd.DataFrame, *, window: int = 60) -> pd.DataFrame:
    """Realized volatility: simpangan baku log return per candle pada `window` candle terakhir.

    Kolom: `log_return` (ln close / close sebelumnya) dan `realized_vol` (satuan log per candle, tidak
    disetahunkan; kosong sampai ada `window` log return).
    """
    out = df.copy()
    out["log_return"] = np.log(out["close"] / out["close"].shift(1))
    _, out["realized_vol"] = rolling_mean_std(out["log_return"], window, window)
    return out


def donchian(df: pd.DataFrame, *, period: int = 20) -> pd.DataFrame:
    """Donchian channel: high tertinggi dan low terendah pada `period` candle terakhir, termasuk candle ini.

    Kolom: `dc_upper`, `dc_lower`, `dc_mid` (tengahnya). Untuk sinyal breakout, bandingkan close candle ini
    dengan nilai channel candle SEBELUMNYA, karena channel candle ini sudah memuat high dan low-nya sendiri.
    """
    out = df.copy()
    out["dc_upper"] = out["high"].rolling(window=period, min_periods=period).max()
    out["dc_lower"] = out["low"].rolling(window=period, min_periods=period).min()
    out["dc_mid"] = (out["dc_upper"] + out["dc_lower"]) / 2.0
    return out


def session_ids(df: pd.DataFrame, start_utc_hour: int = 0) -> pd.Series:
    """Nomor session tiap baris: jumlah hari sejak epoch, dengan hari dimulai pada `start_utc_hour` UTC."""
    times = open_times_ms(df)
    return (times - start_utc_hour * HOUR_MS) // DAY_MS


def session_stats(df: pd.DataFrame, *, start_utc_hour: int = 0) -> pd.DataFrame:
    """Level session berjalan dan session sebelumnya.

    Satu session = 24 jam mulai `start_utc_hour` UTC. Bawaan 0, yaitu 08.00 WITA sampai 08.00 WITA esok hari.

    Kolom session berjalan (sampai candle ini): `session_open`, `session_high`, `session_low`,
    `session_median` = (High - Low) / 2 + Low.
    Kolom session sebelumnya (sudah selesai): `prev_session_high`, `prev_session_low`, `prev_session_close`,
    `prev_session_median`. Kosong bila session tepat sebelumnya tidak ada di data.

    Session pertama di data bisa terpotong (data mulai di tengah session); nilainya dihitung dari candle
    yang ada saja.
    """
    out = df.copy()
    ids = session_ids(out, start_utc_hour).to_numpy()
    groups = out.groupby(ids, sort=False)
    out["session_open"] = groups["open"].transform("first")
    out["session_high"] = groups["high"].cummax()
    out["session_low"] = groups["low"].cummin()
    out["session_median"] = (out["session_high"] - out["session_low"]) / 2.0 + out["session_low"]

    done = groups.agg(high=("high", "max"), low=("low", "min"), close=("close", "last"))
    done.index = done.index + 1  # nilai session s menjadi "session sebelumnya" bagi session s + 1
    done["median"] = (done["high"] - done["low"]) / 2.0 + done["low"]
    lookup = pd.Series(ids, index=out.index)
    for column in ("high", "low", "close", "median"):
        out[f"prev_session_{column}"] = lookup.map(done[column])
    return out


# ====================================================================== INDIKATOR BUATANMU
# Tulis skrip indikatormu di bawah garis ini (di ATAS `__all__`). Manual ringkas ada di awal file ini; manual
# lengkap di docs/INDICATOR_MANUAL.md. Hapus tanda # pada contoh di bawah untuk mencobanya.
#
# @indicator(
#     "SMA ku",
#     use="Rata-rata harga tutup N candle terakhir.",
#     read="Harga di atas garis dan garis menanjak: tren naik.",
#     limits="Selalu terlambat dari harga. Belum pernah diuji sebagai sinyal.",
#     inputs=(inputs.int("period", 20, "Periode", minval=2),),
#     warmup=lambda p: p["period"],
# )
# def sma_ku(s):
#     rata = ta.sma(s.close, s.inputs["period"])
#     s.plot(rata, "SMA", color.orange)
#     s.plotshape(ta.crossover(s.close, rata), style="triangleup", location="belowbar", color=color.teal)


__all__ = [
    "DAY_MS",
    "HOUR_MS",
    "aggression_zscore",
    "atr",
    "bollinger",
    "donchian",
    "realized_vol",
    "rolling_mean_std",
    "rsi",
    "session_ids",
    "session_stats",
]
