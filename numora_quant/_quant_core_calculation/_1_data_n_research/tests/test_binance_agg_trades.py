"""`BinanceRestClient.agg_trades`: parameter, bobot, dan validasi. Memakai sesi tiruan, tanpa jaringan."""

from __future__ import annotations

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.base import DataSourceError
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_client import BinanceRestClient
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_endpoints import (
    AGG_TRADES_MAX_LIMIT,
    FUTURES,
    SPOT,
    SPOT_DATA,
)

from ._binance_fakes import T0, FakeResponse, FakeSession

ROW = {"a": 26129, "p": "0.01633102", "q": "4.70443515", "nq": "4.7", "f": 27781, "l": 27781, "T": T0, "m": True}


def make(market="futures", responses=None, sleeps=None, now=lambda: 0.0):
    session = FakeSession(responses if responses is not None else [FakeResponse(200, [ROW])])
    sleeps = [] if sleeps is None else sleeps
    client = BinanceRestClient(market, session=session, sleep=sleeps.append, now=now)
    return client, session


@pytest.mark.parametrize(
    ("market", "url"),
    [
        ("futures", "https://fapi.binance.com/fapi/v1/aggTrades"),
        ("futures_testnet", "https://demo-fapi.binance.com/fapi/v1/aggTrades"),
        ("spot", "https://api.binance.com/api/v3/aggTrades"),
    ],
)
def test_alamat_dan_parameter_from_id(market, url):
    client, session = make(market)
    rows = client.agg_trades("btcusdt", from_id=26129)
    assert rows == [ROW]
    assert session.calls == [(url, {"symbol": "BTCUSDT", "limit": 1000, "fromId": 26129})]


def test_parameter_waktu_dan_limit():
    client, session = make()
    client.agg_trades("BTCUSDT", start_time=T0, end_time=T0 + 59_999, limit=5)
    assert session.calls[0][1] == {"symbol": "BTCUSDT", "limit": 5, "startTime": T0, "endTime": T0 + 59_999}


def test_tanpa_parameter_mengambil_yang_terbaru():
    client, session = make()
    client.agg_trades("BTCUSDT")
    assert session.calls[0][1] == {"symbol": "BTCUSDT", "limit": 1000}


def test_bobot_aggtrades_per_pasar():
    assert FUTURES.agg_trades_weight() == 20
    assert SPOT.agg_trades_weight() == 4 and SPOT_DATA.agg_trades_weight() == 4
    assert AGG_TRADES_MAX_LIMIT == 1000


def test_bobot_20_dihitung_sebelum_mengirim():
    # 1900 terpakai + 20 <= 2400 * 0.8 (1920): langsung; 1901 + 20 > 1920: tunggu menit berikutnya.
    sleeps = []
    headers = {"X-MBX-USED-WEIGHT-1M": "1900"}
    client, _ = make(responses=[FakeResponse(200, [], headers=headers)] * 3, sleeps=sleeps, now=lambda: 30.0)
    client.agg_trades("BTCUSDT")
    client.agg_trades("BTCUSDT")
    assert sleeps == []
    client.used_weight = 1901
    client.agg_trades("BTCUSDT")
    assert sleeps == [30.5]


@pytest.mark.parametrize("kwargs", [{"start_time": T0}, {"end_time": T0}, {"start_time": T0, "end_time": T0 + 1}])
def test_from_id_tidak_boleh_dicampur_dengan_waktu(kwargs):
    client, session = make()
    with pytest.raises(ValueError, match="from_id"):
        client.agg_trades("BTCUSDT", from_id=1, **kwargs)
    assert session.calls == []


@pytest.mark.parametrize("limit", [0, 1001])
def test_limit_divalidasi(limit):
    client, session = make()
    with pytest.raises(ValueError, match="limit"):
        client.agg_trades("BTCUSDT", limit=limit)
    assert session.calls == []


def test_jawaban_bukan_daftar_ditolak():
    client, _ = make(responses=[FakeResponse(200, {"code": 0})])
    with pytest.raises(DataSourceError, match="aggTrades"):
        client.agg_trades("BTCUSDT")
