"""Tes risk engine (M3). Semua memakai angka buatan; tidak ada jaringan dan tidak ada order."""

from __future__ import annotations

import json
import math
import random
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.features.incremental import FeaturePipeline
from numora_quant._quant_core_calculation._1_data_n_research.features.incremental.batch import session_ids
from numora_quant._quant_core_calculation._1_data_n_research.io.base import DataSourceError
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_client import BinanceRestClient
from numora_quant._quant_core_calculation._1_data_n_research.tests._binance_fakes import FakeResponse, FakeSession
from numora_quant._quant_core_calculation._2_strategy import risk
from numora_quant._quant_core_calculation._2_strategy.risk import (
    AccountState,
    OrderIntent,
    Position,
    RiskConfig,
    RiskEngine,
    RiskTimeError,
    SymbolFilters,
    atr_stop_price,
    cost_share,
    fetch_symbol_filters,
    floor_to_step,
    load_symbol_filters,
    loss_per_unit,
    qty_for_risk,
    round_price,
    save_symbol_filters,
    stop_fraction,
    tighten_stop_to_tick,
)
from numora_quant._quant_core_calculation._2_strategy.risk import models as m
from numora_quant._quant_core_calculation._2_strategy.risk.cli import describe, main
from numora_quant._quant_core_calculation._2_strategy.risk.engine import KILL_FILE, MANUAL, MAX_DRAWDOWN

MINUTE = 60_000
HOUR = 3_600_000
DAY = 86_400_000
T0 = 1_798_243_200_000  # 2026-12-26 00:00:00 UTC = 08.00 WITA, awal sebuah session
SYMBOL = "BTCUSDT"
# Angka aturan bursa di bawah adalah angka buatan untuk tes, bukan angka resmi Binance.
FILTERS = SymbolFilters(
    symbol=SYMBOL,
    tick_size=Decimal("0.1"),
    step_size=Decimal("0.001"),
    min_qty=Decimal("0.001"),
    min_notional=Decimal("100"),
)
ETH = SymbolFilters(
    symbol="ETHUSDT",
    tick_size=Decimal("0.01"),
    step_size=Decimal("0.01"),
    min_qty=Decimal("0.01"),
    min_notional=Decimal("20"),
)


def make_engine(**overrides) -> RiskEngine:
    kill_file = overrides.pop("kill_file", None)
    filters = overrides.pop("filters", {SYMBOL: FILTERS, "ETHUSDT": ETH})
    return RiskEngine(RiskConfig(**overrides), filters, kill_file=kill_file)


def account(equity: float = 1000.0, time_ms: int = T0, positions: tuple[Position, ...] = ()) -> AccountState:
    return AccountState(time_ms=time_ms, equity=equity, positions=positions)


def intent(
    side: Any = "LONG",
    entry: float = 90_000.0,
    stop: float | None = 89_700.0,
    time_ms: int = T0,
    symbol: str = SYMBOL,
    **extra,
) -> OrderIntent:
    return OrderIntent(time_ms=time_ms, symbol=symbol, side=side, entry_price=entry, stop_price=stop, **extra)


def is_multiple(value: str, step: Decimal) -> bool:
    return Decimal(value) % step == 0


# --------------------------------------------------------------------------- hitungan ukuran
def test_atr_stop_price_long_di_bawah_short_di_atas():
    assert atr_stop_price("LONG", 90_000, 150, 2.0) == 89_700
    assert atr_stop_price("SHORT", 90_000, 150, 2.0) == 90_300
    assert atr_stop_price("LONG", 100, 5) == 90  # pengali bawaan 2


@pytest.mark.parametrize("atr", [float("nan"), 0.0, -1.0, float("inf")])
def test_atr_stop_price_menolak_atr_yang_belum_terisi(atr):
    with pytest.raises(ValueError):
        atr_stop_price("LONG", 90_000, atr)


def test_atr_stop_price_menolak_masukan_lain_yang_salah():
    with pytest.raises(ValueError):
        atr_stop_price("BUY", 90_000, 150)
    with pytest.raises(ValueError):
        atr_stop_price("LONG", 90_000, 150, 0)
    with pytest.raises(ValueError):
        atr_stop_price("LONG", 100, 60, 2)  # stop jatuh di bawah nol


def test_loss_per_unit_tanpa_biaya_sama_dengan_jarak_stop():
    assert loss_per_unit("LONG", 100, 95) == pytest.approx(5)
    assert loss_per_unit("SHORT", 100, 105) == pytest.approx(5)


def test_loss_per_unit_dengan_biaya_dan_slippage_dihitung_tangan():
    # LONG: masuk 90000*(1+0.0002)=90018, keluar 89700*(1-0.0002)=89682.06
    # gerak 335.94, biaya 0.0005*(90018+89682.06)=89.85003, total 425.79003
    got = loss_per_unit("LONG", 90_000, 89_700, fee_rate=0.0005, slippage_rate=0.0002)
    assert got == pytest.approx(425.79003, abs=1e-6)
    # SHORT: masuk 90000*(1-0.0002)=89982, keluar 90300*(1+0.0002)=90318.06
    # gerak 336.06, biaya 0.0005*(89982+90318.06)=90.15003, total 426.21003
    got = loss_per_unit("SHORT", 90_000, 90_300, fee_rate=0.0005, slippage_rate=0.0002)
    assert got == pytest.approx(426.21003, abs=1e-6)


def test_loss_per_unit_biaya_selalu_menambah_rugi():
    bare = loss_per_unit("LONG", 100, 99)
    assert loss_per_unit("LONG", 100, 99, fee_rate=0.0005) > bare
    assert loss_per_unit("LONG", 100, 99, slippage_rate=0.0002) > bare


def test_loss_per_unit_menolak_stop_di_sisi_salah():
    with pytest.raises(ValueError):
        loss_per_unit("LONG", 100, 100)
    with pytest.raises(ValueError):
        loss_per_unit("LONG", 100, 101)
    with pytest.raises(ValueError):
        loss_per_unit("SHORT", 100, 99)
    with pytest.raises(ValueError):
        loss_per_unit("LONG", 100, 99, fee_rate=-0.1)


def test_cost_share_membesar_saat_stop_mendekat():
    far = cost_share("LONG", 90_000, 88_200, fee_rate=0.0005, slippage_rate=0.0002)
    near = cost_share("LONG", 90_000, 89_910, fee_rate=0.0005, slippage_rate=0.0002)
    assert 0 < far < near < 1
    assert cost_share("LONG", 100, 99, fee_rate=0, slippage_rate=0) == pytest.approx(0)
    assert cost_share("LONG", 90_000, 89_700, fee_rate=0.0005, slippage_rate=0.0002) == pytest.approx(
        1 - 300 / 425.79003, abs=1e-6
    )


def test_stop_fraction():
    assert stop_fraction(100, 99) == pytest.approx(0.01)
    assert stop_fraction(100, 102) == pytest.approx(0.02)


def test_qty_for_risk():
    assert qty_for_risk(5, 425) == pytest.approx(5 / 425)
    assert qty_for_risk(0, 425) == 0
    assert qty_for_risk(-1, 425) == 0
    assert qty_for_risk(float("nan"), 425) == 0
    with pytest.raises(ValueError):
        qty_for_risk(5, 0)


