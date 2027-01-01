import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.analytics import day_types as dt
from numora_quant._quant_core_calculation._1_data_n_research.features._tpo_compute import Ultra_TPO
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper import gmm_store
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.ml_gmm import candle_target


def make_day(seed, date="2024-01-01"):
    rng = np.random.default_rng(seed)
    close = 40000 + np.cumsum(rng.normal(0, 40, 1440))
    open_ = np.concatenate([[40000], close[:-1]])
    volume = rng.uniform(1, 20, 1440)
    return pd.DataFrame({
        "datetime": pd.date_range(f"{date} 00:00", periods=1440, freq="1min", tz="UTC").tz_convert("Asia/Makassar"),
        "open": open_, "close": close,
        "high": np.maximum(open_, close) + rng.uniform(0, 30, 1440),
        "low": np.minimum(open_, close) - rng.uniform(0, 30, 1440),
        "volume": volume, "taker_buy_base_asset_volume": volume * rng.uniform(0, 1, 1440),
    })


@pytest.mark.parametrize("ticks,period", [(1000, 30), (100, 30), (500, 45)])
def test_profiles_sama_dengan_ultra_tpo(ticks, period):
    for seed in range(3):
        df = make_day(seed)
        ref = Ultra_TPO(df, "BTCUSDT", f"{period}min", ticks, 70)
        got = dt.profiles(df, ref["row_size"], period, 70)
        for key, value in got.items():
            assert value == ref[key], (seed, key)


def test_fitur_dalam_batas():
    f = dt.day_features(make_day(1), "BTCUSDT", 1000, 30, 70)
    assert -1 <= f["body"] <= 1 and -1 <= f["delta_ratio"] <= 1
    assert abs(abs(f["body"]) + f["upper_wick"] + f["lower_wick"] - 1) < 1e-9
    for k in ("cvd_close", "tpo_poc_pos", "tpo_va_width", "vp_poc_pos", "vp_va_width", "ib_ratio"):
        assert 0 <= f[k] <= 1


def test_volume_relatif_hanya_masa_lalu():
    days = pd.DataFrame({"date": [f"2024-01-{i:02d}" for i in range(1, 11)], "volume": [10.0] * 9 + [1000.0]})
    out = dt.add_relative_volume(days)
    assert out["rel_volume"].iloc[8] == 0
    assert np.isclose(out["rel_volume"].iloc[9], np.log(100))


def two_blobs():
    rng = np.random.default_rng(0)
    dates = pd.date_range("2020-01-01", periods=900).strftime("%Y-%m-%d")
    group = rng.integers(0, 2, 900)
    return pd.DataFrame({"date": dates, "body": group * 4 + rng.normal(0, .3, 900),
                         "log_range": group * 4 + rng.normal(0, .3, 900)})


def test_gmm_menemukan_dua_kelompok_tanpa_data_masa_depan():
    days = two_blobs()
    result = dt.fit_day_types(days, ["body", "log_range"], 2020, 2020, 0, 1)
    assert result["k"] == 2 and result["stability"] > 0.95
    assert result["days"]["train"].sum() == 366
    # mengubah data setelah tahun latih tidak mengubah model
    later = days.copy()
    later.loc[later["date"] > "2021", "body"] += 100
    again = dt.fit_day_types(later, ["body", "log_range"], 2020, 2020, 0, 1)
    np.testing.assert_allclose(again["means"], result["means"])
    # elips bidang dua fitur memakai satuan asli
    centers = sorted(c[0] for c, _ in dt.projected_gaussians(result, "body", "log_range"))
    assert abs(centers[0]) < 0.2 and abs(centers[1] - 4) < 0.2


def test_gmm_menolak_data_latih_kosong():
    with pytest.raises(ValueError):
        dt.fit_day_types(two_blobs(), ["body", "log_range"], 1999, 1999)


def test_cache_fitur(tmp_path):
    folder = tmp_path / "BTCUSDT" / "futures" / "1m"
    folder.mkdir(parents=True)
    for i in range(3):
        make_day(i, f"2024-01-0{i + 1}").to_parquet(folder / f"2024-01-0{i + 1}.parquet")
    make_day(9, "2024-01-04").head(100).to_parquet(folder / "2024-01-04.parquet")   # hari tidak lengkap
    first = list(gmm_store.build_features(tmp_path, 1000, 30, 70))[-1][2]
    assert first["date"].tolist() == ["2024-01-01", "2024-01-02", "2024-01-03"]
    done, total, again = list(gmm_store.build_features(tmp_path, 1000, 30, 70))[-1]
    assert total == 0 and again.equals(first)


