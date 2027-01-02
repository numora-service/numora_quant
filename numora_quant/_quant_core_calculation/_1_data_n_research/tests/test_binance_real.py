"""`RealMoneyClient` (akun asli) dan metode order manual `SignedClient`, tanpa jaringan. Semua kunci karangan."""

from __future__ import annotations

import dataclasses
from decimal import Decimal
from urllib.parse import parse_qsl, urlsplit

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.base import DataSourceError
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_endpoints import get_market
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_real import (
    ENV_REAL_ENABLE,
    ENV_REAL_KEY,
    ENV_REAL_SECRET,
    REAL_REST_BASE,
    RealMoneyClient,
    load_real_credentials,
    real_money_enabled,
)
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_signed import (
    ENV_KEY,
    ENV_SECRET,
    TESTNET_REST_BASE,
    Credentials,
    CredentialsError,
    LiveTradingBlocked,
    OrderRejected,
    OrderUnknown,
    SignedClient,
    sign,
)

from ._binance_fakes import FakeResponse
from .test_binance_signed import NOW_S, UNKNOWN_503, SignedFakeSession, error

KEY = "kunciAsliTiruanQWE123"
SECRET = "rahasiaAsliTiruanZXC456"
CREDS = Credentials(KEY, SECRET)
ON = {ENV_REAL_ENABLE: "1"}
POST = ("POST", "/fapi/v1/order")
DELETE = ("DELETE", "/fapi/v1/order")
LIMIT_OK = {"clientOrderId": "nm-r-1-abc", "orderId": 77, "status": "NEW", "executedQty": "0", "updateTime": 5}


def real(routes=None, env=ON, **kwargs):
    session = SignedFakeSession(routes)
    client = RealMoneyClient(CREDS, env=env, session=session, sleep=lambda _s: None, now=lambda: NOW_S, **kwargs)
    return client, session


def demo(routes=None):
    session = SignedFakeSession(routes)
    return SignedClient(CREDS, session=session, sleep=lambda _s: None, now=lambda: NOW_S), session


def limit(client, tif="GTC", reduce_only=False):
    return client.limit_order(
        symbol="BTCUSDT",
        side="SELL",
        quantity="0.002",
        price="95000.1",
        time_in_force=tif,
        reduce_only=reduce_only,
        client_id="nm-r-1-abc",
    )


def query(session, index=-1):
    return dict(parse_qsl(urlsplit(session.calls[index][1]).query))


# ---------------------------------------------------------------------- pagar uang asli
@pytest.mark.parametrize("env", [{}, {ENV_REAL_ENABLE: "0"}, {ENV_REAL_ENABLE: "true"}, {ENV_REAL_ENABLE: "yes"}])
def test_client_uang_asli_tidak_bisa_dibuat_tanpa_saklar_pemilik(env):
    assert not real_money_enabled(env)
    session = SignedFakeSession()
    with pytest.raises(LiveTradingBlocked, match=ENV_REAL_ENABLE):
        RealMoneyClient(CREDS, env=env, session=session)
    with pytest.raises(LiveTradingBlocked, match=ENV_REAL_ENABLE):
        load_real_credentials({**env, ENV_REAL_KEY: KEY, ENV_REAL_SECRET: SECRET})
    assert session.calls == []


def test_saklar_dibaca_dari_environment_proses_bila_env_tidak_diberikan(monkeypatch):
    monkeypatch.delenv(ENV_REAL_ENABLE, raising=False)
    with pytest.raises(LiveTradingBlocked):
        RealMoneyClient(CREDS, session=SignedFakeSession())
    monkeypatch.setenv(ENV_REAL_ENABLE, " 1 ")
    assert real_money_enabled()
    assert repr(RealMoneyClient(CREDS, session=SignedFakeSession())) == "RealMoneyClient(market='futures')"