def test_floor_to_step_tidak_pernah_membulatkan_ke_atas():
    step = Decimal("0.001")
    assert floor_to_step(0.0119999, step) == Decimal("0.011")
    assert floor_to_step(0.011, step) == Decimal("0.011")
    assert floor_to_step(0.0009, step) == Decimal("0")
    assert floor_to_step(0.1 + 0.2, Decimal("0.1")) == Decimal("0.3")
    assert floor_to_step(-1, step) == 0
    assert floor_to_step(float("nan"), step) == 0
    assert floor_to_step(float("inf"), step) == 0
    with pytest.raises(ValueError):
        floor_to_step(1, Decimal(0))


def test_floor_to_step_dengan_offset_minimum_qty():
    # Aturan Binance: (qty - minQty) % stepSize == 0.
    assert floor_to_step(0.0149, Decimal("0.002"), offset=Decimal("0.005")) == Decimal("0.013")
    assert floor_to_step(0.004, Decimal("0.002"), offset=Decimal("0.005")) == Decimal("0.004")


def test_floor_to_step_acak_selalu_kelipatan_dan_tidak_lebih_besar():
    rng = random.Random(7)
    for _ in range(2000):
        step = Decimal(rng.choice(["0.001", "0.01", "0.1", "1", "0.005"]))
        value = rng.uniform(0, 50)
        got = floor_to_step(value, step)
        assert got <= Decimal(repr(value))
        assert got % step == 0
        assert Decimal(repr(value)) - got < step


def test_round_price_dan_tighten_stop():
    tick = Decimal("0.1")
    assert round_price(89_700.04, tick, up=False) == Decimal("89700.0")
    assert round_price(89_700.04, tick, up=True) == Decimal("89700.1")
    # Stop LONG dibulatkan ke atas (mendekati harga masuk), SHORT ke bawah: rugi tidak membesar.
    assert tighten_stop_to_tick("LONG", 89_700.04, tick) == Decimal("89700.1")
    assert tighten_stop_to_tick("SHORT", 90_300.06, tick) == Decimal("90300.0")
    with pytest.raises(ValueError):
        round_price(1, Decimal(0), up=True)
    with pytest.raises(ValueError):
        tighten_stop_to_tick("BUY", 1, tick)


# --------------------------------------------------------------------------- aturan risiko
def test_config_bawaan_sesuai_dokumen():
    config = RiskConfig()
    assert config.risk_per_trade == 0.005
    assert config.daily_loss_limit == 0.02
    assert config.max_drawdown == 0.10
    assert config.max_leverage == 3.0
    assert config.max_open_positions == 1
    # Biaya bawaan pulang pergi 0,1% sesuai AGENTS.md.
    assert config.fee_rate * 2 == pytest.approx(0.001)
    assert config.session_start_utc_hour == 0
    assert config.symbol_leverage == 3.0


@pytest.mark.parametrize(
    "overrides",
    [
        {"risk_per_trade": 0},
        {"risk_per_trade": 1},
        {"risk_per_trade": 0.5, "daily_loss_limit": 0.6, "max_drawdown": 0.7, "max_leverage": float("nan")},
        {"risk_per_trade": float("nan")},
        {"daily_loss_limit": -0.1},
        {"max_drawdown": 1.5},
        {"max_leverage": 0},
        {"max_symbol_leverage": -1},
        {"max_open_positions": 0},
        {"max_trades_per_session": 1.5},
        {"max_consecutive_losses": True},
        {"fee_rate": -0.001},
        {"slippage_rate": 1},
        {"min_stop_fraction": float("inf")},
        {"session_start_utc_hour": 24},
        {"risk_per_trade": 0.03},  # lebih besar dari batas rugi harian 2%
        {"daily_loss_limit": 0.2},  # lebih besar dari drawdown kill switch 10%
    ],
)
def test_config_menolak_nilai_tidak_masuk_akal(overrides):
    with pytest.raises(ValueError):
        RiskConfig(**overrides)


def test_config_dict_pulang_pergi_dan_menolak_nama_asing():
    config = RiskConfig(risk_per_trade=0.01, max_symbol_leverage=2.0)
    assert RiskConfig.from_dict(json.loads(json.dumps(config.to_dict()))) == config
    assert config.symbol_leverage == 2.0
    assert RiskConfig(max_symbol_leverage=9.0).symbol_leverage == 3.0  # tidak bisa melebihi batas total
    with pytest.raises(ValueError, match="risk_per_trde"):
        RiskConfig.from_dict({"risk_per_trde": 0.01})


# --------------------------------------------------------------------------- aturan bursa
def futures_exchange_info() -> dict:
    """Bentuk jawaban `GET /fapi/v1/exchangeInfo` menurut dokumentasi; angkanya buatan."""
    return {
        "rateLimits": [{"rateLimitType": "REQUEST_WEIGHT", "interval": "MINUTE", "intervalNum": 1, "limit": 2400}],
        "symbols": [
            {
                "symbol": "BTCUSDT",
                "status": "TRADING",
                "filters": [
                    {"filterType": "PRICE_FILTER", "minPrice": "556.80", "maxPrice": "4529764", "tickSize": "0.10"},
                    {"filterType": "LOT_SIZE", "minQty": "0.002", "maxQty": "1000", "stepSize": "0.002"},
                    {"filterType": "MARKET_LOT_SIZE", "minQty": "0.001", "maxQty": "120", "stepSize": "0.001"},
                    {"filterType": "MAX_NUM_ORDERS", "limit": 200},
                    {"filterType": "MIN_NOTIONAL", "notional": "100"},
                    {"filterType": "PERCENT_PRICE", "multiplierUp": "1.0500", "multiplierDown": "0.9500"},
                ],
            },
            {"symbol": "RUSAK", "filters": [{"filterType": "PRICE_FILTER", "tickSize": "0.1"}]},
            {
                "symbol": "TANPANOTIONAL",
                "filters": [
                    {"filterType": "PRICE_FILTER", "tickSize": "0.1"},
                    {"filterType": "LOT_SIZE", "minQty": "1", "maxQty": "0", "stepSize": "1"},
                ],
            },
        ],
    }


def test_filters_dari_exchange_info_futures_order_market():
    rules = SymbolFilters.from_exchange_info(futures_exchange_info(), "btcusdt")
    assert rules.symbol == "BTCUSDT"
    assert rules.tick_size == Decimal("0.10")
    assert rules.step_size == Decimal("0.001")  # MARKET_LOT_SIZE
    assert rules.min_qty == Decimal("0.001")
    assert rules.max_qty == Decimal("120")
    assert rules.min_notional == Decimal("100")


def test_filters_dari_exchange_info_order_limit_memakai_lot_size():
    rules = SymbolFilters.from_exchange_info(futures_exchange_info(), "BTCUSDT", order_kind="LIMIT")
    assert rules.step_size == Decimal("0.002")
    assert rules.min_qty == Decimal("0.002")
    assert rules.max_qty == Decimal("1000")


def test_filters_dari_exchange_info_bentuk_spot():
    payload = {
        "symbols": [
            {
                "symbol": "BTCUSDT",
                "filters": [
                    {"filterType": "PRICE_FILTER", "tickSize": "0.01"},
                    {"filterType": "LOT_SIZE", "minQty": "0.00001", "maxQty": "9000", "stepSize": "0.00001"},
                    {"filterType": "MARKET_LOT_SIZE", "minQty": "0", "maxQty": "100", "stepSize": "0"},
                    {"filterType": "NOTIONAL", "minNotional": "5"},
                ],
            }
        ]
    }
    rules = SymbolFilters.from_exchange_info(payload, "BTCUSDT")
    assert rules.step_size == Decimal("0.00001")  # MARKET_LOT_SIZE dengan step 0 diabaikan
    assert rules.min_notional == Decimal("5")