def test_berkas_tahunan_di_folder_1m_bukan_hari(tmp_path):
    """Research menyimpan hari berjalan ke ``2024.parquet``; GMM hanya memakai berkas harian ``YYYY-MM-DD``."""
    folder = tmp_path / "BTCUSDT" / "futures" / "1m"
    folder.mkdir(parents=True)
    frames = [make_day(i, f"2024-01-0{i + 1}") for i in range(3)]
    for i, frame in enumerate(frames):
        frame.to_parquet(folder / f"2024-01-0{i + 1}.parquet")
    pd.concat(frames).to_parquet(folder / "2024.parquet")                # salinan tahunan dari pemuat chart
    days = list(gmm_store.build_features(tmp_path, 1000, 30, 70))[-1][2]
    assert days["date"].tolist() == ["2024-01-01", "2024-01-02", "2024-01-03"]
    assert pd.to_datetime(days["date"]).dt.year.eq(2024).all()           # dulu: time data "2024" doesn't match

    cache = gmm_store._cache_path(tmp_path, "BTCUSDT", 1000, 30, 70, dt.DAY_MIN)
    old = pd.read_parquet(cache)                                         # cache lama yang telanjur memuat "2024"
    bad = old.iloc[[0]].assign(date="2024", file="2024", stamp="1:1")
    pd.concat([old, bad], ignore_index=True).to_parquet(cache)
    done, total, again = list(gmm_store.build_features(tmp_path, 1000, 30, 70))[-1]
    assert total == 0 and again["date"].tolist() == ["2024-01-01", "2024-01-02", "2024-01-03"]
    intraday = list(gmm_store.build_features(tmp_path, 100, 30, 70, tf=240))[-1][2]
    assert len(intraday) == 18 and intraday["date"].str.len().eq(16).all()


def test_hasil_terakhir_bisa_dimuat_ulang(tmp_path):
    assert gmm_store.load_result(tmp_path) is None
    result = dt.fit_day_types(two_blobs(), ["body", "log_range"], 2020, 2020, 2, 1)
    result["years"] = "2020-2020"
    gmm_store.save_result(tmp_path, result)
    again = gmm_store.load_result(tmp_path)
    assert again["k"] == 2 and again["years"] == "2020-2020"
    assert again["days"].equals(result["days"])
    for (c1, v1), (c2, v2) in zip(dt.projected_gaussians(result), dt.projected_gaussians(again)):
        np.testing.assert_allclose(c1, c2)
        np.testing.assert_allclose(v1, v2)


def test_setiap_fitur_punya_panduan():
    assert set(dt.GUIDE) == set(dt.LABELS)


def test_tanda_nilai_terbesar_per_kolom():
    rows = [["1", "10", "100%", "-0.40", "5"], ["2", "30", "100%", "-0.10", "5"], ["3", "-", "0%", "-", "5"]]
    marked = [[c[1] for c in row] for row in dt.mark_largest(rows)]
    assert marked == [["", "", "1", "", ""], ["", "1", "1", "1", ""], ["", "", "", "", ""]]
    assert dt.mark_largest([]) == []


def test_posisi_close_terhadap_candle_kemarin():
    days = pd.DataFrame({
        "date": ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-06"],
        "high": [110.0, 130, 125, 120, 200], "low": [100.0, 105, 90, 95, 150],
        "close": [105.0, 120, 100, 120, 180],
    })
    out = dt.add_prev_candle(days)
    assert out["prev_pos"].iloc[1] == 2                       # jauh di atas high, dibatasi 2
    assert dt.prev_kind(out["prev_pos"]).tolist() == [
        "", dt.PREV_ABOVE, dt.PREV_BELOW, dt.PREV_INSIDE, ""]   # hari pertama dan celah data kosong


