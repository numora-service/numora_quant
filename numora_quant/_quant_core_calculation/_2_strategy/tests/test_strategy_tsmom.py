"""Time series momentum (`tsmom`): hitungan tangan, kausalitas, kontrak sinyal, dan perilaku di mesin backtest.

Semua data buatan (2024, di luar holdout). Tidak ada data asli dan tidak ada jaringan.
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._2_strategy._common import batch_atr
from numora_quant._quant_core_calculation._2_strategy.risk import SymbolFilters
from numora_quant._quant_core_calculation._2_strategy.strategies import (
    STRATEGY_REGISTRY,
    get_strategy,
    validate_signals,
)
from numora_quant._quant_core_calculation._2_strategy.strategies import tsmom as tsmom_module
from numora_quant._quant_core_calculation._2_strategy.strategies.tsmom import history_needed, momentum, tsmom
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.engine import (
    EXIT_END,
    EXIT_SIGNAL,
    EXIT_STOP,
    BacktestConfig,
    run_backtest,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.lookahead import check_no_lookahead

T0 = 1_704_067_200_000  # 2024-01-01 00:00 UTC
HOUR = 3_600_000
FILTERS = SymbolFilters("BTCUSDT", Decimal("0.1"), Decimal("0.001"), Decimal("0.001"), Decimal("5"))
CONFIG = BacktestConfig(filters=FILTERS)
PARAMS = {"lookback": 2, "atr_period": 2, "atr_mult": 2.0, "allow_short": True}

#            0    1    2    3    4    5    6    7    8    9
CLOSES = [100, 101, 102, 103, 101, 100, 100, 101, 102, 99]
# momentum = close t / close t-2 - 1:
#            -    -    +    +    -    -    -    +    +    -
SIGN = [0, 0, 1, 1, -1, -1, -1, 1, 1, -1]


def bars_from_closes(closes: list[float], spread: float = 0.5) -> pd.DataFrame:
    close = np.asarray(closes, dtype=float)
    open_ = np.r_[close[0], close[:-1]]
    return pd.DataFrame(
        {
            "open_time": T0 + np.arange(len(close), dtype="int64") * HOUR,
            "open": open_,
            "high": np.maximum(open_, close) + spread,
            "low": np.minimum(open_, close) - spread,
            "close": close,
            "volume": 1.0,
        }
    )


def bars_from_rows(rows: list[tuple[float, float, float, float]]) -> pd.DataFrame:
    frame = pd.DataFrame(rows, columns=["open", "high", "low", "close"], dtype=float)
    frame.insert(0, "open_time", T0 + np.arange(len(rows), dtype="int64") * HOUR)
    frame["volume"] = 1.0
    return frame


def random_walk(n: int, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    return bars_from_closes(list(30_000 * np.exp(np.cumsum(rng.normal(0, 0.004, n)))), spread=20.0)


# ---------------------------------------------------------------- momentum
def test_momentum_hitungan_tangan():
    close = pd.Series([100.0, 110.0, 99.0, 121.0])
    out = momentum(close, 2)
    assert out.iloc[:2].isna().all()
    assert out.iloc[2] == pytest.approx(99.0 / 100.0 - 1.0)
    assert out.iloc[3] == pytest.approx(121.0 / 110.0 - 1.0)
    assert momentum(close, 1).tolist()[1:] == pytest.approx([0.1, -0.1, 121.0 / 99.0 - 1.0])
    assert momentum(pd.Series([1, 2, 4]), 1).iloc[2] == 1.0  # bilangan bulat dihitung sebagai float


@pytest.mark.parametrize("lookback", [0, -1, -84])
def test_lookback_kurang_dari_satu_ditolak(lookback):
    with pytest.raises(ValueError, match="lookback minimal 1"):
        momentum(pd.Series([1.0, 2.0]), lookback)
    with pytest.raises(ValueError, match="lookback minimal 1"):
        tsmom(bars_from_closes(CLOSES), {**PARAMS, "lookback": lookback})


@pytest.mark.parametrize("atr_mult", [0, 0.0, -1.0])
def test_atr_mult_tidak_positif_ditolak(atr_mult):
    with pytest.raises(ValueError, match="atr_mult harus lebih besar dari nol"):
        tsmom(bars_from_closes(CLOSES), {**PARAMS, "atr_mult": atr_mult})


# ---------------------------------------------------------------- sinyal dihitung tangan
def test_sinyal_hitungan_tangan_masuk_saat_tanda_berubah_dan_keluar_saat_tidak_searah():
    bars = bars_from_closes(CLOSES)
    out = tsmom(bars, PARAMS)
    assert np.sign(momentum(bars["close"], 2)).fillna(0).tolist() == SIGN
    # Masuk hanya saat tanda berubah; selama tanda sama tidak masuk ulang (candle 3, 5, 6, 8).
    assert out["side"].tolist() == [0, 0, 1, 0, -1, 0, 0, 1, 0, -1]
    assert out["exit_long"].tolist() == [s != 1 for s in SIGN]
    assert out["exit_short"].tolist() == [s != -1 for s in SIGN]
    atr = batch_atr(bars, 2)
    for t in (2, 7):
        assert out["stop"].iloc[t] == pytest.approx(CLOSES[t] - 2.0 * atr.iloc[t])
    for t in (4, 9):
        assert out["stop"].iloc[t] == pytest.approx(CLOSES[t] + 2.0 * atr.iloc[t])
    assert out["stop"].drop(index=[2, 4, 7, 9]).isna().all()
    assert out["side"].dtype == "int8" and out["exit_long"].dtype == bool
    assert list(out.columns) == ["side", "stop", "take_profit", "exit_long", "exit_short"]
    assert out["take_profit"].isna().all()


def test_pembalikan_long_ke_short_di_candle_yang_sama():
    out = tsmom(bars_from_closes(CLOSES), PARAMS)
    assert bool(out["exit_long"].iloc[4]) and out["side"].iloc[4] == -1
    assert bool(out["exit_short"].iloc[7]) and out["side"].iloc[7] == 1


def test_momentum_tepat_nol_menutup_kedua_arah_dan_tidak_masuk():
    #        0    1    2    3    4    5
    closes = [100, 101, 102, 101, 102, 103]
    # momentum:  -    -    +    0    0    +   (101/101 dan 102/102 tepat nol)
    out = tsmom(bars_from_closes(closes), PARAMS)
    assert out["side"].tolist() == [0, 0, 1, 0, 0, 1]  # kembali positif sesudah nol = masuk lagi
    assert out["exit_long"].tolist() == [True, True, False, True, True, False]
    assert out["exit_short"].tolist() == [True] * 6


def test_allow_short_false_tidak_pernah_short_tetapi_tetap_keluar_long():
    out = tsmom(bars_from_closes(CLOSES), {**PARAMS, "allow_short": False})
    assert out["side"].tolist() == [0, 0, 1, 0, 0, 0, 0, 1, 0, 0]
    assert bool(out["exit_long"].iloc[4]) and np.isnan(out["stop"].iloc[4])
    assert out["exit_short"].tolist() == [s != -1 for s in SIGN]


def test_stop_long_yang_tidak_positif_dibuang():
    # Harga kecil dengan rentang candle lebar: ATR jauh lebih besar dari close.
    closes = [1.0, 1.1, 1.2, 1.3, 1.0, 0.9]
    bars = bars_from_closes(closes, spread=5.0)
    out = tsmom(bars, PARAMS)
    atr = batch_atr(bars, 2)
    assert closes[2] - 2.0 * atr.iloc[2] <= 0  # stop LONG candle 2 akan negatif
    assert out["side"].iloc[2] == 0 and np.isnan(out["stop"].iloc[2])
    assert out["side"].iloc[3] == 0  # tanda sama: tidak dicoba lagi
    assert out["side"].iloc[4] == -1 and out["stop"].iloc[4] == pytest.approx(1.0 + 2.0 * atr.iloc[4])
    validate_signals(out, bars)


def test_stop_tepat_nol_juga_dibuang(monkeypatch):
    # ATR dibuat tepat close / 2, jadi close - 2 x ATR = 0 persis (tanpa galat float).
    bars = bars_from_closes(CLOSES)
    monkeypatch.setattr(tsmom_module, "batch_atr", lambda frame, period: frame["close"].astype(float) / 2.0)
    out = tsmom(bars, PARAMS)
    assert out["side"].tolist() == [0, 0, 0, 0, -1, 0, 0, 0, 0, -1]  # LONG dibuang, SHORT (stop 2 x close) tetap
    assert out["stop"].iloc[4] == 2.0 * CLOSES[4]
    validate_signals(out, bars)


def test_atr_belum_siap_berarti_tanpa_sinyal():
    bars = bars_from_closes(CLOSES)
    out = tsmom(bars, {**PARAMS, "lookback": 1, "atr_period": 5})
    atr = batch_atr(bars, 5)
    assert atr.iloc[:4].isna().all() and atr.iloc[4:].notna().all()
    # Momentum 1 candle: + + + - - 0 + + -. Perubahan tanda di candle 1 dan 4 terjadi sebelum ATR siap.
    assert (out["side"].iloc[:4] == 0).all()
    assert out["side"].tolist() == [0, 0, 0, 0, -1, 0, 0, 1, 0, -1]


def test_atr_nol_berarti_tanpa_sinyal():
    # Tanpa rentang candle dan tanpa selisih close: ATR(1) candle 2 tepat nol, padahal momentum positif.
    bars = bars_from_closes([100, 101, 101], spread=0.0)
    assert batch_atr(bars, 1).iloc[2] == 0.0
    out = tsmom(bars, {**PARAMS, "atr_period": 1})
    assert out["side"].tolist() == [0, 0, 0]


def test_tanpa_data_cukup_tidak_ada_sinyal():
    out = tsmom(bars_from_closes([100, 101]), PARAMS)
    assert out["side"].tolist() == [0, 0] and out["exit_long"].all() and out["exit_short"].all()


def test_parameter_teks_angka_diterima_seperti_bilangan():
    bars = bars_from_closes(CLOSES)
    a = tsmom(bars, PARAMS)
    b = tsmom(bars, {"lookback": "2", "atr_period": "2", "atr_mult": "2.0", "allow_short": True})
    assert a.equals(b)


# ---------------------------------------------------------------- terdaftar dan kontrak
def test_terdaftar_dengan_parameter_bawaan():
    spec = get_strategy("tsmom")
    assert spec is STRATEGY_REGISTRY["tsmom"] and spec.function is tsmom
    assert dict(spec.defaults) == {"lookback": 84, "atr_period": 14, "atr_mult": 3.0, "allow_short": True}
    assert spec.description and spec.note


def test_lolos_validate_signals_pada_jalan_acak():
    bars = random_walk(1500, seed=4)
    spec = get_strategy("tsmom")
    raw = tsmom(bars, spec.params())
    checked = spec.signals(bars)
    assert checked.equals(validate_signals(raw, bars))
    assert checked.equals(raw)
    longs, shorts = checked["side"] == 1, checked["side"] == -1
    assert longs.sum() > 3 and shorts.sum() > 3
    assert (checked.loc[longs, "stop"] < bars.loc[longs, "close"]).all()
    assert (checked.loc[shorts, "stop"] > bars.loc[shorts, "close"]).all()
    # Tidak pernah dua sinyal searah berturut-turut tanpa tanda berubah di antaranya.
    sign = np.sign(momentum(bars["close"], 84)).fillna(0)
    entries = checked["side"] != 0
    assert (sign[entries] != sign.shift(1).fillna(0)[entries]).all()
    assert (checked.loc[entries, "side"] == sign[entries]).all()


# ---------------------------------------------------------------- kausalitas
def test_baris_lampau_tidak_berubah_saat_data_dipotong():
    bars = random_walk(400, seed=7)
    params = {**PARAMS, "lookback": 12, "atr_period": 14}
    full = tsmom(bars, params)
    for cut in (30, 101, 250, 399):
        head = bars.iloc[:cut]
        assert full.iloc[:cut].equals(tsmom(head, params))


def test_baris_lampau_tidak_berubah_saat_candle_sesudahnya_diubah():
    bars = random_walk(300, seed=8)
    params = {**PARAMS, "lookback": 10, "atr_period": 14}
    full = tsmom(bars, params)
    t = 150
    changed = bars.copy()
    changed.loc[t + 1 :, ["open", "high", "low", "close"]] *= 1.7
    changed.loc[t + 1 :, "high"] += 500.0
    other = tsmom(changed, params)
    assert full.iloc[: t + 1].equals(other.iloc[: t + 1])
    assert not full.iloc[t + 1 :].equals(other.iloc[t + 1 :])


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_lolos_pemeriksa_look_ahead_proyek(seed):
    bars = random_walk(800, seed=seed)
    report = check_no_lookahead(tsmom, bars, dict(get_strategy("tsmom").defaults), n_cuts=8, seed=seed)
    assert report.ok, report.first_mismatch
    assert len(report.cuts) >= 2


def test_pemeriksa_look_ahead_menangkap_versi_yang_mengintip():
    # Kontrol: tsmom yang memakai close candle berikutnya harus gagal, supaya lulusnya tes di atas berarti.
    def peeking(bars: pd.DataFrame, params: dict) -> pd.DataFrame:
        shifted = bars.copy()
        shifted["close"] = bars["close"].shift(-1).fillna(bars["close"])
        return tsmom(shifted, params)

    report = check_no_lookahead(peeking, random_walk(800, seed=3), dict(PARAMS))
    assert not report.ok


# ---------------------------------------------------------------- lewat mesin backtest
def test_sesudah_stop_tidak_masuk_lagi_sampai_tanda_momentum_berubah():
    rows = [
        (100.0, 100.5, 99.5, 100.0),  # 0
        (100.0, 101.5, 99.5, 101.0),  # 1
        (101.0, 102.5, 100.5, 102.0),  # 2  momentum + -> sinyal LONG
        (102.0, 103.5, 101.5, 103.0),  # 3  masuk di harga buka
        (103.0, 103.5, 95.0, 103.2),  # 4  low menembus stop -> keluar STOP; momentum masih +
        (103.2, 104.0, 103.0, 104.0),  # 5  masih +: tidak masuk ulang
        (104.0, 105.0, 103.5, 105.0),  # 6  masih +
        (105.0, 105.0, 100.5, 101.0),  # 7  101/104 - 1 < 0 -> sinyal SHORT
        (101.0, 101.5, 100.5, 101.0),  # 8  masuk SHORT di harga buka
        (101.0, 101.5, 100.5, 101.0),  # 9
    ]
    bars = bars_from_rows(rows)
    params = {**PARAMS, "atr_mult": 1.0}
    signals = get_strategy("tsmom").signals(bars, params)
    assert signals["side"].tolist() == [0, 0, 1, 0, 0, 0, 0, -1, 0, 0]
    result = run_backtest(bars, signals, CONFIG)
    trades = result.trades
    assert list(trades["side"]) == ["LONG", "SHORT"]
    assert trades["exit_reason"].iloc[0] == EXIT_STOP
    assert (
        trades["entry_time"].iloc[0] == T0 + 3 * HOUR and trades["exit_time"].iloc[0] == T0 + 5 * HOUR - 1
    )  # stop dicatat di akhir candle 4
    assert trades["entry_time"].iloc[1] == T0 + 8 * HOUR  # tidak ada trade di candle 5-7
    assert result.entry_signals == 2 and result.ignored_in_position == 0
    assert trades["entry_price"].iloc[1] == pytest.approx(101.0 * (1 - result.slippage_rate))


def test_pembalikan_terisi_di_harga_buka_candle_berikutnya():
    bars = bars_from_closes(CLOSES)
    params = {**PARAMS, "atr_mult": 5.0}  # stop jauh: hanya sinyal yang menutup posisi
    result = run_backtest(bars, get_strategy("tsmom").signals(bars, params), CONFIG)
    trades = result.trades
    slip = result.slippage_rate
    assert list(trades["side"]) == ["LONG", "SHORT", "LONG"]
    assert list(trades["exit_reason"]) == [EXIT_SIGNAL, EXIT_SIGNAL, EXIT_END]
    opens = bars["open"].to_numpy()
    # LONG dari sinyal candle 2 masuk di buka candle 3; pembalikan sinyal candle 4 di buka candle 5.
    assert trades["entry_time"].iloc[0] == T0 + 3 * HOUR
    assert trades["entry_price"].iloc[0] == pytest.approx(opens[3] * (1 + slip))
    assert trades["exit_time"].iloc[0] == trades["entry_time"].iloc[1] == T0 + 5 * HOUR
    assert trades["exit_price"].iloc[0] == pytest.approx(opens[5] * (1 - slip))
    assert trades["entry_price"].iloc[1] == pytest.approx(opens[5] * (1 - slip))
    # SHORT -> LONG dari sinyal candle 7 di buka candle 8; sinyal candle 9 (terakhir) tidak pernah dijalankan.
    assert trades["exit_time"].iloc[1] == trades["entry_time"].iloc[2] == T0 + 8 * HOUR
    assert trades["exit_price"].iloc[1] == pytest.approx(opens[8] * (1 + slip))
    assert trades["entry_price"].iloc[2] == pytest.approx(opens[8] * (1 + slip))
    assert result.entry_signals == 3


def test_backtest_jalan_acak_tidak_berubah_oleh_data_masa_depan():
    bars = random_walk(900, seed=11)
    spec = get_strategy("tsmom")
    params = {"lookback": 24}
    config = dataclasses.replace(CONFIG, close_at_end=False)
    full = run_backtest(bars, spec.signals(bars, params), config)
    head = bars.iloc[:600].reset_index(drop=True)
    part = run_backtest(head, spec.signals(head, params), config)
    assert part.n_trades > 0
    assert full.trades.iloc[: part.n_trades].equals(part.trades)


# ---------------------------------------------------------------- tindak lanjut tinjauan M9
@pytest.mark.parametrize("bad", [0.0, -1.0, float("nan"), float("inf")])
@pytest.mark.parametrize("where", [0, 1, 2])
def test_close_nol_negatif_kosong_atau_tak_terhingga_ditolak(bad, where):
    """Dulu close [0, 100, 101] memberi LONG dari pembagian nol, dan [100, 101, 0] memberi SHORT."""
    closes = [100.0, 101.0, 102.0]
    closes[where] = bad
    bars = bars_from_rows([(100.0, 103.0, 99.0, value) for value in closes])
    with pytest.raises(ValueError, match="close harus angka positif"):
        tsmom(bars, PARAMS)
    with pytest.raises(ValueError, match="close harus angka positif"):
        momentum(pd.Series(closes), 2)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"atr_period": 0}, "atr_period minimal 1"),
        ({"atr_period": -3}, "atr_period minimal 1"),
        ({"atr_mult": float("nan")}, "atr_mult harus lebih besar dari nol dan terhingga"),
        ({"atr_mult": float("inf")}, "atr_mult harus lebih besar dari nol dan terhingga"),
        ({"atr_mult": 0.0}, "atr_mult harus lebih besar dari nol dan terhingga"),
    ],
)
def test_parameter_tidak_sah_ditolak_dengan_pesan_jelas(changes, message):
    with pytest.raises(ValueError, match=message):
        tsmom(bars_from_closes(CLOSES), {**PARAMS, **changes})


def test_riwayat_yang_dibutuhkan():
    assert history_needed({"lookback": 2, "atr_period": 2}) == 4
    assert history_needed({"lookback": 84, "atr_period": 14}) == 86
    assert history_needed({"lookback": 3, "atr_period": 50}) == 51
    spec = get_strategy("tsmom")
    assert spec.history_needed() == 86 and spec.history_needed({"lookback": 720}) == 722
    assert get_strategy("donchian_breakout").history_needed() == 0  # strategi tanpa syarat riwayat


def test_baris_terakhir_pada_riwayat_minimal_sama_dengan_riwayat_penuh():
    """Dengan `history_needed` candle terakhir, tanda momentum t-1 sudah ada: tidak ada masuk ulang semu."""
    bars = random_walk(400, seed=5)
    full = tsmom(bars, PARAMS)
    need = history_needed(PARAMS)
    assert int((full["side"] != 0).sum()) > 20
    for t in range(need - 1, len(bars)):
        window = bars.iloc[t - need + 1 : t + 1].reset_index(drop=True)
        last = tsmom(window, PARAMS).iloc[-1]
        assert int(last["side"]) == int(full["side"].iloc[t]), t
        assert bool(last["exit_long"]) == bool(full["exit_long"].iloc[t])
        assert bool(last["exit_short"]) == bool(full["exit_short"].iloc[t])


def test_kontrol_riwayat_kurang_satu_candle_memang_menghasilkan_sinyal_semu():
    """Inilah cacat yang dijaga engine: dengan lookback + 1 candle, tiap candle searah terbaca sinyal baru."""
    bars = bars_from_closes([100.0 + i for i in range(30)])
    full = tsmom(bars, PARAMS)
    assert int((full["side"] != 0).sum()) == 1  # riwayat penuh: satu kali masuk
    short = history_needed(PARAMS) - 1
    extra = sum(
        int(tsmom(bars.iloc[t - short + 1 : t + 1].reset_index(drop=True), PARAMS)["side"].iloc[-1] != 0)
        for t in range(short - 1, len(bars))
    )
    assert extra > 1