def test_filters_dari_exchange_info_menolak_yang_tidak_lengkap():
    with pytest.raises(KeyError):
        SymbolFilters.from_exchange_info(futures_exchange_info(), "ETHUSDT")
    with pytest.raises(ValueError, match="LOT_SIZE"):
        SymbolFilters.from_exchange_info(futures_exchange_info(), "RUSAK")
    with pytest.raises(ValueError, match="MIN_NOTIONAL"):
        SymbolFilters.from_exchange_info(futures_exchange_info(), "TANPANOTIONAL")
    payload = futures_exchange_info()
    payload["symbols"][0]["filters"][4] = {"filterType": "MIN_NOTIONAL"}
    with pytest.raises(ValueError, match="notional"):
        SymbolFilters.from_exchange_info(payload, "BTCUSDT")


def test_filters_menolak_angka_salah():
    with pytest.raises(ValueError):
        SymbolFilters(symbol="X", tick_size="0", step_size="1", min_qty="1", min_notional="1")
    with pytest.raises(ValueError):
        SymbolFilters(symbol="X", tick_size="1", step_size="abc", min_qty="1", min_notional="1")
    with pytest.raises(ValueError):
        SymbolFilters(symbol="X", tick_size="1", step_size="1", min_qty="-1", min_notional="1")
    with pytest.raises(ValueError):
        SymbolFilters(symbol="X", tick_size="1", step_size="1", min_qty="1", min_notional="1", max_qty="0")
    with pytest.raises(ValueError):
        SymbolFilters(symbol="X", tick_size="1", step_size="NaN", min_qty="1", min_notional="1")


def test_filters_simpan_dan_muat(tmp_path: Path):
    path = tmp_path / "nested" / "filters.json"
    rules = SymbolFilters.from_exchange_info(futures_exchange_info(), "BTCUSDT")
    save_symbol_filters(path, {"BTCUSDT": rules, "ETHUSDT": ETH}, source="tes", fetched_at="2026-12-29T00:00:00")
    assert load_symbol_filters(path) == {"BTCUSDT": rules, "ETHUSDT": ETH}
    assert not list(path.parent.glob("*.tmp"))
    payload = json.loads(path.read_text())
    assert payload["source"] == "tes"
    payload["version"] = 99
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError):
        load_symbol_filters(path)


def test_fetch_symbol_filters_lewat_client_tanpa_jaringan():
    session = FakeSession([FakeResponse(payload=futures_exchange_info())])
    client = BinanceRestClient("futures", session=session)
    rules = fetch_symbol_filters("BTCUSDT", client=client)
    assert rules.min_notional == Decimal("100")
    assert len(session.calls) == 1
    assert session.calls[0][0].endswith("/fapi/v1/exchangeInfo")


# --------------------------------------------------------------------------- order pembuka: ukuran
def test_order_disetujui_dengan_ukuran_dari_risiko():
    engine = make_engine()
    decision = engine.evaluate(intent(), account())
    # Jatah rugi 0,5% x 1000 = 5. Rugi per unit 425.79003. 5 / 425.79 = 0.01174 -> dibulatkan turun 0.011.
    assert decision.approved
    assert decision.qty_text == "0.011"
    assert decision.qty == pytest.approx(0.011)
    assert decision.notional == pytest.approx(990.0)
    assert decision.risk_amount == pytest.approx(0.011 * 425.79003, abs=1e-6)
    assert decision.risk_fraction == pytest.approx(decision.risk_amount / 1000)
    assert decision.leverage_after == pytest.approx(0.99)
    assert decision.bound_by == m.BOUND_RISK
    assert decision.reasons == ()
    assert decision.risk_amount <= 5.0


def test_order_short_simetris():
    decision = make_engine().evaluate(intent("SHORT", stop=90_300.0), account())
    assert decision.approved and decision.side == "SHORT"
    assert decision.qty_text == "0.011"
    assert decision.risk_amount == pytest.approx(0.011 * 426.21003, abs=1e-6)


def test_stop_lebih_jauh_berarti_ukuran_lebih_kecil():
    near = make_engine().evaluate(intent(stop=89_700.0), account(10_000))
    far = make_engine().evaluate(intent(stop=88_000.0), account(10_000))
    assert near.approved and far.approved
    assert far.qty < near.qty
    assert far.risk_amount <= 50.0 and near.risk_amount <= 50.0


def test_ukuran_dibatasi_leverage_saat_stop_dekat():
    # Stop 0,1% dari harga: ukuran dari risiko akan sangat besar, jadi leverage 3x yang membatasi.
    engine = make_engine(risk_per_trade=0.02, fee_rate=0.0, slippage_rate=0.0)
    decision = engine.evaluate(intent(stop=89_910.0), account(1000))
    assert decision.approved
    assert decision.bound_by == m.BOUND_LEVERAGE
    assert decision.qty_text == "0.033"  # 3000 / 90000 = 0.0333
    assert decision.leverage_after <= 3.0
    assert decision.risk_fraction < 0.02


def test_ukuran_dibatasi_leverage_per_simbol():
    engine = make_engine(risk_per_trade=0.02, fee_rate=0.0, slippage_rate=0.0, max_symbol_leverage=1.0)
    decision = engine.evaluate(intent(stop=89_910.0), account(1000))
    assert decision.approved
    assert decision.bound_by == m.BOUND_SYMBOL_LEVERAGE
    assert decision.qty_text == "0.011"
    assert decision.leverage_after <= 1.0


def test_ukuran_dibatasi_qty_maksimum_bursa():
    capped = SymbolFilters(
        symbol=SYMBOL, tick_size="0.1", step_size="0.001", min_qty="0.001", min_notional="100", max_qty="0.005"
    )
    decision = make_engine(filters={SYMBOL: capped}).evaluate(intent(), account())
    assert decision.approved
    assert decision.bound_by == m.BOUND_MAX_QTY
    assert decision.qty_text == "0.005"


def test_menambah_posisi_searah_memperhitungkan_posisi_yang_ada():
    engine = make_engine(risk_per_trade=0.02, fee_rate=0.0, slippage_rate=0.0)
    held = Position(SYMBOL, 0.02, 90_000.0)  # nilai 1800 = 1,8x
    decision = engine.evaluate(intent(stop=89_910.0), account(1000, positions=(held,)))
    assert decision.approved
    assert decision.bound_by == m.BOUND_LEVERAGE
    assert decision.qty_text == "0.013"  # sisa (3000 - 1800) / 90000
    assert decision.leverage_after <= 3.0


def test_leverage_penuh_ditolak():
    held = Position(SYMBOL, 0.034, 90_000.0)  # 3060 > 3x
    decision = make_engine().evaluate(intent(), account(1000, positions=(held,)))
    assert not decision.approved
    assert decision.reasons == (m.LEVERAGE_FULL,)


def test_posisi_dinilai_dengan_mark_price():
    held = Position(SYMBOL, 0.02, 50_000.0, mark_price=90_000.0)
    assert held.notional == pytest.approx(1800.0)
    assert Position(SYMBOL, -0.02, 50_000.0).notional == pytest.approx(1000.0)
    assert Position(SYMBOL, -0.02, 50_000.0).side == "SHORT"