@pytest.mark.parametrize("ticks,period", [(1000, 30), (100, 45)])
def test_jalur_developing_sama_dengan_ultra_tpo(ticks, period):
    for seed in range(2):
        df = make_day(seed)
        ref = Ultra_TPO(df, "BTCUSDT", f"{period}min", ticks, 70, dev_split=True)
        paths, deltas = dt.developing(df, ref["row_size"], period)
        cols = {"tpo": "tpo_poc", "vp": "vp_poc", "bull": "vpbull_poc", "bear": "vpbear_poc"}
        for key, col in cols.items():
            np.testing.assert_array_equal(paths[key], ref["tpo_developing"][col].to_numpy(), err_msg=key)
        total = (2 * df["taker_buy_base_asset_volume"] - df["volume"]).sum()
        assert np.isclose(sum(deltas["taker"].values()), total)


def test_geser_dan_gerak_poc():
    path = np.array([10, 99, 100, 130, 110.0])
    assert dt.path_features(path, 2, 100) == (0.1, 0.5)
    assert dt.path_features(np.array([np.nan] * 5), 2, 100) == (0.0, 0.0)


def test_absorpsi_delta_di_luar_value_area():
    days = pd.DataFrame({"close": [99.0, 111, 99], "vah_tpo": [110.0] * 3, "val_tpo": [90.0] * 3,
                         "above_tpo_candle": [0.02, 0.02, -0.02], "below_tpo_candle": [-0.03, -0.03, 0.03]})
    flags = dt.delta_flags(days, "tpo", "candle")
    assert flags[dt.ABSORB_BULL].tolist() == [True, False, False]     # hijau di atas VAH, close di bawah VAH
    assert flags[dt.ABSORB_SELL].tolist() == [True, True, False]      # merah di bawah VAL, close di atas VAL
    assert not dt.delta_flags(days, "tpo", "candle", 0.025)[dt.ABSORB_BULL].any()
    assert dt.select_delta(days, "tpo", "candle")["delta_above_vah"].tolist() == [0.02, 0.02, -0.02]


def test_delta_arah_candle_sama_dengan_chart():
    df = make_day(3)
    ref = Ultra_TPO(df, "BTCUSDT", "30min", 1000, 70)
    _, deltas = dt.developing(df, ref["row_size"], 30)
    for price, delta in deltas["candle"].items():
        chart = ref["VP_Values_Bull"].get(price, 0) - ref["VP_Values_Bear"].get(price, 0)
        assert np.isclose(delta, chart), price
    f = dt.day_features(df, "BTCUSDT", 1000, 30, 70)
    above = sum(d for price, d in deltas["candle"].items() if price > ref["tpo_vah"])
    assert np.isclose(f["above_tpo_candle"], above / df["volume"].sum())
    assert f["vah_tpo"] == ref["tpo_vah"] and f["val_tpo"] == ref["tpo_val"] - ref["row_size"]


def test_fitur_intraday_dan_cache_terpisah(tmp_path):
    folder = tmp_path / "BTCUSDT" / "futures" / "1m"
    folder.mkdir(parents=True)
    for i in range(7):
        make_day(i, f"2024-01-0{i + 1}").to_parquet(folder / f"2024-01-0{i + 1}.parquet")
    out = list(gmm_store.build_features(tmp_path, 100, 30, 70, tf=240))[-1][2]
    assert len(out) == 42 and out["date"].iloc[0] == "2024-01-01 08:00"
    assert out["date"].iloc[5] == "2024-01-02 04:00"                     # masih sesi 1 Januari
    assert out["prev_pos"].iloc[1:].notna().all()                        # bersambung antar sesi
    # volume relatif dibanding jam yang sama: baru ada setelah 5 hari
    assert out["rel_volume"].iloc[:30].isna().all() and out["rel_volume"].iloc[30:].notna().all()
    done, total, again = list(gmm_store.build_features(tmp_path, 100, 30, 70, tf=240))[-1]
    assert total == 0 and again.equals(out)
    # 700 menit tidak membagi habis 1440: sisa sesi dibuang, candle sebelumnya tetap dikenali
    odd = list(gmm_store.build_features(tmp_path, 100, 30, 70, tf=700))[-1][2]
    assert len(odd) == 14 and odd["prev_pos"].iloc[1:].notna().all()


def test_titik_intraday_membuka_sesi_dan_blok_yang_benar():
    assert candle_target("2024-01-05", 1440, 60) == ("2024-01-05", [])
    assert candle_target("2024-01-05 14:00", 240, 60) == ("2024-01-05", [6, 7, 8, 9])
    assert candle_target("2024-01-05 02:15", 15, 60) == ("2024-01-04", [18])