@pytest.mark.parametrize(
    "market",
    [
        "futures_testnet",
        "spot",
        dataclasses.replace(get_market("futures"), rest_base="https://contoh.invalid"),
        dataclasses.replace(get_market("futures"), is_testnet=True),
    ],
    ids=["testnet", "spot", "alamat_lain", "bertanda_testnet"],
)
def test_client_uang_asli_hanya_menerima_futures_produksi(market):
    with pytest.raises(LiveTradingBlocked):
        RealMoneyClient(CREDS, market, env=ON, session=SignedFakeSession())


def test_client_testnet_tetap_menolak_produksi_dan_kelas_turunan_yang_alamatnya_dibelokkan():
    with pytest.raises(LiveTradingBlocked):
        SignedClient(CREDS, "futures", session=SignedFakeSession())

    class Bengkok(SignedClient):
        REST_BASE = REAL_REST_BASE

    class BengkokAsli(RealMoneyClient):
        REST_BASE = "https://contoh.invalid"

    with pytest.raises(LiveTradingBlocked):
        Bengkok(CREDS, session=SignedFakeSession())
    with pytest.raises(LiveTradingBlocked):
        BengkokAsli(CREDS, env=ON, session=SignedFakeSession())


def test_kunci_asli_dan_kunci_testnet_memakai_nama_berbeda():
    assert {ENV_REAL_KEY, ENV_REAL_SECRET}.isdisjoint({ENV_KEY, ENV_SECRET})
    env = {**ON, ENV_KEY: "kunciTestnet", ENV_SECRET: "rahasiaTestnet"}
    with pytest.raises(CredentialsError) as caught:  # kunci testnet tidak pernah dipakai sebagai kunci asli
        load_real_credentials(env)
    assert ENV_REAL_KEY in str(caught.value) and "kunciTestnet" not in str(caught.value)
    creds = load_real_credentials({**env, ENV_REAL_KEY: f" {KEY} ", ENV_REAL_SECRET: SECRET})
    assert (creds.api_key, creds.secret) == (KEY, SECRET) and KEY not in repr(creds)
    with pytest.raises(CredentialsError) as caught:
        load_real_credentials({**ON, ENV_REAL_KEY: "ada spasi", ENV_REAL_SECRET: SECRET})
    assert "ada spasi" not in str(caught.value)


# ---------------------------------------------------------------------- permintaan
def test_semua_permintaan_uang_asli_pergi_ke_fapi_bertanda_tangan_dan_tanpa_pengalihan():
    client, session = real({POST: [FakeResponse(200, LIMIT_OK)]})
    result = limit(client, tif="GTX", reduce_only=True)
    assert (result.order_id, result.status, result.executed_qty) == (77, "NEW", Decimal("0"))
    assert all(url.startswith(REAL_REST_BASE + "/fapi/") for _, url, _ in session.calls)
    assert not any(TESTNET_REST_BASE in url for _, url, _ in session.calls)
    assert session.redirects == [False] * len(session.calls)
    method, url, headers = session.calls[-1]
    assert method == "POST" and headers == {"X-MBX-APIKEY": KEY}
    sent = query(session)
    assert {k: sent[k] for k in ("symbol", "side", "type", "timeInForce", "quantity", "price", "reduceOnly")} == {
        "symbol": "BTCUSDT",
        "side": "SELL",
        "type": "LIMIT",
        "timeInForce": "GTX",
        "quantity": "0.002",
        "price": "95000.1",
        "reduceOnly": "true",
    }
    assert sent["newClientOrderId"] == "nm-r-1-abc" and sent["newOrderRespType"] == "RESULT"
    text = urlsplit(url).query
    payload, signature = text.rsplit("&signature=", 1)
    assert signature == sign(payload, SECRET) and SECRET not in url