def test_tidak_dibulatkan_ke_atas_saat_di_bawah_minimum_qty():
    # Ekuitas 50: jatah rugi 0.25, ukuran aman 0.00059 < minimum 0.001.
    decision = make_engine().evaluate(intent(), account(50))
    assert not decision.approved
    assert decision.reasons == (m.BELOW_MIN_QTY,)
    assert decision.qty == 0 and decision.qty_text == "0"


def test_tidak_dibulatkan_ke_atas_saat_di_bawah_minimum_notional():
    # Ekuitas 100: ukuran aman 0.001 = 90 USDT < minimum notional 100.
    decision = make_engine().evaluate(intent(), account(100))
    assert not decision.approved
    assert decision.reasons == (m.BELOW_MIN_NOTIONAL,)
    assert decision.messages == (m.REASON_TEXT[m.BELOW_MIN_NOTIONAL],)


# --------------------------------------------------------------------------- order pembuka: penolakan
def test_stop_di_sisi_salah_ditolak():
    engine = make_engine()
    assert engine.evaluate(intent("LONG", stop=90_100.0), account()).reasons == (m.INVALID_STOP,)
    assert engine.evaluate(intent("SHORT", stop=89_900.0), account()).reasons == (m.INVALID_STOP,)
    assert engine.evaluate(intent("LONG", stop=90_000.0), account()).reasons == (m.INVALID_STOP,)


def test_stop_terlalu_dekat_ditolak():
    decision = make_engine().evaluate(intent(stop=89_950.0), account())  # 0,056% < 0,1%
    assert decision.reasons == (m.STOP_TOO_TIGHT,)
    assert make_engine(min_stop_fraction=0.0).evaluate(intent(stop=89_950.0), account()).approved


@pytest.mark.parametrize("stop", [None, float("nan"), float("inf"), 0.0, -5.0])
def test_order_tanpa_stop_yang_sah_ditolak(stop):
    decision = make_engine().evaluate(intent(stop=stop), account())
    assert not decision.approved
    assert decision.reasons == (m.INVALID_INPUT,)


@pytest.mark.parametrize(
    ("bad_intent", "bad_account"),
    [
        (intent(entry=float("nan")), account()),
        (intent(entry=0.0), account()),
        (intent(entry=-1.0), account()),
        (intent(side="BUY"), account()),
        (intent(symbol=""), account()),
        (intent(), account(float("nan"))),
        (intent(), account(float("inf"))),
        (intent(time_ms=-1), account()),
        (intent(), AccountState(time_ms=1.5, equity=1000.0)),  # type: ignore[arg-type]
    ],
)
def test_masukan_rusak_ditolak_tanpa_mengubah_keadaan(bad_intent, bad_account):
    engine = make_engine()
    decision = engine.evaluate(bad_intent, bad_account)
    assert not decision.approved
    assert decision.reasons == (m.INVALID_INPUT,)
    assert engine.state.last_time_ms is None


def test_posisi_dengan_angka_rusak_ditolak():
    held = Position(SYMBOL, 0.01, 90_000.0, mark_price=float("nan"))
    decision = make_engine().evaluate(intent(), account(positions=(held,)))
    assert not decision.approved
    assert m.INVALID_INPUT in decision.reasons


def test_ekuitas_nol_atau_negatif_ditolak():
    assert m.NO_EQUITY in make_engine().evaluate(intent(), account(0.0)).reasons
    assert m.NO_EQUITY in make_engine().evaluate(intent(), account(-10.0)).reasons


def test_simbol_tanpa_aturan_bursa_ditolak():
    decision = make_engine(filters={}).evaluate(intent(), account())
    assert decision.reasons == (m.NO_SYMBOL_FILTERS,)


def test_posisi_berlawanan_ditolak():
    held = Position(SYMBOL, -0.01, 90_000.0)
    decision = make_engine().evaluate(intent("LONG"), account(positions=(held,)))
    assert decision.reasons == (m.OPPOSITE_POSITION,)


def test_batas_jumlah_posisi_terbuka():
    held = Position("ETHUSDT", 0.1, 3000.0)
    engine = make_engine()
    assert engine.evaluate(intent(), account(positions=(held,))).reasons == (m.MAX_OPEN_POSITIONS,)
    # Posisi dengan qty 0 tidak dihitung.
    assert engine.evaluate(intent(), account(positions=(Position("ETHUSDT", 0.0, 3000.0),))).approved
    # Dengan batas 2 posisi, order kedua lolos.
    assert make_engine(max_open_positions=2).evaluate(intent(), account(positions=(held,))).approved


def test_semua_alasan_penolakan_dilaporkan_sekaligus():
    engine = make_engine(filters={})
    engine.trip_kill_switch("tes")
    decision = engine.evaluate(intent(stop=90_100.0), account(0.0))
    assert set(decision.reasons) == {m.KILL_SWITCH, m.NO_EQUITY, m.INVALID_STOP, m.NO_SYMBOL_FILTERS}
    assert len(decision.messages) == len(decision.reasons)
    assert all(decision.messages)


def test_setiap_kode_alasan_punya_penjelasan():
    codes = {
        value
        for name, value in vars(m).items()
        if name.isupper() and isinstance(value, str) and not name.startswith("BOUND_")
    }
    assert codes == set(m.REASON_TEXT)
    assert all(text.endswith(".") for text in m.REASON_TEXT.values())


# --------------------------------------------------------------------------- batas rugi harian dan session
def test_session_mulai_08_wita_dan_sama_dengan_indikator_m2():
    engine = make_engine()
    assert pd.Timestamp(T0, unit="ms", tz="UTC").tz_convert("Asia/Makassar").hour == 8
    assert engine.session_id(T0 - 1) + 1 == engine.session_id(T0) == engine.session_id(T0 + DAY - 1)
    times = np.arange(T0 - 2 * DAY, T0 + 2 * DAY, 7 * MINUTE, dtype="int64")
    frame = pd.DataFrame({"open_time": times})
    assert [engine.session_id(int(t)) for t in times] == list(session_ids(frame))
    shifted = make_engine(session_start_utc_hour=5)
    assert [shifted.session_id(int(t)) for t in times] == list(session_ids(frame, start_utc_hour=5))


def test_batas_rugi_harian_menghentikan_order_baru():
    engine = make_engine()
    assert engine.observe(account(1000.0)).can_open
    status = engine.observe(account(980.0, T0 + HOUR))  # tepat -2%
    assert not status.can_open
    assert status.blocks == (m.DAILY_LOSS_LIMIT,)
    assert status.session_pnl == pytest.approx(-20.0)
    assert status.session_pnl_fraction == pytest.approx(-0.02)
    assert status.daily_loss_room == 0
    decision = engine.evaluate(intent(time_ms=T0 + HOUR), account(980.0, T0 + HOUR))
    assert decision.reasons == (m.DAILY_LOSS_LIMIT,)


def test_rugi_sedikit_di_bawah_batas_masih_boleh():
    engine = make_engine()
    engine.observe(account(1000.0))
    assert engine.observe(account(980.5, T0 + HOUR)).can_open


