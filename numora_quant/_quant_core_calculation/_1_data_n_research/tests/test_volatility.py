import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.analytics import day_types as dt
from numora_quant._quant_core_calculation._1_data_n_research.analytics import volatility as vol
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper import vol_store


def make_days(n=900, seed=0):
    """Session buatan: volatilitas bertahan + akhir pekan jauh lebih sepi."""
    rng = np.random.default_rng(seed)
    date = pd.date_range("2022-01-01", periods=n)
    level = np.zeros(n)
    for i in range(1, n):
        level[i] = 0.9 * level[i - 1] + rng.normal(0, 0.15)
    size = np.exp(level - 3.5 - 0.6 * (date.day_of_week >= 5))
    noise = lambda s: np.exp(rng.normal(0, s, n))
    width = size * noise(0.15)
    rv = (size * 0.6 * noise(0.1)) ** 2
    move = rng.uniform(-0.4, 0.4, n) * width
    return vol.add_columns(pd.DataFrame({
        "date": date.strftime("%Y-%m-%d"), "open": 100.0, "high": 100 * (1 + width / 2), "low": 100 * (1 - width / 2),
        "close": 100 * (1 + move), "volume": 1000 * size * noise(0.1), "rv": rv,
        "rv_down": rv * rng.uniform(0.3, 0.7, n), "bv": rv * 0.9}))


@pytest.fixture(scope="module")
def days():
    return make_days()


OUT = [*vol.MODELS, "inner", "outer"]


@pytest.fixture(scope="module")
def pred(days):
    return vol.predict(days, 2024, 0.5, 0.9, 500, 26, "scikit-learn")


def test_model_mengalahkan_tanpa_ml_dan_area_sesuai(days, pred):
    done, total = pred.dropna(), vol.score(pred, days)[0]
    assert total["r2"][vol.BLEND] > total["r2"][vol.USUAL] + 0.1
    assert (done["inner"] <= done["outer"]).all()
    assert np.allclose(done[vol.BLEND], (done[vol.HARX] + done[vol.LGBM]) / 2)
    assert 0.35 < total["inside"]["inner"] < 0.65 and 0.8 < total["inside"]["outer"] < 0.97
    assert total["touch"]["outer"] < total["touch"]["inner"]


def test_baris_terakhir_adalah_prediksi_besok(pred):
    assert pred[["actual", "reach"]].iloc[-1].isna().all() and pred[OUT].iloc[-1].notna().all()


def test_prediksi_tidak_memakai_masa_depan(days, pred):
    """Mengubah semua session setelah titik potong tidak boleh mengubah hasil sampai titik itu."""
    cut = int(np.flatnonzero(days["date"] == "2024-03-15")[0])
    other = days.copy()
    for column in ("lr", "le", "lrv", "ret", "rv", "volume"):
        other.loc[cut + 1:, column] = other.loc[cut + 1:, column] * 1.7
    again = vol.predict(other, 2024, 0.5, 0.9, 500, 26, "scikit-learn")
    pd.testing.assert_frame_equal(pred.loc[:cut, OUT], again.loc[:cut, OUT])


def test_tanpa_ml_adalah_rata_rata_hari_yang_sama(days, pred):
    i = 800
    same = days["lr"].iloc[[i + 1 - 7 * k for k in range(1, 27)]]
    assert np.isclose(pred[vol.USUAL].iloc[i], same.mean())


def test_jarak_terjauh_dari_harga_awal():
    raw = make_days(40)[["date", "open", "high", "low", "close", "volume", "rv", "rv_down", "bv"]]
    raw.loc[5, ["open", "high", "low"]] = [100.0, 102.0, 95.0]
    assert np.isclose(np.exp(vol.add_columns(raw)["le"].iloc[5]), 0.05)


def test_normalisasi_membuang_pola_akhir_pekan(days):
    rel = days["lr"] - vol.weekday_level(days["lr"], days["wd"], 26)
    weekend = days["wd"] >= 5
    assert abs(days["lr"][weekend].mean() - days["lr"][~weekend].mean()) > 0.5
    assert abs(rel[weekend].mean() - rel[~weekend].mean()) < 0.08
    level = vol.weekday_pattern(days["lr"], days["wd"], 52)
    assert max(level[5:]) < min(level[:5])


def test_tanggal_bolong_tidak_dianggap_besok():
    raw = make_days(40)[["date", "open", "high", "low", "close", "volume", "rv", "rv_down", "bv"]].drop(index=20)
    days = vol.add_columns(raw)
    assert len(days) == 40 and np.isnan(days["lr"].iloc[20]) and np.isnan(days["lr"].shift(-1).iloc[19])


def test_simpan_dan_muat_hasil(tmp_path, days, pred):
    vol_store.save_result(tmp_path, {"days": days, "pred": pred, "meta": {"inner": 50.0}})
    back = vol_store.load_result(tmp_path)
    pd.testing.assert_frame_equal(back["pred"], pred)
    pd.testing.assert_frame_equal(back["days"], days)
    assert back["meta"] == {"inner": 50.0} and vol_store.load_result(tmp_path / "kosong") is None
    days.to_parquet(vol_store.vol_dir(tmp_path) / "result.parquet")      # hasil format lama: minta Jalankan lagi
    assert vol_store.load_result(tmp_path) is None