def test_menit_tanpa_transaksi_tidak_merusak(tmp_path):
    folder = tmp_path / "BTCUSDT" / "futures" / "1m"
    folder.mkdir(parents=True)
    df = make_day(1, "2024-01-01")
    df.loc[:59, ["volume", "taker_buy_base_asset_volume"]] = 0      # 4 candle 15 menit kosong
    df.to_parquet(folder / "2024-01-01.parquet")
    out = list(gmm_store.build_features(tmp_path, 100, 30, 70, tf=15))[-1][2]
    assert len(out) == 92 and out["date"].iloc[0] == "2024-01-01 09:00"
    assert np.isfinite(out["log_range"]).all()


def test_arah_kelompok():
    kind = lambda values: dt.cluster_kind(pd.Series(values), 0.25)
    assert kind([0.6, 0.5, -0.1]) == dt.BULLISH
    assert kind([-0.6, -0.5, 0.1]) == dt.BEARISH
    assert kind([0.2, -0.2, 0.1]) == dt.DOJI
    assert kind([0.8, -0.8, 0.7, -0.7]) == dt.MIXED     # rata-rata 0 tetapi bukan doji


def test_rasio_candle_dan_pola():
    days = pd.DataFrame({
        "date": ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-06"],
        "open": [105.0, 101, 107, 100, 100], "high": [106.0, 108, 108, 101, 100],
        "low": [100.0, 100, 101, 90, 100], "close": [102.0, 107, 106.9, 100.5, 100],
        "rel_volume": [0.0] * 5,
    })
    days["body"] = ((days.close - days.open) / (days.high - days.low)).fillna(0)
    days["upper_wick"] = ((days.high - days[["open", "close"]].max(axis=1)) / (days.high - days.low)).fillna(0)
    days["lower_wick"] = ((days[["open", "close"]].min(axis=1) - days.low) / (days.high - days.low)).fillna(0)
    out = dt.add_candle_ratios(days)
    assert np.isclose(out.return_pct[0], -3 / 105)
    assert np.isclose(out.upper_body[0], 1 / 3) and np.isclose(out.lower_body[0], 2 / 3)
    assert np.isclose(out.wick_ratio[0], 0.5) and np.isclose(out.body_prev[1], 2)
    assert out.lower_body[2] == dt.RATIO_CAP                       # 59x body, dibatasi
    assert pd.isna(out.body_prev[0]) and pd.isna(out.body_prev[4])     # tanpa candle sebelumnya / celah
    assert np.isfinite(out.log_upper_body).all() and out.wick_ratio[4] == 1    # candle datar
    flags = dt.pattern_flags(out, 0.10, 0.70, 2)
    assert flags["Doji"].tolist() == [False, False, True, True, True]
    assert flags["Momentum"].tolist() == [False, True, False, False, False]
    assert flags["Pin bar bawah"].tolist() == [False, False, True, True, False]
    assert not flags["Pin bar atas"].any()
    assert flags["Engulfing"].tolist() == [False, True, False, False, False]
    assert flags["Inside bar"].tolist() == [False, False, True, False, False]


def test_arah_return_tanpa_melihat_besarnya():
    days = pd.DataFrame({"open": [100.0, 100, 100], "close": [100.1, 50.0, 100]})
    flags = dt.return_flags(days)
    assert flags[dt.RETURN_UP].tolist() == [True, False, False]
    assert flags[dt.RETURN_DOWN].tolist() == [False, True, False]
    assert flags[dt.RETURN_ZERO].tolist() == [False, False, True]


def test_candle_disejajarkan_dari_open():
    days = pd.DataFrame({"date": ["2024-01-02", "2024-01-01"], "open": [200.0, 100], "high": [220.0, 101],
                         "low": [190.0, 98], "close": [210.0, 99]})
    out = dt.from_open(days)
    assert out["date"].tolist() == ["2024-01-01", "2024-01-02"] and out["open"].tolist() == [0, 0]
    np.testing.assert_allclose(out[["high", "low", "close"]], [[1, -2, -1], [10, -5, 5]])