def test_batas_rugi_harian_terkunci_walau_ekuitas_pulih():
    engine = make_engine()
    engine.observe(account(1000.0))
    engine.observe(account(979.0, T0 + HOUR))
    status = engine.observe(account(1005.0, T0 + 2 * HOUR))
    assert status.blocks == (m.DAILY_LOSS_LIMIT,)
    assert not engine.evaluate(intent(time_ms=T0 + 2 * HOUR), account(1005.0, T0 + 2 * HOUR)).approved


def test_batas_rugi_harian_terbuka_lagi_di_session_berikutnya():
    engine = make_engine()
    engine.observe(account(1000.0))
    engine.observe(account(975.0, T0 + 23 * HOUR))
    status = engine.observe(account(974.0, T0 + DAY))
    assert status.can_open
    # Ekuitas awal session baru = ekuitas terakhir session sebelumnya (975), bukan pengamatan pertama (974).
    assert status.session_start_equity == 975.0
    assert status.session_pnl == pytest.approx(-1.0)
    assert engine.evaluate(intent(time_ms=T0 + DAY), account(974.0, T0 + DAY)).approved


def test_session_terlewat_memakai_ekuitas_pengamatan_pertama():
    engine = make_engine()
    engine.observe(account(1000.0))
    status = engine.observe(account(990.0, T0 + 3 * DAY))
    assert status.session_start_equity == 990.0
    assert status.session_pnl == 0


def test_jatah_rugi_menyusut_mendekati_batas_harian():
    engine = make_engine()
    engine.observe(account(10_000.0))
    # Sudah rugi 1,8% (180). Sisa jatah 20, lebih kecil dari risiko per trade 0,5% x 9820 = 49,1.
    acct = account(9_820.0, T0 + HOUR)
    decision = engine.evaluate(intent(time_ms=T0 + HOUR), acct)
    assert decision.approved
    assert decision.bound_by == m.BOUND_DAILY_BUDGET
    assert decision.risk_amount <= 20.0
    assert decision.qty_text == "0.046"  # 20 / 425.79 = 0.04697
    assert engine.status().daily_loss_room == pytest.approx(20.0)


def test_batas_jumlah_trade_per_session():
    engine = make_engine(max_trades_per_session=2)
    engine.observe(account())
    engine.record_entry(T0 + MINUTE)
    assert engine.evaluate(intent(time_ms=T0 + 2 * MINUTE), account(time_ms=T0 + 2 * MINUTE)).approved
    engine.record_entry(T0 + 3 * MINUTE)
    decision = engine.evaluate(intent(time_ms=T0 + 4 * MINUTE), account(time_ms=T0 + 4 * MINUTE))
    assert decision.reasons == (m.MAX_TRADES_PER_SESSION,)
    assert engine.status().trades_in_session == 2
    # Session berikutnya hitungan kembali nol.
    assert engine.evaluate(intent(time_ms=T0 + DAY), account(time_ms=T0 + DAY)).approved
    assert engine.status().trades_in_session == 0


def test_rugi_beruntun_menghentikan_sampai_session_berikutnya():
    engine = make_engine()
    engine.observe(account())
    engine.record_exit(T0 + 1 * MINUTE, -1.0)
    engine.record_exit(T0 + 2 * MINUTE, -1.0)
    assert engine.status().can_open
    engine.record_exit(T0 + 3 * MINUTE, -1.0)
    status = engine.status()
    assert status.blocks == (m.MAX_CONSECUTIVE_LOSSES,)
    assert status.consecutive_losses == 3
    decision = engine.evaluate(intent(time_ms=T0 + 4 * MINUTE), account(time_ms=T0 + 4 * MINUTE))
    assert decision.reasons == (m.MAX_CONSECUTIVE_LOSSES,)
    assert engine.evaluate(intent(time_ms=T0 + DAY), account(time_ms=T0 + DAY)).approved
    assert engine.status().consecutive_losses == 0


def test_trade_untung_mengembalikan_hitungan_rugi_beruntun():
    engine = make_engine()
    engine.observe(account())
    engine.record_exit(T0 + 1, -1.0)
    engine.record_exit(T0 + 2, -1.0)
    engine.record_exit(T0 + 3, 2.0)
    engine.record_exit(T0 + 4, -1.0)
    assert engine.status().consecutive_losses == 1
    assert engine.status().can_open
    engine.record_exit(T0 + 5, 0.0)  # impas tidak dihitung rugi
    assert engine.status().consecutive_losses == 0
    with pytest.raises(ValueError):
        engine.record_exit(T0 + 6, float("nan"))


def test_setoran_dan_penarikan_tidak_terbaca_sebagai_untung_rugi():
    engine = make_engine()
    engine.observe(account(1000.0))
    engine.record_cash_flow(T0 + MINUTE, -500.0)  # tarik 500
    status = engine.observe(account(500.0, T0 + 2 * MINUTE))
    assert status.can_open and not status.kill_active
    assert status.session_pnl == 0
    assert status.drawdown_fraction == 0
    engine.record_cash_flow(T0 + 3 * MINUTE, 1500.0)  # setor 1500
    status = engine.observe(account(2000.0, T0 + 4 * MINUTE))
    assert status.session_pnl == 0
    assert status.peak_equity == 2000.0
    with pytest.raises(ValueError):
        engine.record_cash_flow(T0 + 5 * MINUTE, float("nan"))


def test_tanpa_pencatatan_penarikan_engine_gagal_ke_arah_aman():
    # Batasan yang didokumentasikan: penarikan yang tidak dicatat terbaca sebagai rugi dan memblokir order.
    engine = make_engine()
    engine.observe(account(1000.0))
    status = engine.observe(account(500.0, T0 + MINUTE))
    assert not status.can_open and status.kill_active


def test_observe_menolak_ekuitas_rusak():
    with pytest.raises(ValueError):
        make_engine().observe(account(float("nan")))


def test_status_sebelum_ada_pengamatan():
    status = make_engine().status()
    assert status.can_open and status.equity is None
    assert status.session_pnl == 0 and status.drawdown_fraction == 0 and status.daily_loss_room == 0
    assert status.to_dict()["blocks"] == []


# --------------------------------------------------------------------------- kill switch
def test_drawdown_memicu_kill_switch_dan_bertahan_lintas_session():
    engine = make_engine()
    engine.observe(account(1000.0))
    engine.observe(account(1100.0, T0 + DAY))  # puncak baru
    engine.observe(account(1085.0, T0 + 2 * DAY))
    status = engine.observe(account(990.0, T0 + 3 * DAY))  # turun 10% dari 1100
    assert status.kill_active and status.kill_reason == MAX_DRAWDOWN
    assert "1100.00" in status.kill_detail
    assert m.KILL_SWITCH in status.blocks
    assert status.drawdown_fraction == pytest.approx(0.1)
    # Session baru dan ekuitas pulih tidak mematikan kill switch.
    later = account(1200.0, T0 + 9 * DAY)
    assert engine.evaluate(intent(time_ms=later.time_ms), later).reasons == (m.KILL_SWITCH,)
    assert engine.state.kill_time_ms == T0 + 3 * DAY


def test_drawdown_sedikit_di_bawah_batas_belum_memicu():
    engine = make_engine()
    engine.observe(account(1000.0))
    assert not engine.observe(account(901.0, T0 + 5 * DAY)).kill_active


