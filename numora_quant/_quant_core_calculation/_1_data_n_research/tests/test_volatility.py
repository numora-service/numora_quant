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
        "rv_down": rv * rng.uniform(0.3, 0.7, n), "bv": rv * 0.9,
        "path": [(np.log(w) + rng.normal(0, 0.2, vol.BLOCKS)).tolist() for w in width]}))


@pytest.fixture(scope="module")
def days():
    return make_days()


@pytest.fixture(scope="module")
def pred(days):
    return vol.predict(days, "lr", 2024, 0.1, 0.9, 500, "scikit-learn")


def test_har_x_mengenal_hari_dan_pita_urut(days, pred):
    done = pred.dropna()
    r2 = vol.score(pred, days["date"].dt.year)[0]["r2"]
    assert r2[vol.HARX] > r2[vol.HAR] + 0.1
    assert (done["low"] <= done[vol.LGBM]).all() and (done[vol.LGBM] <= done["high"]).all()
    assert np.allclose(done[vol.BLEND], (done[vol.HARX] + done[vol.LGBM]) / 2)
    assert 0.65 < vol.score(pred, days["date"].dt.year)[0]["inside"] < 0.95


def test_baris_terakhir_adalah_prediksi_besok(pred):
    assert np.isnan(pred["actual"].iloc[-1]) and pred[[*vol.MODELS, "low", "high"]].iloc[-1].notna().all()


def test_prediksi_dan_rezim_tidak_memakai_masa_depan(days, pred):
    """Mengubah semua session setelah titik potong tidak boleh mengubah hasil sampai titik itu."""
    cut = int(np.flatnonzero(days["date"] == "2024-03-15")[0])
    other = days.copy()
    for column in ("lr", "lrv", "ret", "rv", "volume"):
        other.loc[cut + 1:, column] = other.loc[cut + 1:, column] * 1.7
    again = vol.predict(other, "lr", 2024, 0.1, 0.9, 500, "scikit-learn")
    columns = [*vol.MODELS, "low", "high"]
    pd.testing.assert_frame_equal(pred.loc[:cut, columns], again.loc[:cut, columns])
    a, b = vol.regimes(days, 2024, 26), vol.regimes(other, 2024, 26)
    pd.testing.assert_frame_equal(a.loc[:cut], b.loc[:cut])


def test_normalisasi_membuang_pola_akhir_pekan(days):
    rel = days["lr"] - vol.weekday_level(days["lr"], days["wd"], 26)
    weekend = days["wd"] >= 5
    assert abs(days["lr"][weekend].mean() - days["lr"][~weekend].mean()) > 0.5
    assert abs(rel[weekend].mean() - rel[~weekend].mean()) < 0.08
    level = vol.weekday_pattern(days["lr"], days["wd"], 52)
    assert max(level[5:]) < min(level[:5])


def test_hmm_menemukan_rezim_buatan():
    rng = np.random.default_rng(3)
    truth = np.repeat([0, 1, 2, 1, 0, 2, 1], 120)
    z = np.array([-1.0, 0.0, 1.2])[truth] + rng.normal(0, 0.25, len(truth))
    start, trans, mean, var = vol.fit_hmm(z, tol=1e-6)
    assert np.allclose(mean, [-1.0, 0.0, 1.2], atol=0.08) and np.allclose(trans.sum(axis=1), 1)
    alpha, _, _ = vol._forward(vol._emission(z, mean, var), start, trans)
    assert (alpha.argmax(axis=1) == truth).mean() > 0.97


def test_hmm_setara_hmmlearn():
    hmm = pytest.importorskip("hmmlearn.hmm")
    rng = np.random.default_rng(5)
    z = np.array([-1.0, 0.0, 1.2])[np.repeat([0, 1, 2, 1], 100)] + rng.normal(0, 0.3, 400)
    ours = vol.fit_hmm(z, tol=1e-7, max_iter=1000)
    total = vol._forward(vol._emission(z, ours[2], ours[3]), ours[0], ours[1])[2]
    best = max(hmm.GaussianHMM(3, n_iter=1000, tol=1e-6, random_state=s).fit(z[:, None]).score(z[:, None])
               for s in range(5))
    assert total > best - 0.5


def test_dtw_sama_dengan_rumus_langsung():
    rng = np.random.default_rng(1)
    q, others = rng.normal(size=12), rng.normal(size=(3, 12))

    def plain(a, b, band):
        D = np.full((13, 13), np.inf)
        D[0, 0] = 0
        for i in range(1, 13):
            for j in range(max(1, i - band), min(12, i + band) + 1):
                D[i, j] = (a[i - 1] - b[j - 1]) ** 2 + min(D[i - 1, j], D[i, j - 1], D[i - 1, j - 1])
        return np.sqrt(D[12, 12])

    assert np.allclose(vol.dtw_distance(q, others, 4), [plain(q, o, 4) for o in others])
    assert vol.dtw_distance(q, q[None], 4)[0] == 0


def test_session_mirip_hanya_masa_lalu_dan_hari_sama(days):
    near = vol.similar(days, 700, 15)
    assert len(near) == 15 and (near["row"] < 700).all() and near["distance"].is_monotonic_increasing
    assert (days["wd"].iloc[near["row"]] == days["wd"].iloc[700]).all()


def test_tanggal_bolong_tidak_dianggap_besok():
    raw = make_days(40)[["date", "open", "high", "low", "close", "volume", "rv", "rv_down", "bv", "path"]].drop(index=20)
    days = vol.add_columns(raw)
    assert len(days) == 40 and np.isnan(days["lr"].iloc[20]) and np.isnan(days["lr"].shift(-1).iloc[19])


def test_simpan_dan_muat_hasil(tmp_path, days, pred):
    result = {"days": days, "pred": {"Range": pred, "Volatilitas": pred}, "regime": vol.regimes(days, 2024, 26),
              "meta": {"low": 10.0}}
    vol_store.save_result(tmp_path, result)
    back = vol_store.load_result(tmp_path)
    pd.testing.assert_frame_equal(back["pred"]["Range"], pred)
    pd.testing.assert_frame_equal(back["regime"], result["regime"])
    assert back["meta"] == {"low": 10.0} and len(vol.similar(back["days"], 700, 5)) == 5
    assert vol_store.load_result(tmp_path / "kosong") is None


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
