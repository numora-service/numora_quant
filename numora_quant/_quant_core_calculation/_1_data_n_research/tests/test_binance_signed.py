"""`SignedClient` testnet futures: tanda tangan, pagar pasar, kunci, dan aturan kirim ulang, tanpa jaringan.

Kunci di sini karangan. Satu-satunya pasangan rahasia dan tanda tangan asli adalah vektor uji resmi Binance
(publik, dari dokumentasi).
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal
from urllib.parse import parse_qsl, urlsplit

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.base import DataSourceError, RateLimitError
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_client import (
    BinanceRequestError,
    IPBannedError,
    RegionBlockedError,
)
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_endpoints import get_market
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_signed import (
    ENV_KEY,
    ENV_SECRET,
    Credentials,
    CredentialsError,
    LiveTradingBlocked,
    OrderRejected,
    OrderResult,
    OrderUnknown,
    SignedClient,
    StopResult,
    load_credentials,
    sign,
)

from ._binance_fakes import FakeResponse

KEY = "kunciTiruanABC123def456"
SECRET = "rahasiaTiruanXYZ789uvw000"
CREDS = Credentials(KEY, SECRET)
NOW_S = 1_798_243_200.0  # jam lokal tiruan (detik)
SERVER_MS = 1_798_243_200_250  # jam server 250 ms di depan
BASE = "https://demo-fapi.binance.com"
ORDER_OK = {
    "clientOrderId": "nq-abc-1-e",
    "orderId": 42,
    "status": "FILLED",
    "executedQty": "0.010",
    "updateTime": 1_798_243_200_300,
}
UNKNOWN_503 = "Unknown error, please check your request or try again later."


class SignedFakeSession:
    """Sesi tiruan dengan metode `request`. Jawaban per (metode, path) diambil berurutan; yang terakhir diulang.

    `/fapi/v1/time` dijawab otomatis bila tidak diatur.
    """

    def __init__(self, routes=None, server_ms=SERVER_MS):
        self.routes = {key: list(value) for key, value in (routes or {}).items()}
        self.server_ms = server_ms
        self.calls: list[tuple[str, str, dict]] = []
        self.redirects: list[bool] = []

    def request(self, method, url, headers=None, timeout=None, allow_redirects=True):
        self.calls.append((method, url, dict(headers or {})))
        self.redirects.append(allow_redirects)
        path = urlsplit(url).path
        key = (method, path)
        if key not in self.routes and path == "/fapi/v1/time":
            return FakeResponse(200, {"serverTime": self.server_ms})
        queue = self.routes[key]
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if callable(item) and not isinstance(item, FakeResponse):
            item = item(url)
        if isinstance(item, BaseException):
            raise item
        return item

    def paths(self, method=None):
        return [urlsplit(url).path for m, url, _ in self.calls if method is None or m == method]

    def count(self, method, path):
        return self.paths(method).count(path)


def make(routes=None, *, now=lambda: NOW_S, sleeps=None, **kwargs):
    session = SignedFakeSession(routes)
    sleeps = [] if sleeps is None else sleeps
    client = SignedClient(CREDS, session=session, sleep=sleeps.append, now=now, **kwargs)
    return client, session


def error(status, code=None, msg="", text=""):
    payload = None
    if code is not None:
        payload = {"code": code, "msg": msg}
    elif msg:
        payload = {"msg": msg}
    return FakeResponse(status, payload, text=text)


def order(client, reduce_only=False, side="BUY"):
    return client.market_order(
        symbol="BTCUSDT", side=side, quantity="0.010", reduce_only=reduce_only, client_id="nq-abc-1-e"
    )


POST = ("POST", "/fapi/v1/order")
ALGO_POST = ("POST", "/fapi/v1/algoOrder")
ALGO_GET = ("GET", "/fapi/v1/algoOrder")
ALGO_DELETE = ("DELETE", "/fapi/v1/algoOrder")
OPEN_ALGO = ("GET", "/fapi/v1/openAlgoOrders")
STOP_OK = {
    "algoId": 5001,
    "clientAlgoId": "nq-abc-1-s",
    "algoType": "CONDITIONAL",
    "orderType": "STOP_MARKET",
    "symbol": "BTCUSDT",
    "side": "SELL",
    "triggerPrice": "94.9",
    "algoStatus": "NEW",
    "actualOrderId": "",
    "actualPrice": "0.00000",
    "updateTime": 1_798_243_200_400,
}
CANCEL_OK = {"algoId": 5001, "clientAlgoId": "nq-abc-1-s", "code": "200", "msg": "success"}


def stop(client, side="SELL", trigger="94.9"):
    return client.place_stop(symbol="BTCUSDT", side=side, trigger_price=trigger, client_id="nq-abc-1-s")


def query_of(session, index=-1):
    return dict(parse_qsl(urlsplit(session.calls[index][1]).query))


# ---------------------------------------------------------------------- tanda tangan dan pagar pasar
def test_tanda_tangan_sama_dengan_vektor_resmi_binance():
    secret = "2b5eb11e18796d12d88f13dc27dbbd02c2cc51ff7059765ed9821957d82bb4d9"
    payload = (
        "symbol=BTCUSDT&side=BUY&type=LIMIT&quantity=1&price=9000&timeInForce=GTC&recvWindow=5000"
        "&timestamp=1591702613943"
    )
    assert sign(payload, secret) == "3c661234138461fcc7a7d8746c6558c9842d4e10870d2ecbedf7777cad694af9"


@pytest.mark.parametrize(
    "market",
    [
        "futures",
        "spot",
        "spot_testnet",
        dataclasses.replace(get_market("futures_testnet"), rest_base="https://fapi.binance.com"),
    ],
    ids=["futures", "spot", "spot_testnet", "testnet_beralamat_produksi"],
)
def test_pasar_selain_testnet_futures_ditolak(market):
    session = SignedFakeSession()
    with pytest.raises(LiveTradingBlocked):
        SignedClient(CREDS, market, session=session)
    assert session.calls == []


def test_hanya_futures_testnet_dan_semua_alamat_ke_demo_fapi():
    routes = {
        ("GET", "/fapi/v1/positionSide/dual"): [FakeResponse(200, {"dualSidePosition": False})],
        ("GET", "/fapi/v3/positionRisk"): [FakeResponse(200, [])],
        ("GET", "/fapi/v1/openOrders"): [FakeResponse(200, [])],
        ("GET", "/fapi/v1/openAlgoOrders"): [FakeResponse(200, [])],
        ("GET", "/fapi/v3/balance"): [FakeResponse(200, [])],
        ("GET", "/fapi/v1/order"): [FakeResponse(200, ORDER_OK)],
        POST: [FakeResponse(200, ORDER_OK)],
        ALGO_POST: [FakeResponse(200, STOP_OK)],
        ALGO_GET: [FakeResponse(200, STOP_OK)],
        ALGO_DELETE: [FakeResponse(200, CANCEL_OK)],
    }
    client, session = make(routes)
    assert client.market.key == "futures_testnet"
    client.hedge_mode()
    client.position_amount("BTCUSDT")
    client.open_order_count("BTCUSDT")
    client.open_stop_ids("BTCUSDT")
    client.available_balance()
    client.find_order(symbol="BTCUSDT", client_id="nq-abc-1-e")
    order(client)
    stop(client)
    client.find_stop(client_id="nq-abc-1-s")
    client.cancel_stop(client_id="nq-abc-1-s")
    client.sync_time()
    assert len(session.calls) == 12  # termasuk satu /fapi/v1/time di awal dan sync_time di akhir
    assert all(url.startswith(BASE + "/") for _, url, _ in session.calls)
    assert SignedClient(CREDS, get_market("futures_testnet"), session=session).market.key == "futures_testnet"


@pytest.mark.parametrize(
    "base",
    [
        "https://demo-fapi.binance.com/",
        "http://demo-fapi.binance.com",
        "https://demo-fapi.binance.com:8443",
        "https://demo-fapi.binance.com/fapi",
        "https://DEMO-fapi.binance.com",
        "https://demo-fapi.binance.com.contoh.net",
    ],
)
def test_alamat_testnet_harus_persis(base):
    market = dataclasses.replace(get_market("futures_testnet"), rest_base=base)
    with pytest.raises(LiveTradingBlocked):
        SignedClient(CREDS, market, session=SignedFakeSession())


def test_pengalihan_alamat_tidak_diikuti():
    client, session = make({("GET", "/fapi/v3/balance"): [FakeResponse(200, [])], POST: [FakeResponse(200, ORDER_OK)]})
    client.available_balance()
    order(client)
    assert session.redirects and not any(session.redirects)


@pytest.mark.parametrize("status", [301, 302, 307, 308])
@pytest.mark.parametrize("is_order", [False, True])
def test_jawaban_3xx_ditolak(status, is_order):
    path = POST if is_order else ("GET", "/fapi/v3/balance")
    redirect = FakeResponse(status, None, headers={"Location": "https://fapi.binance.com/fapi/v1/order"})
    client, session = make({path: [redirect, FakeResponse(200, ORDER_OK if is_order else [])]})
    with pytest.raises(OrderRejected if is_order else DataSourceError) as info:
        order(client) if is_order else client.available_balance()
    assert not isinstance(info.value, OrderUnknown)
    assert info.value.status == status
    assert "pengalihan" in str(info.value) and "tidak diikuti" in str(info.value)
    assert "fapi.binance.com/fapi/v1/order" not in str(info.value)  # alamat tujuan pengalihan tidak disalin
    assert session.count(*path) == 1
    assert all(url.startswith(BASE + "/") for _, url, _ in session.calls)


def test_alamat_tujuan_tetap_walau_objek_pasar_diganti_setelah_client_dibuat():
    client, session = make({POST: [FakeResponse(200, ORDER_OK)]})
    client.market = dataclasses.replace(client.market, rest_base="https://fapi.binance.com")
    order(client)
    assert session.calls and all(url.startswith(BASE + "/") for _, url, _ in session.calls)


@pytest.mark.parametrize("kwargs", [{"recv_window": 0}, {"recv_window": 60_001}, {"max_retries": -1}])
def test_argumen_client_yang_tidak_wajar_ditolak(kwargs):
    with pytest.raises(ValueError):
        SignedClient(CREDS, session=SignedFakeSession(), **kwargs)


# ---------------------------------------------------------------------- kunci
@pytest.mark.parametrize(
    ("env", "names"),
    [
        ({ENV_SECRET: SECRET}, [ENV_KEY]),
        ({ENV_KEY: KEY}, [ENV_SECRET]),
        ({}, [ENV_KEY, ENV_SECRET]),
        ({ENV_KEY: "   ", ENV_SECRET: SECRET}, [ENV_KEY]),
    ],
)
def test_kunci_kosong_menyebut_nama_variabelnya(env, names):
    with pytest.raises(CredentialsError) as info:
        load_credentials(env)
    message = str(info.value)
    for name in names:
        assert name in message
    for value in env.values():
        if value.strip():
            assert value not in message
    if len(names) == 1:
        other = ENV_SECRET if names == [ENV_KEY] else ENV_KEY
        assert other not in message


@pytest.mark.parametrize(
    "env",
    [
        {ENV_KEY: "kunci tiruan", ENV_SECRET: SECRET},
        {ENV_KEY: KEY, ENV_SECRET: "rahasia\ttiruan"},
        {ENV_KEY: "kunciTiruanÄ", ENV_SECRET: SECRET},
    ],
)
def test_kunci_berisi_spasi_atau_karakter_aneh_ditolak_tanpa_menampilkan_nilai(env):
    with pytest.raises(CredentialsError) as info:
        load_credentials(env)
    for value in env.values():
        assert value not in str(info.value)


def test_kunci_dibaca_dan_spasi_di_tepi_dibuang():
    creds = load_credentials({ENV_KEY: f"  {KEY}\n", ENV_SECRET: f"\t{SECRET} "})
    assert creds.api_key == KEY and creds.secret == SECRET


def test_kunci_akun_asli_tidak_pernah_dibaca(monkeypatch):
    monkeypatch.delenv(ENV_KEY, raising=False)
    monkeypatch.delenv(ENV_SECRET, raising=False)
    monkeypatch.setenv("BINANCE_API_KEY", "kunciAsliTiruan111")
    monkeypatch.setenv("BINANCE_API_SECRET", "rahasiaAsliTiruan222")
    with pytest.raises(CredentialsError) as info:
        load_credentials()
    assert "kunciAsliTiruan111" not in str(info.value) and "rahasiaAsliTiruan222" not in str(info.value)
    with pytest.raises(CredentialsError):
        load_credentials({"BINANCE_API_KEY": "kunciAsliTiruan111", "BINANCE_API_SECRET": "rahasiaAsliTiruan222"})
    monkeypatch.setenv(ENV_KEY, KEY)
    monkeypatch.setenv(ENV_SECRET, SECRET)
    assert load_credentials() == CREDS


def test_repr_tidak_memuat_kunci():
    client, _ = make()
    for text in (repr(CREDS), str(CREDS), repr(client), str(client)):
        assert KEY not in text and SECRET not in text
    assert "futures_testnet" in repr(client)


def _secret_parts(session):
    """Nilai rahasia yang tidak boleh muncul di pesan: kunci, rahasia, dan tanda tangan permintaan."""
    parts = [KEY, SECRET]
    for _, url, _ in session.calls:
        query = dict(parse_qsl(urlsplit(url).query))
        if "signature" in query:
            parts.append(query["signature"])
    return parts


@pytest.mark.parametrize("is_order", [False, True])
def test_pesan_error_tidak_membocorkan_url_bertanda_tangan(is_order):
    def boom(url):
        return ConnectionError(f"gagal menghubungi {url} dengan kunci {KEY}")

    path = POST if is_order else ("GET", "/fapi/v3/positionRisk")
    client, session = make({path: [boom]})
    expected = OrderUnknown if is_order else DataSourceError
    with pytest.raises(expected) as info:
        order(client) if is_order else client.position_amount("BTCUSDT")
    text = str(info.value) + repr(info.value)
    assert any("signature=" in url for _, url, _ in session.calls)
    for part in _secret_parts(session):
        assert part not in text
    assert "signature" not in text


@pytest.mark.parametrize("is_order", [False, True])
def test_isi_jawaban_bukan_json_tidak_disalin_ke_pesan(is_order):
    path = POST if is_order else ("GET", "/fapi/v3/balance")
    body = "<html>RAHASIA-HALAMAN-GATEWAY</html>"
    client, _ = make({path: [error(400, text=body)]}, max_retries=0)
    with pytest.raises(DataSourceError) as info:
        order(client) if is_order else client.available_balance()
    assert "RAHASIA-HALAMAN-GATEWAY" not in str(info.value)


@pytest.mark.parametrize("is_order", [False, True])
def test_pesan_json_bursa_disalin_setelah_disamarkan(is_order):
    path = POST if is_order else ("GET", "/fapi/v3/balance")

    def echo(url):
        query = urlsplit(url).query
        return error(400, -1102, f"Mandatory parameter. {query} kunci {KEY} rahasia {SECRET}")

    client, session = make({path: [echo]})
    with pytest.raises(BinanceRequestError) as info:
        order(client) if is_order else client.available_balance()
    text = str(info.value)
    assert "Mandatory parameter" in text
    for part in _secret_parts(session):
        assert part not in text
    assert "***" in text


def test_pesan_error_bursa_tidak_memuat_kunci_atau_tanda_tangan():
    client, session = make({POST: [error(400, -2019, "Margin is insufficient.")]})
    with pytest.raises(OrderRejected) as info:
        order(client)
    for part in _secret_parts(session):
        assert part not in str(info.value)


# ---------------------------------------------------------------------- bentuk permintaan bertanda tangan
def test_permintaan_bertanda_tangan_lengkap_dan_signature_di_ujung():
    client, session = make({("GET", "/fapi/v3/positionRisk"): [FakeResponse(200, [])]})
    client.position_amount("BTCUSDT")
    assert session.paths() == ["/fapi/v1/time", "/fapi/v3/positionRisk"]
    time_call, call = session.calls
    assert time_call[2] == {} and "signature" not in time_call[1]
    method, url, headers = call
    assert headers == {"X-MBX-APIKEY": KEY}
    query = urlsplit(url).query
    pairs = parse_qsl(query)
    assert [name for name, _ in pairs] == ["symbol", "recvWindow", "timestamp", "signature"]
    values = dict(pairs)
    assert values["recvWindow"] == "5000"
    assert int(values["timestamp"]) == int(NOW_S * 1000) + 250
    assert client.time_offset_ms == 250
    unsigned, _, signature = query.rpartition("&signature=")
    assert signature == values["signature"] == sign(unsigned, SECRET)


def test_jam_disamakan_sekali_sebelum_permintaan_bertanda_tangan_pertama():
    client, session = make({("GET", "/fapi/v3/positionRisk"): [FakeResponse(200, [])]})
    assert client.time_offset_ms is None
    for _ in range(3):
        client.position_amount("BTCUSDT")
    assert session.count("GET", "/fapi/v1/time") == 1
    assert session.paths()[0] == "/fapi/v1/time"


def test_selisih_jam_diukur_dari_tengah_perjalanan():
    ticks = iter([1000.0, 1000.2])
    client, session = make(now=lambda: next(ticks))
    session.server_ms = 1_000_350
    assert client.sync_time() == 250  # tengah 1000.1 s = 1_000_100 ms


def test_recv_window_bisa_diatur():
    client, session = make({("GET", "/fapi/v3/balance"): [FakeResponse(200, [])]}, recv_window=60_000)
    client.available_balance()
    assert dict(parse_qsl(urlsplit(session.calls[-1][1]).query))["recvWindow"] == "60000"


@pytest.mark.parametrize("is_order", [False, True])
def test_kode_1021_menyamakan_jam_lalu_mengulang_sekali(is_order):
    path = POST if is_order else ("GET", "/fapi/v3/positionRisk")
    ok = FakeResponse(200, ORDER_OK if is_order else [])
    client, session = make({path: [error(400, -1021, "Timestamp outside recvWindow"), ok]})
    order(client) if is_order else client.position_amount("BTCUSDT")
    assert session.count("GET", "/fapi/v1/time") == 2
    assert session.count(*path) == 2


@pytest.mark.parametrize("is_order", [False, True])
def test_kode_1021_kedua_kali_menjadi_error(is_order):
    path = POST if is_order else ("GET", "/fapi/v3/positionRisk")
    client, session = make({path: [error(400, -1021, "Timestamp outside recvWindow")]})
    expected = OrderRejected if is_order else BinanceRequestError
    with pytest.raises(expected) as info:
        order(client) if is_order else client.position_amount("BTCUSDT")
    assert info.value.code == -1021
    assert session.count(*path) == 2
    assert session.count("GET", "/fapi/v1/time") == 2


# ---------------------------------------------------------------------- order MARKET
@pytest.mark.parametrize("reduce_only", [False, True])
def test_order_market_parameter(reduce_only):
    client, session = make({POST: [FakeResponse(200, ORDER_OK)]})
    result = order(client, reduce_only=reduce_only, side="SELL")
    method, url, headers = session.calls[-1]
    assert method == "POST" and urlsplit(url).path == "/fapi/v1/order"
    assert headers == {"X-MBX-APIKEY": KEY}
    query = dict(parse_qsl(urlsplit(url).query))
    assert query["symbol"] == "BTCUSDT" and query["side"] == "SELL" and query["type"] == "MARKET"
    assert query["quantity"] == "0.010"
    assert query["newOrderRespType"] == "RESULT"
    assert query["newClientOrderId"] == "nq-abc-1-e"
    if reduce_only:
        assert query["reduceOnly"] == "true"
    else:
        assert "reduceOnly" not in query
    assert result == OrderResult("nq-abc-1-e", 42, "FILLED", Decimal("0.010"), 0.0, 1_798_243_200_300)


@pytest.mark.parametrize("side", ["LONG", "buy", "", "SHORT"])
def test_order_dengan_sisi_tidak_dikenal_ditolak_sebelum_dikirim(side):
    client, session = make({POST: [FakeResponse(200, ORDER_OK)]})
    with pytest.raises(ValueError):
        order(client, side=side)
    assert session.calls == []


@pytest.mark.parametrize(("raw", "expected"), [(None, 0.0), ("", 0.0), ("29750.5", 29750.5)])
def test_harga_rata_rata_kosong_menjadi_nol(raw, expected):
    data = dict(ORDER_OK)
    if raw is not None:
        data["avgPrice"] = raw
    client, _ = make({POST: [FakeResponse(200, data)]})
    assert order(client).avg_price == expected


def test_jawaban_order_tanpa_status_adalah_error_data():
    client, _ = make({POST: [FakeResponse(200, {"orderId": 1})]})
    with pytest.raises(DataSourceError):
        order(client)


@pytest.mark.parametrize(
    "response",
    [
        ConnectionError("putus"),
        TimeoutError("lama"),
        error(503, text=UNKNOWN_503),
        error(503, -1000, UNKNOWN_503),
        error(408, -1007, "Timeout waiting for response from backend server."),
        error(400, -1007, "Timeout waiting for response from backend server."),
        error(503, -1007, "Timeout waiting for response from backend server."),
        error(400, -1006, "An unexpected response was received from the message bus."),
        error(502, text="Bad Gateway"),
        error(504, text="<html>Gateway Timeout</html>"),
        error(520, text="<html>origin error</html>"),
        error(500, text="<html>500</html>"),
        error(503, text="Service Unavailable."),
        error(408, text="Request Timeout"),
        error(503, -1001, "Internal error; unable to process your request. Please try again."),
        error(500, -1001, "Internal error; unable to process your request. Please try again."),
        error(503, msg="Service Unavailable. Please retry later"),
        FakeResponse(200, None, text="<html>rusak</html>"),
    ],
    ids=[
        "jaringan",
        "timeout",
        "503_teks",
        "503_json",
        "1007_408",
        "1007_400",
        "1007_503",
        "1006",
        "502",
        "504_html",
        "520",
        "500_html",
        "503_service_unavailable_bukan_json",
        "408",
        "503_internal_error",
        "500_internal_error",
        "503_service_unavailable_plus",
        "200_rusak",
    ],
)
def test_order_bernasib_tidak_jelas_tidak_dikirim_ulang(response):
    sleeps: list[float] = []
    client, session = make({POST: [response, FakeResponse(200, ORDER_OK)]}, sleeps=sleeps)
    with pytest.raises(OrderUnknown):
        order(client)
    assert session.count(*POST) == 1
    assert sleeps == []


@pytest.mark.parametrize(
    "failure",
    [
        error(503, msg="Service Unavailable."),
        error(503, msg="  service unavailable "),
        error(503, -1008, "Server is currently overloaded"),
        error(400, -1008, "Server is currently overloaded"),
        error(429, -1008, "Server is currently overloaded"),
    ],
    ids=["503_service_unavailable", "503_huruf_kecil", "1008_503", "1008_400", "1008_429"],
)
def test_order_yang_pasti_gagal_dicoba_lagi(failure):
    sleeps: list[float] = []
    client, session = make({POST: [failure, FakeResponse(200, ORDER_OK)]}, sleeps=sleeps)
    assert order(client).status == "FILLED"
    assert session.count(*POST) == 2
    assert sleeps == [0.5]


@pytest.mark.parametrize(
    "failure",
    [
        error(503, msg="Service Unavailable."),
        error(503, msg="  service unavailable "),
        error(503, -1008, "Server is currently overloaded"),
        error(400, -1008, "Server is currently overloaded"),
        error(429, -1008, "Server is currently overloaded"),
    ],
    ids=["503_service_unavailable", "503_huruf_kecil", "1008_503", "1008_400", "1008_429"],
)
def test_order_yang_selalu_pasti_gagal_menjadi_ditolak(failure):
    sleeps: list[float] = []
    client, session = make({POST: [failure]}, sleeps=sleeps, max_retries=2)
    with pytest.raises(OrderRejected):
        order(client)
    assert session.count(*POST) == 3
    assert sleeps == [0.5, 1.0, 2.0]


def test_order_kena_batas_laju_ditolak_tanpa_dikirim_ulang():
    sleeps: list[float] = []
    client, session = make(
        {POST: [error(429, -1015, "Too many new orders"), FakeResponse(200, ORDER_OK)]}, sleeps=sleeps
    )
    with pytest.raises(OrderRejected) as info:
        order(client)
    assert info.value.status == 429
    assert session.count(*POST) == 1 and sleeps == []


@pytest.mark.parametrize("code", [-2019, -4164, -1111])
def test_order_ditolak_bursa_membawa_kodenya(code):
    client, session = make({POST: [error(400, code, "ditolak")]})
    with pytest.raises(OrderRejected) as info:
        order(client)
    assert info.value.code == code and info.value.status == 400
    assert session.count(*POST) == 1


@pytest.mark.parametrize("code", [-2015, -2014, -1022])
@pytest.mark.parametrize("is_order", [False, True])
def test_kunci_ditolak_memberi_petunjuk(code, is_order):
    path = POST if is_order else ("GET", "/fapi/v3/balance")
    client, session = make({path: [error(401, code, "Invalid API-key, IP, or permissions for action.")]})
    expected = OrderRejected if is_order else BinanceRequestError
    with pytest.raises(expected) as info:
        order(client) if is_order else client.available_balance()
    assert "Kunci ditolak" in str(info.value) and "Demo Trading" in str(info.value)
    assert info.value.code == code
    assert session.count(*path) == 1


@pytest.mark.parametrize(("status", "expected"), [(418, IPBannedError), (451, RegionBlockedError)])
@pytest.mark.parametrize("is_order", [False, True])
def test_ip_diblokir_dan_wilayah_ditolak(status, expected, is_order):
    path = POST if is_order else ("GET", "/fapi/v3/balance")
    sleeps: list[float] = []
    client, session = make({path: [error(status, text="ditolak")]}, sleeps=sleeps)
    with pytest.raises(expected):
        order(client) if is_order else client.available_balance()
    assert session.count(*path) == 1 and sleeps == []


# ---------------------------------------------------------------------- permintaan baca
@pytest.mark.parametrize(
    "failure",
    [ConnectionError("putus"), error(500, text="Internal"), error(503, text=UNKNOWN_503), error(429, -1003, "x")],
    ids=["jaringan", "500", "503", "429"],
)
def test_baca_dicoba_ulang_lalu_berhasil(failure):
    sleeps: list[float] = []
    path = ("GET", "/fapi/v3/positionRisk")
    row = {"symbol": "BTCUSDT", "positionAmt": "0.5"}
    client, session = make({path: [failure, failure, FakeResponse(200, [row])]}, sleeps=sleeps)
    assert client.position_amount("BTCUSDT") == Decimal("0.5")
    assert session.count(*path) == 3
    assert sleeps == [0.5, 1.0]


@pytest.mark.parametrize(
    ("failure", "rate"),
    [(ConnectionError("putus"), False), (error(502, text="Bad Gateway"), False), (error(429, -1003, "x"), True)],
    ids=["jaringan", "502", "429"],
)
def test_baca_yang_selalu_gagal_menjadi_error_data(failure, rate):
    sleeps: list[float] = []
    path = ("GET", "/fapi/v3/positionRisk")
    client, session = make({path: [failure]}, sleeps=sleeps, max_retries=3, backoff_max=1.5)
    with pytest.raises(DataSourceError) as info:
        client.position_amount("BTCUSDT")
    assert isinstance(info.value, RateLimitError) is rate
    assert session.count(*path) == 4
    assert sleeps == [0.5, 1.0, 1.5, 1.5]


def test_baca_bukan_json_adalah_error_data():
    client, _ = make({("GET", "/fapi/v3/balance"): [FakeResponse(200, None, text="rusak")]})
    with pytest.raises(DataSourceError) as info:
        client.available_balance()
    assert not isinstance(info.value, OrderUnknown)


def test_cari_order_tidak_dikenal_menjadi_none():
    path = ("GET", "/fapi/v1/order")
    client, session = make({path: [error(400, -2013, "Order does not exist.")]})
    assert client.find_order(symbol="BTCUSDT", client_id="nq-abc-1-e") is None
    query = dict(parse_qsl(urlsplit(session.calls[-1][1]).query))
    assert query["origClientOrderId"] == "nq-abc-1-e" and query["symbol"] == "BTCUSDT"


@pytest.mark.parametrize("response", [error(400, -1102, "Mandatory parameter"), FakeResponse(200, [1, 2])])
def test_cari_order_error_lain_tetap_dilempar(response):
    client, _ = make({("GET", "/fapi/v1/order"): [response]})
    with pytest.raises(DataSourceError):
        client.find_order(symbol="BTCUSDT", client_id="nq-abc-1-e")


def test_cari_order_membaca_harga_rata_rata():
    data = {**ORDER_OK, "avgPrice": "29750.10", "status": "PARTIALLY_FILLED", "executedQty": "0.004"}
    client, _ = make({("GET", "/fapi/v1/order"): [FakeResponse(200, data)]})
    found = client.find_order(symbol="BTCUSDT", client_id="nq-abc-1-e")
    assert found == OrderResult("nq-abc-1-e", 42, "PARTIALLY_FILLED", Decimal("0.004"), 29750.10, 1_798_243_200_300)


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ([], Decimal(0)),
        ([{"symbol": "BTCUSDT", "positionAmt": "-0.109"}], Decimal("-0.109")),
        (
            [
                {"symbol": "BTCUSDT", "positionAmt": "0.010"},
                {"symbol": "ETHUSDT", "positionAmt": "5"},
                {"symbol": "BTCUSDT", "positionAmt": "0.005"},
            ],
            Decimal("0.015"),
        ),
    ],
)
def test_jumlah_posisi(rows, expected):
    client, _ = make({("GET", "/fapi/v3/positionRisk"): [FakeResponse(200, rows)]})
    assert client.position_amount("BTCUSDT") == expected


@pytest.mark.parametrize("payload", [{"symbol": "BTCUSDT"}, [{"symbol": "BTCUSDT", "positionAmt": "abc"}]])
def test_jumlah_posisi_dengan_jawaban_aneh_adalah_error(payload):
    client, _ = make({("GET", "/fapi/v3/positionRisk"): [FakeResponse(200, payload)]})
    with pytest.raises(DataSourceError):
        client.position_amount("BTCUSDT")


@pytest.mark.parametrize(("value", "expected"), [(True, True), (False, False), ("true", True), ("false", False)])
def test_mode_hedge(value, expected):
    client, _ = make({("GET", "/fapi/v1/positionSide/dual"): [FakeResponse(200, {"dualSidePosition": value})]})
    assert client.hedge_mode() is expected


def test_mode_hedge_tanpa_kolom_adalah_error():
    client, _ = make({("GET", "/fapi/v1/positionSide/dual"): [FakeResponse(200, {})]})
    with pytest.raises(DataSourceError):
        client.hedge_mode()


def test_jumlah_order_terbuka_hanya_order_biasa():
    routes = {
        ("GET", "/fapi/v1/openOrders"): [FakeResponse(200, [{"orderId": 1}, {"orderId": 2}])],
        OPEN_ALGO: [FakeResponse(200, [{"algoId": 9}])],
    }
    client, session = make(routes)
    assert client.open_order_count("BTCUSDT") == 2
    assert session.paths() == ["/fapi/v1/time", "/fapi/v1/openOrders"]  # openAlgoOrders tidak lagi ditanya
    assert query_of(session)["symbol"] == "BTCUSDT"


@pytest.mark.parametrize("payload", [{"total": 0}, None, "x"])
def test_jumlah_order_terbuka_bukan_daftar_adalah_error(payload):
    client, _ = make({("GET", "/fapi/v1/openOrders"): [FakeResponse(200, payload, text="x")]})
    with pytest.raises(DataSourceError):
        client.open_order_count("BTCUSDT")


def test_saldo_tersedia():
    rows = [{"asset": "BNB", "availableBalance": "1"}, {"asset": "USDT", "availableBalance": "4999.5"}]
    client, _ = make({("GET", "/fapi/v3/balance"): [FakeResponse(200, rows)]})
    assert client.available_balance() == Decimal("4999.5")
    assert client.available_balance("BNB") == Decimal("1")
    assert client.available_balance("USDC") is None


def test_header_jumlah_order_dibaca():
    headers = {"X-MBX-ORDER-COUNT-10S": "3", "x-mbx-order-count-1m": "17"}
    client, _ = make({POST: [FakeResponse(200, ORDER_OK, headers=headers)]})
    assert client.order_count_10s is None and client.order_count_1m is None
    order(client)
    assert client.order_count_10s == 3 and client.order_count_1m == 17
    assert client.request_count == 2  # waktu server + order


def test_path_di_luar_fapi_ditolak_sebelum_dikirim():
    client, session = make()
    with pytest.raises(LiveTradingBlocked):
        client._call("GET", "/sapi/v1/capital/config/getall", {})
    with pytest.raises(LiveTradingBlocked):
        client._call("POST", "/api/v3/order", {"symbol": "BTCUSDT"}, order=True)
    assert session.calls == []


@pytest.mark.parametrize(("header", "slept"), [("7", 7.0), ("0", 0.5), ("60", 60.0)])
def test_baca_kena_429_menghormati_retry_after(header, slept):
    sleeps: list[float] = []
    path = ("GET", "/fapi/v3/balance")
    limited = FakeResponse(429, {"code": -1003, "msg": "Too many requests"}, headers={"Retry-After": header})
    client, session = make({path: [limited, FakeResponse(200, [])]}, sleeps=sleeps)
    assert client.available_balance() is None
    assert sleeps == [slept] and session.count(*path) == 2


def test_retry_after_yang_terlalu_lama_langsung_menjadi_rate_limit():
    sleeps: list[float] = []
    path = ("GET", "/fapi/v3/balance")
    limited = FakeResponse(429, {"code": -1003, "msg": "Too many requests"}, headers={"Retry-After": "61"})
    client, session = make({path: [limited, FakeResponse(200, [])]}, sleeps=sleeps)
    with pytest.raises(RateLimitError):
        client.available_balance()
    assert sleeps == [] and session.count(*path) == 1


@pytest.mark.parametrize("status", [201, 202, 204])
def test_order_dengan_status_2xx_lain_bernasib_tidak_jelas(status):
    client, session = make({POST: [FakeResponse(status, ORDER_OK), FakeResponse(200, ORDER_OK)]})
    with pytest.raises(OrderUnknown):
        order(client)
    assert session.count(*POST) == 1


# ---------------------------------------------------------------------- order stop bersyarat (Algo Order)
def test_daftar_stop_terbuka_memakai_open_algo_orders():
    rows = [{"clientAlgoId": "nq-abc-1-s", "algoId": 1}, {"clientAlgoId": "punya-orang", "algoId": 2}, 5, {}]
    client, session = make({OPEN_ALGO: [FakeResponse(200, rows)]})
    assert client.open_stop_ids("BTCUSDT") == ["nq-abc-1-s", "punya-orang", "", ""]
    assert session.paths() == ["/fapi/v1/time", "/fapi/v1/openAlgoOrders"]
    query = query_of(session)
    assert query["symbol"] == "BTCUSDT" and "signature" in query
    assert session.calls[-1][2] == {"X-MBX-APIKEY": KEY}


@pytest.mark.parametrize("payload", [{"total": 0}, None])
def test_daftar_stop_terbuka_bukan_daftar_adalah_error(payload):
    client, _ = make({OPEN_ALGO: [FakeResponse(200, payload, text="x")]})
    with pytest.raises(DataSourceError):
        client.open_stop_ids("BTCUSDT")


def test_daftar_stop_terbuka_dibaca_ulang_saat_gangguan():
    sleeps: list[float] = []
    client, session = make({OPEN_ALGO: [error(503, text="sibuk"), FakeResponse(200, [])]}, sleeps=sleeps)
    assert client.open_stop_ids("BTCUSDT") == []
    assert session.count(*OPEN_ALGO) == 2 and sleeps == [0.5]


@pytest.mark.parametrize(("side", "trigger"), [("SELL", "94.9"), ("BUY", "105.1")])
def test_pasang_stop_parameter_persis_dan_bertanda_tangan(side, trigger):
    client, session = make({ALGO_POST: [FakeResponse(200, {**STOP_OK, "side": side, "triggerPrice": trigger})]})
    result = stop(client, side=side, trigger=trigger)
    method, url, headers = session.calls[-1]
    assert method == "POST" and urlsplit(url).path == "/fapi/v1/algoOrder"
    assert headers == {"X-MBX-APIKEY": KEY}
    pairs = parse_qsl(urlsplit(url).query)
    assert [name for name, _ in pairs] == [
        "algoType",
        "symbol",
        "side",
        "type",
        "triggerPrice",
        "closePosition",
        "workingType",
        "clientAlgoId",
        "recvWindow",
        "timestamp",
        "signature",
    ]
    values = dict(pairs)
    assert values == {
        "algoType": "CONDITIONAL",
        "symbol": "BTCUSDT",
        "side": side,
        "type": "STOP_MARKET",
        "triggerPrice": trigger,
        "closePosition": "true",
        "workingType": "CONTRACT_PRICE",
        "clientAlgoId": "nq-abc-1-s",
        "recvWindow": "5000",
        "timestamp": values["timestamp"],
        "signature": values["signature"],
    }
    for absent in ("quantity", "reduceOnly", "positionSide", "price", "priceProtect"):
        assert absent not in values
    unsigned, _, signature = urlsplit(url).query.rpartition("&signature=")
    assert signature == sign(unsigned, SECRET)
    assert session.redirects[-1] is False
    assert result == StopResult("nq-abc-1-s", 5001, "NEW", Decimal(trigger), "", 0.0, 1_798_243_200_400, side)


@pytest.mark.parametrize(("side", "trigger"), [("SELL", "110.5"), ("BUY", "89.5")])
def test_pasang_take_profit_parameter_persis_dan_bertanda_tangan(side, trigger):
    reply = {**STOP_OK, "orderType": "TAKE_PROFIT_MARKET", "side": side, "triggerPrice": trigger}
    client, session = make({ALGO_POST: [FakeResponse(200, {**reply, "clientAlgoId": "nq-abc-1-t"})]})
    result = client.place_take_profit(symbol="BTCUSDT", side=side, trigger_price=trigger, client_id="nq-abc-1-t")
    method, url, headers = session.calls[-1]
    assert method == "POST" and urlsplit(url).path == "/fapi/v1/algoOrder"
    assert headers == {"X-MBX-APIKEY": KEY}
    pairs = parse_qsl(urlsplit(url).query)
    values = dict(pairs)
    assert [name for name, _ in pairs][:8] == [
        "algoType",
        "symbol",
        "side",
        "type",
        "triggerPrice",
        "closePosition",
        "workingType",
        "clientAlgoId",
    ]
    assert values["type"] == "TAKE_PROFIT_MARKET" and values["closePosition"] == "true"
    assert values["workingType"] == "CONTRACT_PRICE" and values["triggerPrice"] == trigger
    assert values["side"] == side and values["clientAlgoId"] == "nq-abc-1-t"
    for absent in ("quantity", "reduceOnly", "positionSide", "price", "priceProtect"):
        assert absent not in values
    unsigned, _, signature = urlsplit(url).query.rpartition("&signature=")
    assert signature == sign(unsigned, SECRET)
    assert session.redirects[-1] is False
    assert result == StopResult("nq-abc-1-t", 5001, "NEW", Decimal(trigger), "", 0.0, 1_798_243_200_400, side)


def test_pasang_take_profit_bernasib_tidak_jelas_tidak_dikirim_ulang_dan_tolakan_membawa_kode():
    sleeps: list[float] = []
    client, session = make({ALGO_POST: [error(502, text="Bad Gateway"), FakeResponse(200, STOP_OK)]}, sleeps=sleeps)
    with pytest.raises(OrderUnknown):
        client.place_take_profit(symbol="BTCUSDT", side="SELL", trigger_price="110", client_id="nq-abc-1-t")
    assert session.count(*ALGO_POST) == 1 and sleeps == []
    client, session = make({ALGO_POST: [error(400, -2021, "Order would immediately trigger.")]})
    with pytest.raises(OrderRejected) as info:
        client.place_take_profit(symbol="BTCUSDT", side="SELL", trigger_price="110", client_id="nq-abc-1-t")
    assert info.value.code == -2021
    with pytest.raises(ValueError):
        client.place_take_profit(symbol="BTCUSDT", side="LONG", trigger_price="110", client_id="nq-abc-1-t")


@pytest.mark.parametrize("side", ["LONG", "sell", "", "SHORT"])
def test_pasang_stop_dengan_sisi_tidak_dikenal_ditolak_sebelum_dikirim(side):
    client, session = make({ALGO_POST: [FakeResponse(200, STOP_OK)]})
    with pytest.raises(ValueError):
        stop(client, side=side)
    assert session.calls == []


@pytest.mark.parametrize(
    "response",
    [
        ConnectionError("putus"),
        TimeoutError("lama"),
        error(502, text="Bad Gateway"),
        error(504, text="<html>Gateway Timeout</html>"),
        error(503, -1001, "Internal error; unable to process your request. Please try again."),
        error(500, text="<html>500</html>"),
        error(400, -1007, "Timeout waiting for response from backend server."),
        error(408, text="Request Timeout"),
        FakeResponse(200, None, text="<html>rusak</html>"),
        FakeResponse(201, STOP_OK),
    ],
    ids=["jaringan", "timeout", "502", "504", "503_internal", "500", "1007", "408", "200_rusak", "201"],
)
def test_pasang_stop_bernasib_tidak_jelas_tidak_dikirim_ulang(response):
    sleeps: list[float] = []
    client, session = make({ALGO_POST: [response, FakeResponse(200, STOP_OK)]}, sleeps=sleeps)
    with pytest.raises(OrderUnknown):
        stop(client)
    assert session.count(*ALGO_POST) == 1 and sleeps == []


@pytest.mark.parametrize(
    "failure",
    [error(503, msg="Service Unavailable."), error(400, -1008, "Server is currently overloaded")],
    ids=["503_service_unavailable", "1008"],
)
def test_pasang_stop_yang_pasti_gagal_dicoba_lagi(failure):
    sleeps: list[float] = []
    client, session = make({ALGO_POST: [failure, FakeResponse(200, STOP_OK)]}, sleeps=sleeps)
    assert stop(client).status == "NEW"
    assert session.count(*ALGO_POST) == 2 and sleeps == [0.5]


@pytest.mark.parametrize(
    ("status", "code"),
    [(400, -2021), (400, -4142), (400, -4045), (400, -1111), (429, -1015)],
)
def test_pasang_stop_ditolak_membawa_kode_dan_status(status, code):
    client, session = make({ALGO_POST: [error(status, code, "ditolak"), FakeResponse(200, STOP_OK)]})
    with pytest.raises(OrderRejected) as info:
        stop(client)
    assert info.value.code == code and info.value.status == status
    assert session.count(*ALGO_POST) == 1


def test_pasang_stop_1021_menyamakan_jam_lalu_mengulang_sekali():
    client, session = make({ALGO_POST: [error(400, -1021, "Timestamp outside recvWindow"), FakeResponse(200, STOP_OK)]})
    assert stop(client).status == "NEW"
    assert session.count(*ALGO_POST) == 2 and session.count("GET", "/fapi/v1/time") == 2


@pytest.mark.parametrize(
    "payload",
    [
        {k: v for k, v in STOP_OK.items() if k != "clientAlgoId"},
        {k: v for k, v in STOP_OK.items() if k != "algoStatus"},
        [STOP_OK],
        {**STOP_OK, "triggerPrice": "abc"},
        {**STOP_OK, "triggerPrice": "NaN"},
        {**STOP_OK, "actualPrice": "x"},
        {**STOP_OK, "actualPrice": "Infinity"},
    ],
    ids=["tanpa_client_id", "tanpa_status", "daftar", "pemicu_bukan_angka", "pemicu_nan", "harga_isi_rusak", "inf"],
)
def test_jawaban_stop_cacat_adalah_error_data(payload):
    client, _ = make({ALGO_GET: [FakeResponse(200, payload)]})
    with pytest.raises(DataSourceError):
        client.find_stop(client_id="nq-abc-1-s")


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"algoId": "5001"}, {"algo_id": None}),
        ({"algoId": True}, {"algo_id": None}),
        ({"updateTime": "1"}, {"time_ms": None}),
        ({"updateTime": False}, {"time_ms": None}),
        ({"side": None}, {"side": ""}),
        ({"side": "BUY"}, {"side": "BUY"}),
        ({"triggerPrice": None}, {"trigger_price": Decimal(0)}),
        ({"triggerPrice": ""}, {"trigger_price": Decimal(0)}),
        ({"actualPrice": None, "actualOrderId": None}, {"actual_price": 0.0, "actual_order_id": ""}),
        ({"actualPrice": "", "actualOrderId": 778899}, {"actual_price": 0.0, "actual_order_id": "778899"}),
        (
            {"algoStatus": "FINISHED", "actualPrice": "94.85", "actualOrderId": "123"},
            {"status": "FINISHED", "actual_price": 94.85, "actual_order_id": "123"},
        ),
    ],
)
def test_jawaban_stop_dengan_kolom_kosong_atau_aneh(changes, expected):
    client, _ = make({ALGO_GET: [FakeResponse(200, {**STOP_OK, **changes})]})
    found = client.find_stop(client_id="nq-abc-1-s")
    for name, value in expected.items():
        assert getattr(found, name) == value


def test_cari_stop_parameter_tanpa_symbol():
    client, session = make({ALGO_GET: [FakeResponse(200, STOP_OK)]})
    found = client.find_stop(client_id="nq-abc-1-s")
    assert found.client_id == "nq-abc-1-s" and found.status == "NEW" and found.trigger_price == Decimal("94.9")
    query = query_of(session)
    assert query["clientAlgoId"] == "nq-abc-1-s" and "symbol" not in query and "signature" in query


def test_cari_stop_tidak_dikenal_menjadi_none():
    client, _ = make({ALGO_GET: [error(400, -2013, "Order does not exist.")]})
    assert client.find_stop(client_id="nq-abc-1-s") is None


@pytest.mark.parametrize("response", [error(400, -1102, "Mandatory parameter"), error(400, -2011, "Unknown")])
def test_cari_stop_error_lain_tetap_dilempar(response):
    client, _ = make({ALGO_GET: [response]})
    with pytest.raises(BinanceRequestError) as info:
        client.find_stop(client_id="nq-abc-1-s")
    assert not isinstance(info.value, OrderRejected)


def test_cari_stop_dicoba_ulang_saat_gangguan_jaringan():
    sleeps: list[float] = []
    client, session = make({ALGO_GET: [ConnectionError("putus"), FakeResponse(200, STOP_OK)]}, sleeps=sleeps)
    assert client.find_stop(client_id="nq-abc-1-s").status == "NEW"
    assert session.count(*ALGO_GET) == 2 and sleeps == [0.5]


def test_cari_stop_yang_selalu_gagal_menjadi_error_data_bukan_none():
    client, _ = make({ALGO_GET: [ConnectionError("putus")]}, max_retries=1)
    with pytest.raises(DataSourceError):
        client.find_stop(client_id="nq-abc-1-s")


@pytest.mark.parametrize("code", ["200", 200])
def test_batal_stop_parameter_dan_jawaban_sah(code):
    client, session = make({ALGO_DELETE: [FakeResponse(200, {**CANCEL_OK, "code": code})]})
    assert client.cancel_stop(client_id="nq-abc-1-s") is None
    method, url, headers = session.calls[-1]
    assert method == "DELETE" and urlsplit(url).path == "/fapi/v1/algoOrder"
    assert headers == {"X-MBX-APIKEY": KEY}
    query = query_of(session)
    assert query["clientAlgoId"] == "nq-abc-1-s" and "symbol" not in query
    unsigned, _, signature = urlsplit(url).query.rpartition("&signature=")
    assert signature == sign(unsigned, SECRET)


@pytest.mark.parametrize(
    "payload",
    [
        {**CANCEL_OK, "code": "400"},
        {**CANCEL_OK, "code": 0},
        {k: v for k, v in CANCEL_OK.items() if k != "code"},
        [CANCEL_OK],
        {},
    ],
    ids=["400", "nol", "tanpa_kode", "daftar", "kosong"],
)
def test_batal_stop_dengan_kode_bukan_200_tidak_jelas(payload):
    client, session = make({ALGO_DELETE: [FakeResponse(200, payload)]})
    with pytest.raises(OrderUnknown):
        client.cancel_stop(client_id="nq-abc-1-s")
    assert session.count(*ALGO_DELETE) == 1


@pytest.mark.parametrize(
    "response",
    [ConnectionError("putus"), error(502, text="Bad Gateway"), FakeResponse(200, None, text="rusak")],
    ids=["jaringan", "502", "200_rusak"],
)
def test_batal_stop_bernasib_tidak_jelas_tidak_dikirim_ulang(response):
    sleeps: list[float] = []
    client, session = make({ALGO_DELETE: [response, FakeResponse(200, CANCEL_OK)]}, sleeps=sleeps)
    with pytest.raises(OrderUnknown):
        client.cancel_stop(client_id="nq-abc-1-s")
    assert session.count(*ALGO_DELETE) == 1 and sleeps == []


def test_batal_stop_ditolak_membawa_kode():
    client, session = make({ALGO_DELETE: [error(400, -2011, "Unknown order sent.")]})
    with pytest.raises(OrderRejected) as info:
        client.cancel_stop(client_id="nq-abc-1-s")
    assert info.value.code == -2011 and session.count(*ALGO_DELETE) == 1


def test_permintaan_stop_tidak_membocorkan_kunci_di_pesan_error():
    client, session = make({ALGO_POST: [error(400, -2021, f"Order would immediately trigger {KEY}")]})
    with pytest.raises(OrderRejected) as info:
        stop(client)
    for part in _secret_parts(session):
        assert part not in str(info.value)