def test_reset_kill_switch_butuh_kata_reset_dan_memasang_ulang_puncak():
    engine = make_engine()
    engine.observe(account(1000.0))
    engine.observe(account(880.0, T0 + 2 * DAY))
    assert engine.kill_active
    for wrong in ("", "reset", "yes", "RESET "):
        with pytest.raises(ValueError):
            engine.reset_kill_switch(wrong)
    assert engine.kill_active
    engine.reset_kill_switch("RESET")
    assert not engine.kill_active
    assert engine.state.peak_equity == 880.0
    # Tanpa pemasangan ulang puncak, pengamatan berikutnya langsung memicu lagi.
    later = account(880.0, T0 + 3 * DAY)
    assert engine.evaluate(intent(time_ms=later.time_ms), later).approved


def test_kill_switch_manual():
    engine = make_engine()
    engine.observe(account())
    engine.trip_kill_switch("pemilik menekan tombol", T0 + MINUTE)
    status = engine.status()
    assert status.kill_active and status.kill_reason == MANUAL
    assert status.kill_detail == "pemilik menekan tombol"
    assert engine.evaluate(intent(time_ms=T0 + HOUR), account(time_ms=T0 + HOUR)).reasons == (m.KILL_SWITCH,)
    # Alasan pertama tidak ditimpa pemicu berikutnya.
    engine.observe(account(100.0, T0 + 2 * HOUR))
    assert engine.status().kill_reason == MANUAL
    engine.trip_kill_switch()
    assert engine.status().kill_detail == "pemilik menekan tombol"


def test_kill_switch_lewat_file(tmp_path: Path):
    kill_file = tmp_path / "KILL"
    engine = make_engine(kill_file=kill_file)
    assert engine.evaluate(intent(), account()).approved
    kill_file.write_text("")
    status = engine.status()
    assert status.kill_active and status.kill_reason == KILL_FILE
    assert str(kill_file) in status.kill_detail
    assert engine.evaluate(intent(time_ms=T0 + 1), account(time_ms=T0 + 1)).reasons == (m.KILL_SWITCH,)
    with pytest.raises(ValueError, match="File kill"):
        engine.reset_kill_switch("RESET")
    kill_file.unlink()
    assert engine.evaluate(intent(time_ms=T0 + 2), account(time_ms=T0 + 2)).approved


# --------------------------------------------------------------------------- reduce-only
def test_reduce_only_menutup_seluruh_posisi():
    held = Position(SYMBOL, 0.0123, 90_000.0)
    decision = make_engine().evaluate(
        intent("SHORT", stop=None, reduce_only=True, strategy_id="tes"), account(positions=(held,))
    )
    assert decision.approved and decision.reduce_only
    assert decision.qty_text == "0.0123"  # persis sebesar posisi, walau bukan kelipatan step
    assert decision.bound_by == m.BOUND_REDUCE_ONLY
    assert decision.leverage_after == pytest.approx(0.0)
    assert decision.risk_amount == 0
    assert decision.strategy_id == "tes"


def test_reduce_only_sebagian_dibulatkan_turun():
    held = Position(SYMBOL, -0.02, 90_000.0)
    decision = make_engine().evaluate(
        intent("LONG", stop=None, reduce_only=True, qty=0.0059), account(positions=(held,))
    )
    assert decision.approved
    assert decision.qty_text == "0.005"
    assert decision.leverage_after == pytest.approx(0.015 * 90_000 / 1000)
    # Permintaan lebih besar dari posisi dipangkas menjadi sebesar posisi.
    full = make_engine().evaluate(intent("LONG", stop=None, reduce_only=True, qty=5.0), account(positions=(held,)))
    assert full.qty_text == "0.02"


def test_reduce_only_ditolak_bila_tidak_ada_yang_dikurangi():
    engine = make_engine()
    assert engine.evaluate(intent("SHORT", reduce_only=True), account()).reasons == (m.NO_POSITION_TO_REDUCE,)
    held = Position(SYMBOL, 0.01, 90_000.0)
    # Order LONG tidak mengurangi posisi LONG.
    decision = engine.evaluate(intent("LONG", reduce_only=True), account(positions=(held,)))
    assert decision.reasons == (m.NO_POSITION_TO_REDUCE,)


def test_reduce_only_masukan_salah_ditolak():
    held = Position(SYMBOL, 0.01, 90_000.0)
    for qty in (0.0, -1.0, float("nan")):
        decision = make_engine().evaluate(intent("SHORT", reduce_only=True, qty=qty), account(positions=(held,)))
        assert decision.reasons == (m.INVALID_INPUT,)
    tiny = make_engine().evaluate(intent("SHORT", reduce_only=True, qty=0.0004), account(positions=(held,)))
    assert tiny.reasons == (m.BELOW_MIN_QTY,)
    no_rules = make_engine(filters={}).evaluate(
        intent("SHORT", reduce_only=True, qty=0.005), account(positions=(held,))
    )
    assert no_rules.reasons == (m.NO_SYMBOL_FILTERS,)
    # Menutup penuh tidak butuh aturan bursa.
    assert make_engine(filters={}).evaluate(intent("SHORT", reduce_only=True), account(positions=(held,))).approved


def test_reduce_only_tetap_boleh_saat_semua_blokir_aktif(tmp_path: Path):
    kill_file = tmp_path / "KILL"
    kill_file.write_text("")
    engine = make_engine(kill_file=kill_file, max_trades_per_session=1)
    engine.observe(account(1000.0))
    engine.record_entry(T0 + 1)
    for step in range(3):
        engine.record_exit(T0 + 2 + step, -1.0)
    held = Position(SYMBOL, 0.01, 90_000.0)
    acct = account(700.0, T0 + HOUR, positions=(held,))  # rugi harian dan drawdown terlampaui
    blocked = engine.evaluate(intent(time_ms=T0 + HOUR), acct)
    assert not blocked.approved
    assert {m.KILL_SWITCH, m.DAILY_LOSS_LIMIT, m.MAX_TRADES_PER_SESSION} <= set(blocked.reasons)
    close = engine.evaluate(intent("SHORT", stop=None, reduce_only=True, time_ms=T0 + HOUR), acct)
    assert close.approved and close.qty_text == "0.01"


# --------------------------------------------------------------------------- waktu, tanpa look-ahead
def test_waktu_mundur_ditolak():
    engine = make_engine()
    engine.observe(account(time_ms=T0 + HOUR))
    with pytest.raises(RiskTimeError):
        engine.observe(account(time_ms=T0))
    with pytest.raises(RiskTimeError):
        engine.evaluate(intent(), account(time_ms=T0))
    with pytest.raises(RiskTimeError):
        engine.record_entry(T0)
    with pytest.raises(RiskTimeError):
        engine.record_exit(T0, 1.0)
    with pytest.raises(RiskTimeError):
        engine.trip_kill_switch("x", T0)
    with pytest.raises(ValueError):
        engine.record_entry(-5)
    engine.observe(account(time_ms=T0 + HOUR))  # waktu yang sama boleh


def test_evaluate_dua_kali_dengan_masukan_sama_memberi_keputusan_sama():
    engine = make_engine()
    first = engine.evaluate(intent(), account())
    before = engine.state_dict()
    second = engine.evaluate(intent(), account())
    assert first == second
    assert engine.state_dict() == before