def test_indikator_session_di_grafik_bentuk(tmp_path):
    from numora_quant._quant_core_visual._1_data_n_research.figures import session_shapes as ss
    folder = tmp_path / "BTCUSDT" / "futures" / "1m"
    folder.mkdir(parents=True)
    df = make_day(2)
    df.to_parquet(folder / "2024-01-01.parquet")
    candles = dt.from_open(pd.DataFrame({"date": ["2024-01-01"], "open": [40000.0], "high": [df.high.max()],
                                         "low": [df.low.min()], "close": [df.close.iloc[-1]]}))
    opts = dict(period=30, cvd=True, cvd_line=False, cvd_percent=False)
    for name in ("tpo", "vp", "delta"):
        opts.update({name: True, f"{name}_ticks": 1000, f"{name}_dev": name != "delta", f"{name}_lines": True,
                     f"{name}_source": "aggressor"})
    opts.update(tpo_median=True, vp_split=True)
    fig = ss.figure(tmp_path, candles, [40000.0], [1.0], 1, 10, 1440, 5.0, opts)
    assert any(getattr(t, "orientation", None) == "h" for t in fig.data) and fig.layout.yaxis2.title.text
    total = (2 * df.taker_buy_base_asset_volume - df.volume).sum()
    assert np.isclose(ss.cvd_path(df, False)[-1], total)
    assert np.isclose(ss.cvd_path(df, True)[-1], total / df.volume.sum() * 100)
    assert ss.locate(tmp_path, "2024-01-02 04:00", 240)[2] == "2024-01-02 04:00"     # sesi 1 Januari
    only = {**opts, "tpo": False, "vp": False, "cvd": False, "delta_sign": True}
    bars = ss.figure(tmp_path, candles, [40000.0], [1.0], 1, 10, 1440, 5.0, only).data[0]
    assert len({round(abs(v), 9) for v in bars.x if v}) == 1     # hanya arah, panjang sama
    signs = {**opts, "tpo": False, "vp": False, "delta": False, "cvd_sign": True,
             "next": [-0.0123], "next_sign": True, "next_pct": True}
    drawn = ss.figure(tmp_path, candles, [40000.0], [1.0], 1, 10, 1440, 5.0, signs)
    assert abs(drawn.data[-1].y[0]) == 1 and "- 1.23%" in drawn.layout.xaxis2.ticktext[0]
    off = {**opts, "tpo": False, "vp": False, "delta": False, "cvd": False}
    assert len(ss.figure(tmp_path, candles, [40000.0], [1.0], 1, 10, 1440, 5.0, off).data) == 2


def test_tata_letak_profil_dan_kotak_tpo(tmp_path):
    from numora_quant._quant_core_visual._1_data_n_research.figures import session_shapes as ss
    edge = ss.CANDLE / 2
    for panels in (["vp"], ["vp", "tpo", "delta"]):          # profil tidak menempel candle / satu sama lain
        candle, slots = ss.layout(panels, False)
        spans = sorted((left, left + room) for left, room, *_ in slots.values())
        assert spans[0][0] - (candle + edge) > 0.04 and spans[-1][1] <= 0.5
        assert all(b[0] > a[1] for a, b in zip(spans, spans[1:]))
    candle, slots = ss.layout(["vp", "tpo", "delta"], True)
    vp, tpo, delta = slots["vp"], slots["tpo"], slots["delta"]
    assert delta[0] + delta[1] == pytest.approx(vp[0]) and vp[0] + vp[1] < candle - edge
    assert tpo[0] > candle + edge and vp[3] == pytest.approx(candle - edge) and tpo[2] == pytest.approx(candle + edge)

    folder = tmp_path / "BTCUSDT" / "futures" / "1m"
    folder.mkdir(parents=True)
    df = make_day(2)
    df.to_parquet(folder / "2024-01-01.parquet")
    candles = dt.from_open(pd.DataFrame({"date": ["2024-01-01"], "open": [40000.0], "high": [df.high.max()],
                                         "low": [df.low.min()], "close": [df.close.iloc[-1]]}))
    opts = dict(period=30, cvd=False, cvd_line=False, cvd_percent=False, combine=True, tpo_boxes=True,
                tpo_median=False, vp_split=False)
    for name in ("tpo", "vp", "delta"):
        opts.update({name: True, f"{name}_ticks": 1000, f"{name}_dev": False, f"{name}_lines": True,
                     f"{name}_source": "candle"})
    fig = ss.figure(tmp_path, candles, [40000.0], [1.0], 1, 10, 1440, 5.0, opts)
    bars = [t for t in fig.data if t.type == "bar" and t.orientation == "h"]
    assert any(max(t.x) <= 0 and min(t.x) < 0 for t in bars)          # delta semua ke kiri
    assert any(len(set(t.x)) == 1 and len(t.x) > len(set(t.y)) for t in bars)   # kotak TPO sama lebar