def test_order_limit_tanpa_reduce_only_tidak_mengirim_parameter_itu_dan_tif_asing_ditolak_sebelum_kirim():
    client, session = demo({POST: [FakeResponse(200, LIMIT_OK)]})
    limit(client)
    assert "reduceOnly" not in query(session) and query(session)["timeInForce"] == "GTC"
    before = len(session.calls)
    with pytest.raises(ValueError):
        limit(client, tif="GTD")
    with pytest.raises(ValueError):
        client.limit_order(
            symbol="BTCUSDT",
            side="LONG",
            quantity="1",
            price="1",
            time_in_force="GTC",
            reduce_only=False,
            client_id="x",
        )
    assert len(session.calls) == before


def test_order_uang_asli_yang_nasibnya_tidak_jelas_tidak_dikirim_ulang():
    client, session = real({POST: [error(503, msg=UNKNOWN_503)]})
    with pytest.raises(OrderUnknown):
        limit(client)
    assert session.count("POST", "/fapi/v1/order") == 1
    client, session = real({POST: [ConnectionError(f"putus {SECRET}")]})
    with pytest.raises(OrderUnknown) as caught:
        limit(client)
    assert session.count("POST", "/fapi/v1/order") == 1 and SECRET not in str(caught.value)


def test_kunci_ditolak_memberi_petunjuk_akun_asli_tanpa_membocorkan_kunci():
    client, session = real({POST: [error(401, -2015, f"Invalid API-key {KEY}")]})
    with pytest.raises(OrderRejected) as caught:
        limit(client)
    assert "akun Binance asli" in str(caught.value) and KEY not in str(caught.value)


def test_batal_order_memakai_delete_dan_tidak_diulang():
    done = {**LIMIT_OK, "status": "CANCELED"}
    client, session = real({DELETE: [FakeResponse(200, done)]})
    assert client.cancel_order(symbol="BTCUSDT", order_id=77).status == "CANCELED"
    assert session.calls[-1][0] == "DELETE" and query(session)["orderId"] == "77"
    client, session = real({DELETE: [error(400, -2011, "Unknown order sent.")]})
    with pytest.raises(OrderRejected) as caught:
        client.cancel_order(symbol="BTCUSDT", order_id=77)
    assert caught.value.code == -2011
    client, session = real({DELETE: [error(504, text="<html>gateway</html>")]})
    with pytest.raises(OrderUnknown):
        client.cancel_order(symbol="BTCUSDT", order_id=77)
    assert session.count("DELETE", "/fapi/v1/order") == 1


def test_baca_order_terbuka_posisi_dan_mark_price():
    routes = {
        ("GET", "/fapi/v1/openOrders"): [FakeResponse(200, [{"orderId": 1, "symbol": "BTCUSDT"}, "rusak"])],
        ("GET", "/fapi/v3/positionRisk"): [
            FakeResponse(200, [{"symbol": "BTCUSDT", "positionAmt": "0.002"}, {"symbol": "ETHUSDT"}])
        ],
        ("GET", "/fapi/v1/premiumIndex"): [FakeResponse(200, {"symbol": "BTCUSDT", "markPrice": "95123.40000000"})],
    }
    client, session = real(routes)
    assert client.open_orders("BTCUSDT") == [{"orderId": 1, "symbol": "BTCUSDT"}]
    assert client.positions("BTCUSDT") == [{"symbol": "BTCUSDT", "positionAmt": "0.002"}]
    assert client.mark_price("BTCUSDT") == Decimal("95123.40000000")
    method, url, headers = session.calls[-1]
    assert headers == {} and "signature" not in url  # mark price publik: tanpa kunci dan tanpa tanda tangan


@pytest.mark.parametrize("payload", [{"markPrice": "0"}, {"symbol": "BTCUSDT"}, [], {"markPrice": "abc"}])
def test_mark_price_yang_tidak_wajar_ditolak(payload):
    client, _ = demo({("GET", "/fapi/v1/premiumIndex"): [FakeResponse(200, payload)]})
    with pytest.raises(DataSourceError):
        client.mark_price("BTCUSDT")