def _random_events(seed: int, count: int) -> list[tuple]:
    """Urutan kejadian acak: pengamatan ekuitas, niat order, posisi terisi, dan trade tertutup."""
    rng = random.Random(seed)
    events: list[tuple] = []
    time_ms, equity = T0, 10_000.0
    for _ in range(count):
        time_ms += rng.choice([MINUTE, 5 * MINUTE, HOUR, 7 * HOUR])
        equity *= 1 + rng.gauss(0, 0.004)
        kind = rng.choices(["observe", "intent", "entry", "exit"], weights=[4, 4, 1, 1])[0]
        if kind == "intent":
            side = rng.choice(["LONG", "SHORT"])
            entry = rng.uniform(20_000, 120_000)
            distance = entry * rng.uniform(0.0005, 0.03)
            stop = entry - distance if side == "LONG" else entry + distance
            events.append(("intent", time_ms, equity, side, entry, stop))
        elif kind == "exit":
            events.append(("exit", time_ms, rng.gauss(0, 20)))
        else:
            events.append((kind, time_ms, equity))
    return events


def _play(engine: RiskEngine, events: list[tuple]) -> list[dict]:
    out: list[dict] = []
    for event in events:
        if event[0] == "observe":
            out.append(engine.observe(account(event[2], event[1])).to_dict())
        elif event[0] == "intent":
            _, time_ms, equity, side, entry, stop = event
            out.append(engine.evaluate(intent(side, entry, stop, time_ms), account(equity, time_ms)).to_dict())
        elif event[0] == "entry":
            engine.record_entry(event[1])
            out.append({"entry": event[1]})
        else:
            engine.record_exit(event[1], event[2])
            out.append({"exit": event[1]})
    return out


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_tanpa_look_ahead_keputusan_tidak_berubah_oleh_kejadian_sesudahnya(seed):
    events = _random_events(seed, 400)
    full = _play(make_engine(), events)
    for cut in (1, 57, 200, 399):
        assert _play(make_engine(), events[:cut]) == full[:cut]


@pytest.mark.parametrize("seed", [11, 12, 13, 14])
def test_sifat_keputusan_pada_kejadian_acak(seed):
    engine = make_engine()
    config = engine.config
    approved = rejected = 0
    for event in _random_events(seed, 1500):
        if event[0] != "intent":
            _play(engine, [event])
            continue
        _, time_ms, equity, side, entry, stop = event
        decision = engine.evaluate(intent(side, entry, stop, time_ms), account(equity, time_ms))
        room = engine.status().daily_loss_room
        if decision.approved:
            approved += 1
            assert not engine.kill_active and not engine.state.halt_reasons
            assert is_multiple(decision.qty_text, FILTERS.step_size)
            assert Decimal(decision.qty_text) >= FILTERS.min_qty
            assert decision.notional >= float(FILTERS.min_notional)
            assert decision.risk_amount <= equity * config.risk_per_trade * (1 + 1e-9)
            assert decision.risk_amount <= room * (1 + 1e-9)
            assert decision.leverage_after <= config.max_leverage * (1 + 1e-9)
            assert decision.reasons == () and decision.messages == ()
        else:
            rejected += 1
            assert decision.qty == 0 and decision.qty_text == "0" and decision.notional == 0
            assert decision.reasons and len(decision.reasons) == len(decision.messages)
    assert approved > 20 and rejected > 20


def _lose_until_blocked(engine: RiskEngine, equity: float, start_ms: int, gap_ms: int) -> tuple[float, int, int]:
    """Ambil setiap order yang disetujui lalu selalu kena stop persis sesuai model biaya."""
    time_ms, trades = start_ms, 0
    while True:
        decision = engine.evaluate(intent(time_ms=time_ms), account(equity, time_ms))
        if not decision.approved:
            return equity, trades, time_ms
        engine.record_entry(time_ms)
        equity -= decision.risk_amount
        time_ms += gap_ms
        engine.record_exit(time_ms, -decision.risk_amount)
        engine.observe(account(equity, time_ms))
        trades += 1


def test_skenario_terburuk_rugi_satu_session_tidak_melewati_batas_harian():
    engine = make_engine(max_consecutive_losses=1000, max_trades_per_session=1000)
    equity, trades, _ = _lose_until_blocked(engine, 100_000.0, T0, MINUTE)
    loss = 100_000.0 - equity
    assert trades >= 4
    assert loss <= 100_000.0 * 0.02 * (1 + 1e-9)
    assert not engine.evaluate(intent(time_ms=T0 + 12 * HOUR), account(equity, T0 + 12 * HOUR)).approved


def test_skenario_terburuk_rugi_beruntun_berhenti_di_tiga_trade():
    engine = make_engine()
    equity, trades, _ = _lose_until_blocked(engine, 100_000.0, T0, MINUTE)
    assert trades == 3
    assert engine.status().blocks == (m.MAX_CONSECUTIVE_LOSSES,)
    assert 100_000.0 - equity <= 3 * 0.005 * 100_000.0


def test_skenario_terburuk_rugi_tiap_hari_berhenti_di_kill_switch():
    engine = make_engine(max_consecutive_losses=1000, max_trades_per_session=1000)
    equity, start, days = 100_000.0, T0, 0
    while not engine.kill_active and days < 60:
        equity, _, _ = _lose_until_blocked(engine, equity, start, MINUTE)
        days += 1
        start = T0 + days * DAY
    assert engine.kill_active and engine.state.kill_reason == MAX_DRAWDOWN
    drawdown = 1 - equity / 100_000.0
    # Paling jauh: batas drawdown ditambah satu trade terakhir yang membuatnya terlampaui.
    assert 0.10 <= drawdown <= 0.10 + 0.005
    assert days <= 7


# --------------------------------------------------------------------------- simpan dan muat
def test_keadaan_pulang_pergi_lewat_json(tmp_path: Path):
    engine = make_engine()
    engine.observe(account(1000.0))
    engine.record_entry(T0 + 1)
    engine.record_exit(T0 + 2, -3.0)
    engine.observe(account(880.0, T0 + DAY))  # kill switch aktif
    path = tmp_path / "state" / "risk.json"
    engine.save(path)
    assert not list(path.parent.glob("*.tmp"))
    restored = make_engine()
    restored.load(path)
    assert restored.state == engine.state
    assert restored.kill_active
    assert restored.status() == engine.status()
    assert json.loads(path.read_text())["config"] == engine.config.to_dict()


def test_kill_switch_tetap_aktif_setelah_proses_dinyalakan_ulang(tmp_path: Path):
    engine = make_engine()
    engine.observe(account())
    engine.trip_kill_switch("darurat", T0 + 1)
    engine.save(tmp_path / "risk.json")
    restarted = make_engine()
    restarted.load(tmp_path / "risk.json")
    decision = restarted.evaluate(intent(time_ms=T0 + HOUR), account(time_ms=T0 + HOUR))
    assert decision.reasons == (m.KILL_SWITCH,)
    with pytest.raises(RiskTimeError):
        restarted.observe(account(time_ms=T0))


@pytest.mark.parametrize("seed", [21, 22])
def test_lanjut_dari_keadaan_tersimpan_sama_dengan_tanpa_henti(seed):
    events = _random_events(seed, 300)
    full = _play(make_engine(), events)
    for cut in (1, 120, 299):
        first = make_engine()
        head = _play(first, events[:cut])
        second = make_engine()
        second.load_state_dict(json.loads(json.dumps(first.state_dict())))
        assert head + _play(second, events[cut:]) == full