def test_gambar_candle_berikutnya(tmp_path):
    from numora_quant._quant_core_visual._1_data_n_research.figures import session_shapes as ss
    days = pd.DataFrame({"date": ["2024-01-01", "2024-01-02", "2024-01-04"], "open": [100.0, 110, 100],
                         "high": [112.0, 121, 101], "low": [99.0, 104, 99], "close": [110.0, 105, 100]})
    after = dt.next_candle(days, 1440)
    assert after[0] == ("2024-01-02", 110, 121, 104, 105) and after[1] is None and after[2] is None
    off = dict(period=30, cvd=False, cvd_line=False, cvd_percent=False, tpo=False, vp=False, delta=False)
    candles = dt.from_open(days.iloc[:1])
    for real, base, top in ((True, 10.0, 21.0), (False, 0.0, 12.0)):   # 12 = high candle ini
        opts = {**off, "after": after[:1], "after_real": real, "after_fill": 0.1}
        fig = ss.figure(tmp_path, candles, [100.0], [1.0], 1, 10, 1440, 25.0, opts)
        ghost = next(t for t in fig.data if t.type == "bar" and str(t.marker.color).startswith("rgba"))
        assert ghost.marker.color.endswith(",0.1)") and ghost.marker.line.color == ss.DOWN
        assert ghost.base[0] == pytest.approx(base) and ghost.x[0] > 1
        assert max(v for t in fig.data if t.type == "scatter" for v in t.y if v is not None) == pytest.approx(top)


def test_arah_candle_berikutnya():
    days = pd.DataFrame({"date": ["2024-01-04", "2024-01-02", "2024-01-01"],     # 3 Januari bolong
                         "open": [10.0, 10.0, 10.0], "close": [12.0, 9.0, 11.0]})
    out = dt.next_return(days, 1440)
    assert np.isclose(out.iloc[2], -0.1) and np.isnan(out.iloc[1]) and np.isnan(out.iloc[0])


def test_rentang_letak_cvd():
    assert dt.cvd_ranges(25) == ["0-25%", "26-50%", "51-75%", "76-100%"]
    assert dt.cvd_ranges(30) == ["0-30%", "31-60%", "61-90%", "91-100%"]
    out = dt.cvd_range(pd.Series([0.0, 0.25, 0.2501, 0.75, 1.0, np.nan]), 25)
    assert out.tolist()[:5] == ["0-25%", "0-25%", "26-50%", "51-75%", "76-100%"] and pd.isna(out.iloc[5])
    assert dt.cvd_ranges(33)[-1] == "100%"


def test_posisi_poc_di_bagian_candle():
    days = pd.DataFrame({"open": [100.0] * 4, "close": [110.0] * 4, "high": [120.0] * 4, "low": [90.0] * 4,
                         "tpo_poc_pos": [0.9, 0.5, 0.1, 2 / 3]})
    assert dt.poc_zone(days, "tpo").tolist() == ["Wick atas", "Body", "Wick bawah", "Body"]


def test_close_terhadap_value_area():
    days = pd.DataFrame({"close": [111.0, 110, 100, 90, 89, 100], "vah_tpo": [110.0] * 5 + [np.nan],
                         "val_tpo": [90.0] * 6})
    got = dt.close_va(days, "tpo")
    assert got.iloc[:5].tolist() == ["Di atas VAH", "Dalam VA", "Dalam VA", "Dalam VA", "Di bawah VAL"]
    assert pd.isna(got.iloc[5]) and dt.close_va(days, "vp").isna().all()


def test_delta_di_baris_poc():
    days = pd.DataFrame({"poc_delta_vp_taker": [0.2, -0.1, 0.0, np.nan]})
    got = dt.poc_delta(days, "vp", "taker")
    assert got.iloc[:2].tolist() == ["Delta +", "Delta -"] and got.iloc[2:].isna().all()
    assert dt.poc_delta(days, "tpo", "taker").isna().all()      # hasil lama tanpa kolom


def test_day_features_menyimpan_delta_poc():
    n = 60
    df = pd.DataFrame({"datetime": pd.date_range("2024-01-01 08:00", periods=n, freq="1min", tz="Asia/Makassar"),
                       "open": 50010.0, "high": 50010.0, "low": 50010.0, "close": 50010.0,
                       "volume": 10.0, "taker_buy_base_asset_volume": 8.0})
    row = dt.day_features(df, "BTCUSDT", 100, 30, 70)
    assert row["poc_delta_tpo_taker"] == pytest.approx(0.6) == row["poc_delta_vp_taker"]


