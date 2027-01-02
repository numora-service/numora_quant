"""Tes katalog indikator chart simulasi: daftar, pemeriksaan angka, dan nilai garis terhadap hitungan manual."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._2_strategy import chart_indicators as ci
from numora_quant._quant_core_calculation._2_strategy.strategies import STRATEGY_REGISTRY

HOUR = 3_600_000
T0 = 1_704_067_200_000  # 2024-01-01 00:00 UTC = awal session (08.00 WITA)


def bars(n: int = 400, seed: int = 5) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 30_000.0 + np.cumsum(rng.normal(0, 40, n))
    open_ = np.r_[close[0], close[:-1]]
    volume = rng.uniform(1, 9, n)
    return pd.DataFrame(
        {
            "open_time": T0 + np.arange(n, dtype="int64") * HOUR,
            "open": open_,
            "high": np.maximum(open_, close) + rng.uniform(0, 20, n),
            "low": np.minimum(open_, close) - rng.uniform(0, 20, n),
            "close": close,
            "volume": volume,
            "taker_buy_base": volume * rng.uniform(0.2, 0.8, n),
            # Kolom arsip open interest, seperti yang ditempel `sim_view` ke candle.
            ci.OI_COLUMN: 50_000.0 + np.cumsum(rng.normal(0, 100, n)),
            ci.OI_VALUE_COLUMN: 1.5e9 + np.cumsum(rng.normal(0, 1e6, n)),
            ci.GEX_NET: np.cumsum(rng.normal(0, 1e5, n)),
            ci.GEX_TOTAL: 5e6 + np.abs(np.cumsum(rng.normal(0, 1e5, n))),
            ci.GEX_CALL_WALL: 31_000.0,
            ci.GEX_PUT_WALL: 29_000.0,
            ci.RATIO_TOP_ACCOUNTS: 1.0 + rng.uniform(-0.3, 0.3, n),
            ci.RATIO_TOP_POSITIONS: 1.0 + rng.uniform(-0.3, 0.3, n),
            ci.RATIO_ALL_ACCOUNTS: 1.0 + rng.uniform(-0.3, 0.3, n),
        }
    )


def test_every_indicator_explains_itself_and_sits_in_a_known_group():
    assert len(ci.CATALOG) >= 15
    for key, indicator in ci.CATALOG.items():
        assert indicator.key == key and indicator.group in ci.GROUPS
        assert indicator.name and indicator.use and indicator.read and indicator.limits, key
        assert (indicator.function is not None) == (indicator.kind == ci.KIND_LINES), key
        indicator.clean()  # angka bawaan lolos batasnya sendiri
        assert indicator.label(indicator.defaults()).startswith(indicator.name)
    assert {"vp", "tpo", "range", "session", "delta", "volume", "aggression", "strategy"} <= set(ci.CATALOG)
    session, dragged = ci.get("session"), ci.get("range")
    assert session.kind == ci.KIND_SESSION and session.single and session.group == "Profil"
    # angka yang sama dengan profil rentang, ditambah tick TPO sendiri (bawaannya = tick Volume Profile)
    lines = dict.fromkeys(("imb_zone", "dev_vp", "dev_tpo", "median", "dev_median", "open_line"), False)
    # Tambahan 2 Jan 2027 (developing Bull dan Bear, footprint dinamis, jarak antar session): semuanya bawaan mati,
    # jadi chart yang sudah terpasang tidak berubah tampilannya.
    lines.update(dict.fromkeys(("dev_vp_bull", "dev_vp_bear", "fp_dynamic", "gap"), False), gap_bars=12)
    # Tambahan 3 Jan 2027 (posisi tiap bagian di mode Berjarak): Volume Profile dan Delta di awal session, TPO dan
    # footprint session di akhir. Tidak berpengaruh selama "gap" mati.
    lines.update(gap_lanes_end=False, gap_tpo_end=True, gap_fp_end=True)
    assert session.defaults() == {**dragged.defaults(), "tpo_ticks": dragged.defaults()["ticks_per_row"], **lines}
    assert set(ci.SESSION_CHOICES) == {"fp_dynamic", "gap", *ci.GAP_POSITION.values()}
    assert 2 <= session.defaults()["gap_bars"] <= ci.MAX_GAP_BARS
    assert set(ci.GAP_POSITION) == set(ci.GAP_SHARE) == {"fp", "tpo", "lanes"} and ci.GAP_SHARE["fp"] == 2
    assert all(ci.SESSION_CHOICES[key] == ("Awal", "Akhir") for key in ci.GAP_POSITION.values())
    assert ci.MAX_GAP_BARS < 60  # slot kosong memakai detik 1-59 sesudah candle terakhir session (chart JS)
    with pytest.raises(ci.IndicatorError):
        session.clean({"gap_bars": ci.MAX_GAP_BARS + 1})
    assert "08.00 WITA" in session.use and "arah candle 1 menit" in session.limits
    # Sumber volume: data transaksi dipakai bila ada (bawaan nyala), dan batasannya menyebut kedua sumber.
    assert dragged.defaults()["trades"] is True and not set(lines) & set(dragged.defaults())
    for profile in (session, dragged):
        assert "aggTrades" in profile.limits and "pembeli agresif" in profile.limits
    assert "tidak memakai data sesudahnya" in session.limits and "developing" in session.read
    assert session.label(session.defaults()) == "Profil session (tata letak Research) 200 tick · VA 70%"


def test_listing_is_grouped_and_searchable():
    rows = ci.listing()
    assert [row["key"] for row in rows] == [
        row["key"] for row in sorted(rows, key=lambda r: ci.GROUPS.index(r["group"]))
    ]
    assert len(rows) == len(ci.CATALOG)
    assert {row["key"] for row in ci.listing("profil")} >= {"vp", "tpo", "range", "session"}
    # Squeeze Momentum ikut ketemu: kegunaannya menyebut Bollinger Bands.
    assert [row["key"] for row in ci.listing("  BOLLINGER ")] == ["bollinger", "skrip_squeeze_momentum"]
    assert ci.listing("tidak-ada-indikator-ini") == []
    assert {row["where"] for row in rows} == {"di atas candle", "panel sendiri"}


def test_register_rejects_duplicates_and_unknown_groups():
    ema = ci.get("ema")
    with pytest.raises(ValueError, match="sudah terdaftar"):
        ci.register(ema)
    with pytest.raises(ci.IndicatorError):
        ci.get("tidak_ada")
    with pytest.raises(ci.IndicatorError):
        ci.get(None)
    assert "ema" in ci.CATALOG and ci.CATALOG["ema"] is ema


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"period": "abc"}, "angka"),
        ({"period": "2,5"}, "bilangan bulat"),
        ({"period": "0"}, "antara"),
        ({"period": str(ci.MAX_PERIOD + 1)}, "antara"),
        ({"period": True}, "angka"),
        ({"period": "nan"}, "angka"),
    ],
)
def test_clean_rejects_bad_numbers_with_a_message(values, message):
    with pytest.raises(ci.IndicatorError, match=message):
        ci.get("ema").clean(values)


def test_clean_accepts_text_decimal_comma_switches_and_ignores_unknown_keys():
    assert ci.get("ema").clean({"period": " 50 ", "lama": 3}) == {"period": 50}
    assert ci.get("bollinger").clean({"num_dev": "2,5"}) == {"period": 20, "num_dev": 2.5}
    profile = ci.get("range").clean({"vp": "0", "tpo": "1", "levels": False})
    assert profile["vp"] is False and profile["tpo"] is True and profile["levels"] is False
    with pytest.raises(ci.IndicatorError, match="nyala atau mati"):
        ci.get("range").clean({"vp": "mungkin"})
    assert ci.get("aggression").label({"lookback": 100, "spike_threshold": 2.5}) == "Aggression z-score 100"
    levels = ci.get("aggression").level_lines({"lookback": 100, "spike_threshold": 2.5})
    assert [level.value for level in levels] == [0.0, 2.5, -2.5]


def test_lines_match_manual_values_and_have_the_length_of_the_table():
    frame = bars()
    close = frame["close"]
    ema = ci.compute("ema", frame, {"period": 20})
    (ema_line,) = ema.values()
    assert ema_line.to_numpy() == pytest.approx(close.ewm(span=20, adjust=False).mean().to_numpy())
    (sma_line,) = ci.compute("sma", frame, {"period": 10}).values()
    assert sma_line.iloc[9:].to_numpy() == pytest.approx(close.rolling(10).mean().iloc[9:].to_numpy())
    assert sma_line.iloc[:9].isna().all()
    (momentum,) = ci.compute("momentum", frame, {"lookback": 24}).values()
    assert momentum.iloc[30] == pytest.approx((close.iloc[30] / close.iloc[6] - 1) * 100)
    for key, indicator in ci.CATALOG.items():
        if indicator.kind != ci.KIND_LINES:
            with pytest.raises(ci.IndicatorError):
                ci.compute(key, frame, indicator.defaults())
            continue
        lines = ci.compute(key, frame, indicator.defaults())
        assert lines and all(len(series) == len(frame) for series in lines.values()), key
        assert indicator.warmup(indicator.defaults()) >= 0


def test_lines_never_use_later_candles():
    """Nilai di candle t tidak berubah bila candle sesudah t dibuang: tidak ada garis yang melihat ke depan."""
    frame = bars(300)
    cut = 220
    for key, indicator in ci.CATALOG.items():
        if indicator.kind != ci.KIND_LINES:
            continue
        params = indicator.clean({"median": True} if key == "session_levels" else None)
        whole = ci.compute(key, frame, params)
        early = ci.compute(key, frame.iloc[:cut].copy(), params)
        for name, series in early.items():
            np.testing.assert_allclose(
                series.to_numpy(dtype=float),
                whole[name].iloc[:cut].to_numpy(dtype=float),
                rtol=1e-9,
                atol=1e-9,
                equal_nan=True,
                err_msg=f"{key} / {name}",
            )


def test_vwap_restarts_each_session_and_session_levels_come_from_yesterday():
    frame = bars(72)
    typical = (frame["high"] + frame["low"] + frame["close"]) / 3
    vwap = ci.compute("vwap", frame, ci.get("vwap").defaults())["VWAP"]
    assert vwap.iloc[0] == pytest.approx(typical.iloc[0])
    assert vwap.iloc[24] == pytest.approx(typical.iloc[24])  # candle pertama hari kedua
    day_two = slice(24, 30)
    expected = (typical[day_two] * frame["volume"][day_two]).sum() / frame["volume"][day_two].sum()
    assert vwap.iloc[29] == pytest.approx(expected)
    levels = ci.compute("session_levels", frame, {"median": True})
    by_name = {name.lower(): series for name, series in levels.items()}
    high = next(series for name, series in by_name.items() if "high" in name)
    low = next(series for name, series in by_name.items() if "low" in name)
    median = next(series for name, series in by_name.items() if "median" in name)
    assert high.iloc[:24].isna().all()  # hari pertama: tidak ada session kemarin
    assert high.iloc[30] == pytest.approx(frame["high"].iloc[:24].max())
    assert low.iloc[47] == pytest.approx(frame["low"].iloc[:24].min())
    run_high, run_low = frame["high"].iloc[24:31].max(), frame["low"].iloc[24:31].min()
    assert median.iloc[30] == pytest.approx((run_high - run_low) / 2 + run_low)  # (High - Low) / 2 + Low


def test_aggression_is_empty_without_the_taker_column():
    frame = bars().drop(columns=["taker_buy_base"])
    lines = ci.compute("aggression", frame, ci.get("aggression").defaults())
    assert all(series.isna().all() for series in lines.values())


def test_strategy_lines_agree_with_the_signals_they_explain():
    """Garis Donchian = batas yang dipakai sinyal: masuk LONG persis saat close menembus garis masuk LONG."""
    frame = bars(500, seed=9)
    spec = STRATEGY_REGISTRY["donchian_breakout"]
    lines = spec.chart_lines(frame)
    signals = spec.signals(frame)
    upper = next(series for name, series in lines.items() if name.startswith("Masuk LONG"))
    lower = next(series for name, series in lines.items() if name.startswith("Masuk SHORT"))
    longs = signals.index[signals["side"] > 0]
    shorts = signals.index[signals["side"] < 0]
    assert len(longs) and len(shorts)
    assert (frame.loc[longs, "close"] > upper.loc[longs]).all()
    assert (frame.loc[shorts, "close"] < lower.loc[shorts]).all()
    entry = int(spec.defaults["entry_period"])
    assert upper.iloc[entry + 3] == pytest.approx(frame["high"].iloc[3 : entry + 3].max())  # tanpa candle itu sendiri

    tsmom = STRATEGY_REGISTRY["tsmom"]
    (reference,) = tsmom.chart_lines(frame, {"lookback": 24}).values()
    assert reference.iloc[40] == pytest.approx(frame["close"].iloc[16])
    assert STRATEGY_REGISTRY["random_entry"].chart_lines(frame) == {}
    assert set(STRATEGY_REGISTRY["meta_donchian"].chart_lines(frame)) == set(lines)


# ---------------------------------------------------------------------- skrip kit indikator
def test_kit_scripts_join_the_catalog_under_their_own_group():
    from numora_quant._quant_core_calculation._1_data_n_research.features.kit import (
        SCRIPTS,
        examples,
        indicator,
        inputs,
    )

    ci.sync_scripts()
    for key in examples.__all__:
        entry = ci.get(ci.SCRIPT_PREFIX + key)
        spec = SCRIPTS[key]
        assert (entry.kind, entry.group, entry.script, entry.name) == (ci.KIND_SCRIPT, "Skrip", key, spec.name)
        assert (entry.use, entry.read, entry.limits) == (spec.use, spec.read, spec.limits)
        assert entry.pane == (ci.PANE_PRICE if spec.overlay else ci.PANE_OWN) and entry.function is None
        assert entry.defaults() == spec.defaults()
    rsi = ci.get("skrip_contoh_rsi")
    assert [(p.key, p.label, p.default, p.kind, p.minimum, p.maximum) for p in rsi.params] == [
        ("period", "Periode", 14, ci.INT, 2, 5000),
        ("upper", "Batas atas", 70, ci.INT, 50, 100),
        ("lower", "Batas bawah", 30, ci.INT, 0, 50),
    ]
    assert rsi.clean({"period": "21"})["period"] == 21 and rsi.warmup({"period": 21}) == 210
    with pytest.raises(ci.IndicatorError, match="Periode"):
        rsi.clean({"period": "1"})
    rows = [row for row in ci.listing() if row["group"] == "Skrip"]
    assert {row["key"] for row in rows} >= {ci.SCRIPT_PREFIX + key for key in examples.__all__}
    assert ci.listing("zigzag")[0]["key"] == "skrip_contoh_zigzag"
    assert ci.listing()[-1]["group"] == "Skrip"  # kelompok Skrip tampil paling akhir
    with pytest.raises(ci.IndicatorError, match="tidak berupa garis"):
        ci.compute("skrip_contoh_rsi", bars(), rsi.defaults())

    before = dict(SCRIPTS)
    try:  # skrip yang didaftarkan belakangan muncul tanpa memuat ulang apa pun; kelompok asing -> "Skrip"
        indicator(
            "Uji susulan",
            use="a",
            read="b",
            limits="c",
            key="rsi",
            group="Tidak ada",
            inputs=(inputs.float("mult", 2.0, "Pengali", minval=0.5, maxval=4),),
        )(lambda s: s.plot(s.close))
        late = ci.get("skrip_rsi")  # tidak bertabrakan dengan indikator bawaan "rsi"
        assert late.group == "Skrip" and late.params[0].kind == ci.FLOAT and ci.get("rsi").kind == ci.KIND_LINES
    finally:
        SCRIPTS.clear()
        SCRIPTS.update(before)
        ci.CATALOG.pop("skrip_rsi", None)


def test_cvd_adds_the_taker_delta_and_restarts_each_session_when_asked():
    frame = bars(72)
    delta = 2.0 * frame["taker_buy_base"] - frame["volume"]  # beli agresif - jual agresif
    whole = ci.compute("cvd", frame, {"reset": False})["CVD"]
    np.testing.assert_allclose(whole.to_numpy(), delta.cumsum().to_numpy())
    daily = ci.compute("cvd", frame, ci.get("cvd").defaults())["CVD"]  # bawaan: mulai nol tiap session
    assert daily.iloc[0] == pytest.approx(delta.iloc[0]) and daily.iloc[24] == pytest.approx(delta.iloc[24])
    assert daily.iloc[47] == pytest.approx(delta.iloc[24:48].sum())
    assert len(daily) == len(frame) and not daily.isna().any()

    holes = frame.copy()
    holes.loc[5, "taker_buy_base"] = np.nan  # candle tanpa angka taker tidak menggeser garis
    patched = ci.compute("cvd", holes, {"reset": False})["CVD"]
    assert patched.iloc[5] == pytest.approx(patched.iloc[4])

    indicator = ci.get("cvd")
    assert indicator.single and indicator.group == "Order flow" and indicator.defaults() == {"reset": True}
    with pytest.raises(ci.IndicatorError, match="taker buy"):
        ci.compute("cvd", frame.drop(columns=["taker_buy_base"]), indicator.defaults())


def test_session_profile_has_its_own_tpo_tick_and_profile_keys_name_every_profile():
    session = ci.get("session")
    assert session.clean({"tpo_ticks": "50"})["tpo_ticks"] == 50
    assert session.clean(None)["tpo_ticks"] == session.clean(None)["ticks_per_row"]
    with pytest.raises(ci.IndicatorError, match="antara"):
        session.clean({"tpo_ticks": 0})
    assert "tpo_ticks" not in ci.get("range").defaults()  # profil rentang tetap satu tick
    assert ci.PROFILE_KEYS == ("vp", "tpo", "range", "session")
    assert all(ci.get(key).kind != ci.KIND_LINES for key in ci.PROFILE_KEYS)


def test_gamma_exposure_reads_the_attached_archive_columns_and_says_what_to_download():
    names = (ci.GEX_NET, ci.GEX_TOTAL, ci.GEX_CALL_WALL, ci.GEX_PUT_WALL)
    frame = pd.DataFrame(
        {
            "close": [10.0, 11.0, 12.0],
            ci.GEX_NET: [2_000_000.0, float("nan"), -500_000.0],
            ci.GEX_TOTAL: [6_000_000.0, float("nan"), 4_000_000.0],
            ci.GEX_CALL_WALL: [30_000.0, float("nan"), 31_000.0],
            ci.GEX_PUT_WALL: [26_000.0, float("nan"), 27_000.0],
        }
    )
    assert ci.GEX_KEYS == {"gex", "gex_walls"}
    spec = ci.get("gex")
    lines = ci.compute("gex", frame, spec.defaults())
    assert list(lines) == ["Net GEX (juta USDT per 1%)", "Total GEX"]  # satuan: juta USDT
    assert lines["Net GEX (juta USDT per 1%)"].iloc[[0, 2]].tolist() == [2.0, -0.5] and lines["Total GEX"].iloc[0] == 6
    assert np.isnan(lines["Net GEX (juta USDT per 1%)"].iloc[1])  # jam tanpa potret tidak ditambal
    assert list(ci.compute("gex", frame, {"total": False})) == ["Net GEX (juta USDT per 1%)"]
    assert spec.pane == ci.PANE_OWN and spec.single and spec.dashed == ("Total GEX",)
    assert [(level.value, level.title) for level in spec.levels] == [(0.0, "0")]
    assert spec.label({"total": False}).endswith("net") and spec.label({"total": True}).endswith("net dan total")
    walls = ci.compute("gex_walls", frame, ci.get("gex_walls").defaults())
    assert np.isnan(walls["Call wall"].iloc[2])  # harga 12, wall 31.000: jauh di luar 25%, tidak digambar
    near = frame.assign(close=[28_000.0, 28_000.0, 28_000.0])
    walls = ci.compute("gex_walls", near, ci.get("gex_walls").defaults())
    assert walls["Call wall"].iloc[2] == 31_000.0 and walls["Put wall"].iloc[0] == 26_000.0
    tight = ci.compute("gex_walls", near, {"max_distance": 5.0})  # 31.000 berjarak 10,7% dari 28.000
    assert np.isnan(tight["Call wall"].iloc[2]) and tight["Put wall"].iloc[2] == 27_000.0
    assert ci.get("gex_walls").label({"max_distance": 25.0}).endswith("maks 25%")
    assert ci.get("gex_walls").pane == ci.PANE_PRICE and ci.get("gex_walls").dashed == ("Put wall",)
    # Wall = open interest terbesar; kolom wall menurut GEX dari versi lama tidak dibaca.
    assert (ci.GEX_CALL_WALL, ci.GEX_PUT_WALL) == ("call_oi_wall", "put_oi_wall")
    assert "open interest" in ci.get("gex_walls").use and "53,8%" in ci.get("gex_walls").limits
    for key in ci.GEX_KEYS:
        text = ci.get(key).limits
        assert "18 Mei sampai 23 Okt 2023" in text and "Belum pernah diuji sebagai sinyal" in text
        assert "kamu kumpulkan sendiri" in text and "2023" not in ci.get(key).name
        with pytest.raises(ci.IndicatorError, match="sync_option_gex.py"):
            ci.compute(key, frame.drop(columns=list(names)), ci.get(key).defaults())
        with pytest.raises(ci.IndicatorError, match="collect_option_gex.py"):
            ci.compute(key, frame.assign(**dict.fromkeys(names, float("nan"))), ci.get(key).defaults())


def test_open_interest_reads_the_attached_archive_columns_and_says_what_to_download():
    frame = pd.DataFrame(
        {
            "open_time": [0, 1, 2, 3],
            ci.OI_COLUMN: [100.0, 110.0, float("nan"), 121.0],
            ci.OI_VALUE_COLUMN: [1.0, 2.0, float("nan"), 4.0],
        }
    )
    assert ci.METRICS_KEYS == {"open_interest", "oi_change", "long_short_ratio"}
    level = ci.compute("open_interest", frame, ci.get("open_interest").defaults())["OI (koin)"]
    assert level.iloc[:2].tolist() == [100.0, 110.0] and level.isna().tolist() == [False, False, True, False]
    assert ci.compute("open_interest", frame, {"usdt": True})["OI (USDT)"].iloc[3] == 4.0
    change = ci.compute("oi_change", frame, ci.get("oi_change").defaults())["Perubahan OI (%)"]
    assert change.iloc[1] == pytest.approx(10.0) and change.isna().tolist() == [True, False, True, True]
    assert ci.get("oi_change").warmup({"period": 3}) == 3
    assert ci.get("open_interest").label({"usdt": False}) == "Open interest (futures) koin"
    for key in ("open_interest", "oi_change"):
        with pytest.raises(ci.IndicatorError, match="sync_open_interest.py"):
            ci.compute(key, frame.drop(columns=[ci.OI_COLUMN, ci.OI_VALUE_COLUMN]), ci.get(key).defaults())
        with pytest.raises(ci.IndicatorError, match="sync_open_interest.py"):
            ci.compute(
                key,
                frame.assign(**{ci.OI_COLUMN: float("nan"), ci.OI_VALUE_COLUMN: float("nan")}),
                {**ci.get(key).defaults()},
            )


def test_long_short_ratio_draws_only_the_switched_on_lines_and_keeps_archive_holes():
    frame = pd.DataFrame(
        {
            "open_time": [0, 1, 2],
            ci.RATIO_TOP_ACCOUNTS: [1.5, float("nan"), 0.8],
            ci.RATIO_TOP_POSITIONS: [1.1, float("nan"), 0.9],
            ci.RATIO_ALL_ACCOUNTS: [2.0, 2.1, 0.7],
        }
    )
    spec = ci.get("long_short_ratio")
    lines = ci.compute("long_short_ratio", frame, spec.defaults())
    assert list(lines) == ["Trader besar, akun", "Trader besar, posisi", "Semua akun"]
    assert lines["Trader besar, akun"].iloc[[0, 2]].tolist() == [1.5, 0.8] and lines["Semua akun"].iloc[1] == 2.1
    assert np.isnan(lines["Trader besar, posisi"].iloc[1])  # potret kosong di arsip tidak ditambal
    one = ci.compute("long_short_ratio", frame, spec.clean({"top_accounts": False, "all_accounts": False}))
    assert list(one) == ["Trader besar, posisi"]
    assert (
        spec.pane == ci.PANE_OWN
        and spec.single
        and [(level.value, level.title) for level in spec.levels] == [(1.0, "1")]
    )
    assert "20% akun" in spec.read and "bukan long dibanding short seluruh pasar" in spec.limits
    assert "Belum pernah diuji sebagai sinyal" in spec.limits
    with pytest.raises(ci.IndicatorError, match="satu garis"):
        ci.compute("long_short_ratio", frame, dict.fromkeys(("top_accounts", "top_positions", "all_accounts"), False))
    with pytest.raises(ci.IndicatorError, match="sync_open_interest.py"):
        ci.compute("long_short_ratio", frame[["open_time"]], spec.defaults())


def test_taker_ratio_is_aggressive_buy_over_aggressive_sell_from_the_candle_itself():
    frame = pd.DataFrame({"volume": [10.0, 10.0, 4.0, 5.0], "taker_buy_base": [6.0, 2.0, 4.0, float("nan")]})
    spec = ci.get("taker_ratio")
    ratio = ci.compute("taker_ratio", frame, spec.defaults())["Beli/jual taker"]
    assert ratio.iloc[:2].tolist() == [pytest.approx(1.5), pytest.approx(0.25)]
    assert np.isnan(ratio.iloc[2]) and np.isnan(ratio.iloc[3])  # tanpa jual agresif, atau tanpa data: kosong
    two = ci.compute("taker_ratio", frame, {"period": 2})["Beli/jual taker"]
    assert np.isnan(two.iloc[0]) and two.iloc[1] == pytest.approx(8 / 12) and two.iloc[2] == pytest.approx(6 / 8)
    assert spec.pane == ci.PANE_OWN and spec.warmup({"period": 5}) == 5 and "taker_ratio" not in ci.METRICS_KEYS
    assert [(level.value, level.title) for level in spec.levels] == [(1.0, "1")]
    assert "Belum pernah diuji sebagai sinyal" in spec.limits
    with pytest.raises(ci.IndicatorError, match="taker buy"):
        ci.compute("taker_ratio", frame[["volume"]], spec.defaults())


def test_gamma_per_strike_is_a_profile_drawn_by_the_chart_not_a_line():
    spec = ci.get(ci.GEX_STRIKES)
    assert (spec.kind, spec.pane, spec.group, spec.single) == (ci.KIND_STRIKES, ci.PANE_PRICE, "Order flow", True)
    assert spec.function is None and ci.GEX_STRIKES not in ci.GEX_KEYS  # datanya tabel kontrak, bukan kolom bars
    assert spec.defaults() == {"span": 15.0, "width": 22.0, "split": False, "fit": False}
    assert spec.label(spec.defaults()).endswith("maks 15% net")
    assert spec.label({**spec.defaults(), "split": True}).endswith("maks 15% call dan put")
    assert all(item.hint for item in spec.params)
    assert "juta USDT per gerak harga 1%" in spec.read and "KONVENSI" in spec.limits
    assert "18 Mei sampai 23 Okt 2023" in spec.limits and "Belum pernah diuji sebagai sinyal" in spec.limits
    with pytest.raises(ci.IndicatorError):
        ci.compute(ci.GEX_STRIKES, pd.DataFrame({"close": [1.0]}), spec.defaults())