def test_muat_keadaan_menolak_isi_yang_tidak_cocok():
    engine = make_engine()
    payload = engine.state_dict()
    with pytest.raises(ValueError, match="Versi"):
        engine.load_state_dict({**payload, "version": 99})
    with pytest.raises(ValueError):
        engine.load_state_dict({"version": 1})
    broken = {**payload, "state": {**payload["state"], "kolom_asing": 1}}
    with pytest.raises(ValueError):
        engine.load_state_dict(broken)


# --------------------------------------------------------------------------- sambungan dengan indikator M2
def test_atr_dari_indikator_m2_menjadi_stop_dan_ukuran():
    rng = np.random.default_rng(5)
    count = 60
    close = 90_000 + np.cumsum(rng.normal(0, 40, count))
    frame = pd.DataFrame(
        {
            "datetime": pd.date_range("2026-01-05", periods=count, freq="1min", tz="UTC"),
            "open": close,
            "high": close + rng.uniform(5, 60, count),
            "low": close - rng.uniform(5, 60, count),
            "close": close,
            "volume": rng.uniform(1, 5, count),
            "taker_buy_base_asset_volume": rng.uniform(0, 1, count),
        }
    )
    features = FeaturePipeline.from_names(["atr"], timeframe="1m").run(frame)
    engine = make_engine(min_stop_fraction=0.0)
    time_ms = int(frame["datetime"].iloc[-1].timestamp() * 1000)

    # Selama pemanasan ATR masih NaN: tidak ada stop, jadi tidak ada order.
    assert math.isnan(features["atr"].iloc[0])
    with pytest.raises(ValueError):
        atr_stop_price("LONG", float(close[0]), float(features["atr"].iloc[0]))

    atr = float(features["atr"].iloc[-1])
    entry = float(close[-1])
    stop = atr_stop_price("LONG", entry, atr, 2.0)
    assert stop == pytest.approx(entry - 2 * atr)
    decision = engine.evaluate(intent("LONG", entry, stop, time_ms), account(10_000.0, time_ms))
    assert decision.approved
    assert decision.risk_amount <= 50.0
    assert is_multiple(decision.qty_text, FILTERS.step_size)


# --------------------------------------------------------------------------- perintah sekali jalan
BASE_ARGS = ["--side", "long", "--equity", "1000", "--entry", "90000"]
MANUAL_FILTERS = ["--step", "0.001", "--min-qty", "0.001", "--min-notional", "100"]


def run_cli(args: list[str], **kwargs) -> tuple[int, str]:
    lines: list[str] = []
    code = main(args, out=lines.append, now_ms=T0, **kwargs)
    return code, "\n".join(lines)


def no_fetch(*_args, **_kwargs):
    raise AssertionError("tidak boleh mengambil dari jaringan")


def test_cli_disetujui_dengan_stop_dari_atr():
    code, text = run_cli([*BASE_ARGS, "--atr", "150", *MANUAL_FILTERS], fetch=no_fetch)
    assert code == 0
    assert "stop 89,700.00" in text
    assert "DISETUJUI: qty 0.011" in text
    assert "argumen perintah" in text
    assert "biaya dan slippage" in text
    assert "RISK" in text


def test_cli_stop_langsung_dan_sisi_short():
    code, text = run_cli(
        ["--side", "short", "--equity", "1000", "--entry", "90000", "--stop", "90300", *MANUAL_FILTERS],
        fetch=no_fetch,
    )
    assert code == 0
    assert "SHORT BTCUSDT" in text and "DISETUJUI" in text


def test_cli_ditolak_memberi_kode_satu_dan_alasan():
    code, text = run_cli(
        ["--side", "long", "--equity", "100", "--entry", "90000", "--atr", "150", *MANUAL_FILTERS], fetch=no_fetch
    )
    assert code == 1
    assert "DITOLAK" in text and "BELOW_MIN_NOTIONAL" in text


@pytest.mark.parametrize(
    "args",
    [
        [*BASE_ARGS, *MANUAL_FILTERS],  # tanpa --stop dan --atr
        [*BASE_ARGS, "--atr", "150", "--step", "0.001"],  # aturan bursa setengah terisi
        [*BASE_ARGS, "--atr", "150", "--risk-pct", "50", *MANUAL_FILTERS],  # aturan risiko tidak masuk akal
        [*BASE_ARGS, "--atr", "0", *MANUAL_FILTERS],
        [*BASE_ARGS, "--atr", "150", "--step", "abc", "--min-qty", "1", "--min-notional", "1"],
    ],
)
def test_cli_masukan_salah_memberi_kode_dua(args):
    code, text = run_cli(args, fetch=no_fetch)
    assert code == 2
    assert text.startswith("GAGAL")


def test_cli_mengambil_aturan_bursa_lalu_menyimpannya(tmp_path: Path):
    calls: list[tuple] = []

    def fake_fetch(symbol, *, market):
        calls.append((symbol, market))
        return SymbolFilters.from_exchange_info(futures_exchange_info(), symbol)

    path = tmp_path / "filters.json"
    args = [*BASE_ARGS, "--atr", "150", "--filters-file", str(path)]
    code, text = run_cli(args, fetch=fake_fetch)
    assert code == 0 and calls == [("BTCUSDT", "futures")]
    assert "Binance exchangeInfo (futures)" in text
    assert load_symbol_filters(path)["BTCUSDT"].min_notional == Decimal("100")
    assert json.loads(path.read_text())["source"] == "Binance exchangeInfo (futures)"
    # Kali kedua dibaca dari file, tanpa jaringan.
    code, text = run_cli(args, fetch=no_fetch)
    assert code == 0 and f"file {path}" in text


def test_cli_gagal_mengambil_aturan_bursa_memberi_kode_dua():
    def blocked(symbol, *, market):
        raise DataSourceError("HTTP 451")

    code, text = run_cli([*BASE_ARGS, "--atr", "150"], fetch=blocked)
    assert code == 2
    assert "GAGAL mengambil aturan bursa: HTTP 451" in text
    assert "--min-notional" in text

    def missing(symbol, *, market):
        raise KeyError(f"Simbol {symbol} tidak ada di exchangeInfo")

    code, text = run_cli([*BASE_ARGS, "--atr", "150", "--symbol", "abcusdt"], fetch=missing)
    assert code == 2 and "ABCUSDT" in text


def test_describe_satu_baris():
    engine = make_engine()
    assert describe(engine.evaluate(intent(), account())) == "DISETUJUI LONG BTCUSDT qty 0.011 (RISK)"
    assert describe(engine.evaluate(intent(stop=90_100.0), account())) == "DITOLAK LONG BTCUSDT: INVALID_STOP"


# --------------------------------------------------------------------------- penjaga arsitektur
def test_paket_risk_tidak_mengimpor_ui_dan_tidak_mengirim_order():
    folder = Path(risk.__file__).parent
    for path in folder.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        for banned in ("import reflex", "import plotly", "_quant_core_visual", "requests.post", "/order"):
            assert banned not in source, f"{path.name} memuat {banned!r}"


def test_keputusan_bisa_dijadikan_json():
    decision = make_engine().evaluate(intent(strategy_id="contoh"), account())
    payload = json.loads(json.dumps(decision.to_dict()))
    assert payload["approved"] is True and payload["strategy_id"] == "contoh"
    assert payload["reasons"] == [] and payload["qty_text"] == "0.011"