def test_latih_uji_dipisah():
    ahead = pd.Series([0.01, -0.01, 0.02, 0.03, np.nan])
    train = pd.Series([True, True, False, False, False])
    head, rows = dt.train_test(ahead, train, [("Semua", pd.Series(True, index=ahead.index))])
    assert rows == [["Semua", "2", "2", "50.0%", "100.0%", "+50.0", "+0.00%", "+2.50%"]]
    assert len(head) == len(rows[0])
    head, rows = dt.train_test(ahead, train, [("Kosong", ahead > 1)], pct=False)
    assert rows == [["Kosong", "0", "0", "-", "-", "-"]] and len(head) == 6


def test_tembus_low_high_berikutnya():
    days = pd.DataFrame({"date": ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-05"],
                         "low": [10.0, 9.0, 9.0, 1.0], "high": [20.0, 21.0, 21.0, 30.0]})
    low, high = dt.next_break(days, "low", 1440), dt.next_break(days, "high", 1440)
    assert low.iloc[:2].tolist() == [1.0, 0.0] and high.iloc[:2].tolist() == [1.0, 0.0]
    assert low.iloc[2:].isna().all()          # tanggal 4 bolong, candle terakhir belum punya lanjutan
    head, rows = dt.train_test(low, pd.Series([True, False, True, True]),
                               [("Semua", pd.Series(True, index=days.index))], False, False, [("low", low)])
    assert head[-2:] == ["Latih low", "Uji low"] and rows[0][-2:] == ["100.0%", "0.0%"]


def test_preset_setting_bernama(tmp_path):
    from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper import gmm_store
    assert gmm_store.write_preset(tmp_path, "fitur", "a", {"Use_VP": True}) == ["a"]
    assert gmm_store.write_preset(tmp_path, "chart", "a", {"Ind_VP": True}) == ["a"]
    assert gmm_store.read_presets(tmp_path, "fitur") == {"a": {"Use_VP": True}}
    assert gmm_store.write_preset(tmp_path, "fitur", "a", None) == []
    assert gmm_store.read_presets(tmp_path, "chart") == {"a": {"Ind_VP": True}}


def test_entry_di_candle_berikutnya(tmp_path):
    from numora_quant._quant_core_visual._1_data_n_research.figures import session_shapes as ss
    ret = pd.Series([0.01, -0.02, np.nan])
    assert np.allclose(dt.entry_net(ret, "long", 0.1).iloc[:2], [0.009, -0.021])
    assert np.allclose(dt.entry_net(ret, "short", 0.1).iloc[:2], [-0.011, 0.019])
    count, win, mean, total = dt.entry_stats(dt.entry_net(ret, "short", 0.1))
    assert (count, win) == (2, 0.5) and np.isclose(total, 0.008) and np.isclose(mean, 0.004)
    assert dt.entry_stats(pd.Series([np.nan]))[0] == 0

    days = pd.DataFrame({"date": ["2024-01-01", "2024-01-02"], "open": [100.0, 110], "high": [112.0, 121],
                         "low": [99.0, 104], "close": [110.0, 105]})
    opts = dict(period=30, cvd=False, cvd_line=False, cvd_percent=False, tpo=False, vp=False, delta=False,
                after=dt.next_candle(days, 1440)[:1], after_real=True, entry="short",
                entry_moves=dt.entry_moves(days, "short", 1440).iloc[:1].values.tolist())
    fig = ss.figure(tmp_path, dt.from_open(days.iloc[:1]), [100.0], [1.0], 1, 10, 1440, 25.0, opts)
    trade = next(t for t in fig.data if t.name == "Entry")
    assert np.allclose(trade.y, [10.0, 5.0]) and trade.marker.symbol[0] == "triangle-down"
    label = fig.layout.xaxis.ticktext[0]
    assert "H -10.00%" in label and "L +5.45%" in label and "C +4.55%" in label
    long = dt.entry_moves(days, "long", 1440)
    assert np.allclose(long.iloc[0], [105 / 110 - 1, 121 / 110 - 1, 104 / 110 - 1]) and long.iloc[1].isna().all()
