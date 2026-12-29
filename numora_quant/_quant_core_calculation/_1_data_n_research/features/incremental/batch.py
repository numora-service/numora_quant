"""Mode batch indikator M2: menghitung satu DataFrame candle sekaligus.

Setiap fungsi menerima DataFrame candle dan mengembalikan salinannya dengan kolom baru. Nilai pada baris t
hanya memakai baris sampai t (tanpa melihat masa depan).

Baru di M2: ATR, RSI, realized volatility, Donchian, level session. EMA dan VWAP memakai fungsi lama di
`features/_examples`. Bollinger dan Aggression z-score ditulis di sini dengan rumus yang sama dengan fungsi
lama, tetapi simpangan bakunya dihitung eksak (lihat `rolling_mean_std`); fungsi lamanya tidak diubah dan
tetap dipakai chart.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

from .bar import open_times_ms

HOUR_MS = 3_600_000
DAY_MS = 86_400_000


def _wilder(values: pd.Series, period: int, first: int = 0) -> pd.Series:
    """Perataan Wilder: nilai awal = rata-rata `period` nilai pertama, lalu `(lama * (n-1) + baru) / n`.

    `first` adalah posisi nilai pertama yang sah (mis. 1 bila baris 0 kosong karena selisih).
    """
    out = pd.Series(np.nan, index=values.index, dtype="float64")
    seed_at = first + period - 1
    if len(values) <= seed_at:
        return out
    chain = values.iloc[seed_at:].astype("float64").copy()
    chain.iloc[0] = float(values.iloc[first : seed_at + 1].mean())
    out.iloc[seed_at:] = chain.ewm(alpha=1.0 / period, adjust=False).mean().to_numpy()
    return out


def rolling_mean_std(
    values: pd.Series, window: int, min_periods: int, *, chunk: int = 65_536
) -> tuple[pd.Series, pd.Series]:
    """Rata-rata dan simpangan baku sampel (ddof=1) bergulir, dihitung ulang dari isi tiap jendela.

    Dipakai sebagai ganti `rolling().mean()` dan `rolling().std()` pandas. pandas menghitung berantai (tambah
    nilai baru, kurangi nilai lama), sehingga galat pembulatannya menumpuk seiring panjang data: pada 3,3 juta
    candle BTCUSDT 1 menit, simpangan baku 20 close yang sama persis keluar 0,0057 padahal seharusnya 0. Di sini
    tiap jendela dihitung sendiri, jadi hasil pada suatu baris tidak bergantung pada panjang data sebelumnya.

    NaN dilewati. Baris dengan nilai sah kurang dari `min_periods` kosong. Jendela yang nilainya sama semua
    memberi simpangan baku tepat 0. `chunk` hanya mengatur pemakaian memori.
    """
    data = values.to_numpy(dtype="float64")
    size = len(data)
    padded = np.concatenate([np.full(window - 1, np.nan), data])
    mean, std = np.full(size, np.nan), np.full(size, np.nan)
    for start in range(0, size, chunk):
        stop = min(start + chunk, size)
        windows = sliding_window_view(padded[start : stop + window - 1], window)
        valid = ~np.isnan(windows)
        count = valid.sum(axis=1)
        low = np.where(valid, windows, np.inf).min(axis=1)
        high = np.where(valid, windows, -np.inf).max(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            centre = np.where(valid, windows, 0.0).sum(axis=1) / count
            spread = np.where(valid, windows - centre[:, None], 0.0)
            variance = (spread**2).sum(axis=1) / (count - 1)
        flat = (count > 0) & (low == high)
        centre = np.where(flat, low, centre)
        variance = np.where(flat, 0.0, variance)
        enough = (count >= min_periods) & (count > 0)
        mean[start:stop] = np.where(enough, centre, np.nan)
        std[start:stop] = np.where(enough & (count > 1), np.sqrt(variance), np.nan)
    return pd.Series(mean, index=values.index), pd.Series(std, index=values.index)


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
    prev_close = out["close"].shift(1)
    ranges = pd.concat(
        [out["high"] - out["low"], (out["high"] - prev_close).abs(), (out["low"] - prev_close).abs()], axis=1
    )
    out["tr"] = ranges.max(axis=1)
    out["atr"] = _wilder(out["tr"], period)
    return out


def rsi(df: pd.DataFrame, *, period: int = 14) -> pd.DataFrame:
    """Relative Strength Index (Wilder), skala 0 sampai 100.

    Kolom `rsi` kosong sampai ada `period` perubahan harga. Bila harga tidak bergerak sama sekali, nilainya 50.
    """
    out = df.copy()
    change = out["close"].diff()
    gain = _wilder(change.clip(lower=0.0), period, first=1)
    loss = _wilder(-change.clip(upper=0.0), period, first=1)
    total = gain + loss
    value = 100.0 * gain / total.where(total != 0.0)
    out["rsi"] = value.where(~((total == 0.0) & total.notna()), 50.0)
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