def test_candle_dihitung_dari_awal_session(tmp_path):
    folder = tmp_path / "BTCUSDT" / "futures" / "1m"
    folder.mkdir(parents=True)
    price = np.arange(100.0, 200.0)                                      # session berjalan, baru 100 menit
    pd.DataFrame({"datetime": pd.date_range("2024-01-02", periods=100, freq="1min", tz="UTC").tz_convert("Asia/Makassar"),
                  "open": price, "high": price + 1, "low": price - 1, "close": price}
                 ).to_parquet(folder / "2024-01-02.parquet")
    bars = vol_store.load_candles(tmp_path, ["2024-01-01", "2024-01-02"], 45)
    assert bars["time"].dt.strftime("%d %H:%M").tolist() == ["02 08:00", "02 08:45", "02 09:30"]
    assert bars[["open", "high", "low", "close"]].iloc[1].tolist() == [145, 190, 144, 189]
    assert vol_store.load_candles(tmp_path, ["2024-01-01"], 45).empty


def test_build_days_dari_file_1_menit(tmp_path):
    folder = tmp_path / "BTCUSDT" / "futures" / "1m"
    folder.mkdir(parents=True)
    rng = np.random.default_rng(2)
    for day, bars in (("2024-01-01", 1440), ("2024-01-02", 1440), ("2024-01-03", 600)):
        close = 100 + np.cumsum(rng.normal(0, 0.05, bars))
        pd.DataFrame({"datetime": pd.date_range(day, periods=bars, freq="1min", tz="UTC"), "open": close,
                      "high": close + 0.05, "low": close - 0.05, "close": close, "volume": 1.0}
                     ).to_parquet(folder / f"{day}.parquet")
    *_, (done, _, days) = vol_store.build_days(tmp_path)
    assert done == 3 and len(days) == 2            # session belum lengkap tidak dipakai
    assert np.isclose(days["rv"].iloc[0], (np.diff(np.log(pd.read_parquet(folder / "2024-01-01.parquet")["close"][4::5])) ** 2).sum())
    *_, (done, _, _) = vol_store.build_days(tmp_path)
    assert done == 0                               # kedua kali dari cache


def test_build_days_mengabaikan_berkas_tahunan(tmp_path):
    """Pemuat chart Research menyimpan hari berjalan ke ``2024.parquet``; itu bukan satu session."""
    folder = tmp_path / "BTCUSDT" / "futures" / "1m"
    folder.mkdir(parents=True)
    rng, frames = np.random.default_rng(3), []
    for day in ("2024-01-01", "2024-01-02"):
        close = 100 + np.cumsum(rng.normal(0, 0.05, 1440))
        frames.append(pd.DataFrame({"datetime": pd.date_range(day, periods=1440, freq="1min", tz="UTC"), "open": close,
                                    "high": close + 0.05, "low": close - 0.05, "close": close, "volume": 1.0}))
        frames[-1].to_parquet(folder / f"{day}.parquet")
    pd.concat(frames).to_parquet(folder / "2024.parquet")
    *_, (done, _, days) = vol_store.build_days(tmp_path)
    assert done == 2 and len(days) == 2
    assert pd.to_datetime(days["date"]).dt.strftime("%Y-%m-%d").tolist() == ["2024-01-01", "2024-01-02"]


def test_gmm_normalisasi_hari_hanya_masa_lalu():
    date = pd.date_range("2022-01-03", periods=400)
    rng = np.random.default_rng(0)
    base = np.where(date.day_of_week >= 5, -4.2, -3.4) + rng.normal(0, 0.1, 400)
    days = pd.DataFrame({"date": date.strftime("%Y-%m-%d"), "log_range": base, "rel_volume": base, "log_range_prev": base})
    out = dt.add_weekday_norm(days)
    assert abs(out["log_range_wd"].groupby(date.day_of_week).mean()).max() < 0.05
    i = 300
    past = out["log_range"].iloc[[i - 7 * k for k in range(1, i // 7 + 1)]][:52]
    assert np.isclose(out["log_range_wd"].iloc[i], out["log_range"].iloc[i] - past.mean())
    assert set(dt.WEEKDAY.values()) <= set(dt.LABELS) & set(dt.GUIDE)


def test_gmm_normalisasi_intraday_memakai_jam_dan_hari_session():
    stamp = pd.date_range("2023-01-02 08:00", periods=24 * 7 * 30, freq="60min")
    days = pd.DataFrame({"date": stamp.strftime("%Y-%m-%d %H:%M")})
    session = (stamp - pd.Timedelta(hours=8)).day_of_week
    for k in dt.WEEKDAY:
        days[k] = session * 10.0 + stamp.hour
    out = dt.add_weekday_norm(days)
    assert out["log_range_wd"].notna().sum() == 24 * 7 * 10 and out["log_range_wd"].abs().max() < 1e-9
