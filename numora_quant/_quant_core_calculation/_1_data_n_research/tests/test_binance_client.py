"""Tes client REST Binance. Semua lewat sesi tiruan; tidak ada permintaan jaringan."""

from __future__ import annotations

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.base import (
    DataSourceError,
    RateLimitError,
    SymbolNotFoundError,
)
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_client import (
    BinanceRequestError,
    BinanceRestClient,
    IPBannedError,
    RegionBlockedError,
)
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_endpoints import (
    FUTURES,
    SPOT,
    get_market,
)

from ._binance_fakes import MINUTE, T0, FakeResponse, FakeSession, KlineServer, klines


def _client(session, market="futures", **kwargs):
    sleeps: list[float] = []
    kwargs.setdefault("now", lambda: 30.0)
    client = BinanceRestClient(market, session=session, sleep=sleeps.append, **kwargs)
    return client, sleeps


@pytest.mark.parametrize(
    ("market", "url"),
    [
        ("futures", "https://fapi.binance.com/fapi/v1/klines"),
        ("usdm", "https://fapi.binance.com/fapi/v1/klines"),
        ("futures_testnet", "https://demo-fapi.binance.com/fapi/v1/klines"),
        ("spot", "https://api.binance.com/api/v3/klines"),
        ("spot_data", "https://data-api.binance.vision/api/v3/klines"),
        ("spot_testnet", "https://testnet.binance.vision/api/v3/klines"),
    ],
)
def test_klines_memakai_alamat_resmi_per_pasar(market, url):
    session = FakeSession([FakeResponse(200, klines(T0, 2))])
    client, _ = _client(session, market)
    rows = client.klines("btcusdt", "1m", start_ms=T0, end_ms=T0 + MINUTE, limit=2)
    assert len(rows) == 2
    assert session.calls[0][0] == url
    assert session.calls[0][1] == {
        "symbol": "BTCUSDT",
        "interval": "1m",
        "limit": 2,
        "startTime": T0,
        "endTime": T0 + MINUTE,
    }


def test_get_market_testnet_dan_nama_tidak_dikenal():
    assert get_market("futures", testnet=True).rest_base == "https://demo-fapi.binance.com"
    assert get_market("spot", testnet=True).is_testnet
    with pytest.raises(ValueError, match="tidak dikenal"):
        get_market("hyperliquid")


@pytest.mark.parametrize(
    ("limit", "weight"), [(1, 1), (99, 1), (100, 2), (499, 2), (500, 5), (1000, 5), (1001, 10), (1500, 10)]
)
def test_bobot_klines_futures_mengikuti_limit(limit, weight):
    assert FUTURES.klines_weight(limit) == weight
    assert SPOT.klines_weight(limit) == 2


def test_limit_dan_interval_divalidasi():
    client, _ = _client(FakeSession())
    with pytest.raises(ValueError, match="limit"):
        client.klines("BTCUSDT", "1m", limit=1501)
    with pytest.raises(ValueError, match="Interval"):
        client.klines("BTCUSDT", "7m")
    spot, _ = _client(FakeSession(), "spot")
    with pytest.raises(ValueError, match="limit"):
        spot.klines("BTCUSDT", "1m", limit=1001)


def test_header_bobot_terpakai_dicatat():
    session = FakeSession([FakeResponse(200, [], headers={"X-MBX-USED-WEIGHT-1M": "37"})])
    client, _ = _client(session)
    client.klines("BTCUSDT", "1m")
    assert client.used_weight == 37


def test_menunggu_menit_berikutnya_saat_bobot_mendekati_batas():
    session = FakeSession(
        [
            FakeResponse(200, [], headers={"x-mbx-used-weight-1m": "1918"}),
            FakeResponse(200, [], headers={"x-mbx-used-weight-1m": "5"}),
        ]
    )
    client, sleeps = _client(session, now=lambda: 45.0)  # detik ke-45 dalam menit berjalan
    client.klines("BTCUSDT", "1m")  # 1918 + 5 > 2400 * 0.8
    assert sleeps == []
    client.klines("BTCUSDT", "1m")
    assert sleeps == [pytest.approx(15.5)]
    assert client.used_weight == 5


def test_429_menunggu_sesuai_retry_after_lalu_berhasil():
    session = FakeSession(
        [
            FakeResponse(429, {"code": -1003, "msg": "Too many requests"}, headers={"Retry-After": "7"}),
            FakeResponse(200, klines(T0, 1)),
        ]
    )
    client, sleeps = _client(session)
    assert len(client.klines("BTCUSDT", "1m")) == 1
    assert sleeps == [7.0]
    assert client.request_count == 2


def test_429_tanpa_retry_after_mundur_bertahap_lalu_menyerah():
    session = FakeSession([FakeResponse(429, {"code": -1003, "msg": "x"}) for _ in range(4)])
    client, sleeps = _client(session, max_retries=3, backoff_base=0.5)
    with pytest.raises(RateLimitError):
        client.klines("BTCUSDT", "1m")
    assert sleeps == [0.5, 1.0, 2.0]
    assert len(session.calls) == 4


def test_backoff_dibatasi_backoff_max():
    session = FakeSession([FakeResponse(503, text="Service Unavailable.") for _ in range(6)])
    client, sleeps = _client(session, max_retries=5, backoff_base=1.0, backoff_max=4.0)
    with pytest.raises(DataSourceError):
        client.ping()
    assert sleeps == [1.0, 2.0, 4.0, 4.0, 4.0]


def test_418_berhenti_tanpa_mencoba_lagi():
    session = FakeSession([FakeResponse(418, {"code": -1003, "msg": "banned"}, headers={"Retry-After": "120"})])
    client, sleeps = _client(session)
    with pytest.raises(IPBannedError) as err:
        client.klines("BTCUSDT", "1m")
    assert err.value.retry_after == 120.0
    assert sleeps == []
    assert len(session.calls) == 1


def test_451_lokasi_dibatasi_berhenti_dengan_pesan_jelas():
    session = FakeSession([FakeResponse(451, {"code": 0, "msg": "restricted location"}, text="restricted location")])
    client, sleeps = _client(session)
    with pytest.raises(RegionBlockedError, match="451"):
        client.server_time()
    assert sleeps == []


def test_403_waf_tidak_dicoba_lagi():
    session = FakeSession([FakeResponse(403, text="forbidden")])
    client, sleeps = _client(session)
    with pytest.raises(DataSourceError, match="403"):
        client.ping()
    assert len(session.calls) == 1 and sleeps == []


def test_gangguan_jaringan_dan_5xx_dicoba_lagi():
    session = FakeSession(
        [ConnectionError("putus"), FakeResponse(502, text="bad gateway"), FakeResponse(200, {"serverTime": 123})]
    )
    client, sleeps = _client(session, backoff_base=0.5)
    assert client.server_time() == 123
    assert sleeps == [0.5, 1.0]


def test_simbol_salah_menjadi_symbol_not_found():
    session = FakeSession([FakeResponse(400, {"code": -1121, "msg": "Invalid symbol."})])
    client, _ = _client(session)
    with pytest.raises(SymbolNotFoundError):
        client.klines("XXXUSDT", "1m")


def test_error_4xx_lain_membawa_kode_binance():
    session = FakeSession([FakeResponse(400, {"code": -1120, "msg": "Invalid interval."})])
    client, _ = _client(session)
    with pytest.raises(BinanceRequestError) as err:
        client.get("klines", {"symbol": "BTCUSDT"})
    assert err.value.code == -1120 and err.value.status == 400


def test_exchange_info_memperbarui_batas_bobot():
    info = {"rateLimits": [{"rateLimitType": "REQUEST_WEIGHT", "interval": "MINUTE", "intervalNum": 1, "limit": 1200}]}
    client, _ = _client(FakeSession([FakeResponse(200, info)]))
    assert client.weight_limit == 2400
    client.exchange_info()
    assert client.weight_limit == 1200


def test_iter_klines_paginasi_tanpa_dobel_dan_tanpa_bolong():
    server = KlineServer(klines(T0, 2500))
    client, _ = _client(FakeSession(handler=server))
    pages = list(client.iter_klines("BTCUSDT", "1m", T0, T0 + 2499 * MINUTE))
    opened = [r[0] for page in pages for r in page]
    assert [len(p) for p in pages] == [1000, 1000, 500]
    assert opened == [T0 + i * MINUTE for i in range(2500)]
    assert [r["startTime"] for r in server.requests] == [T0, T0 + 1000 * MINUTE, T0 + 2000 * MINUTE]


def test_iter_klines_berhenti_saat_halaman_penuh_terakhir_diikuti_kosong():
    server = KlineServer(klines(T0, 1000))
    client, _ = _client(FakeSession(handler=server))
    pages = list(client.iter_klines("BTCUSDT", "1m", T0, T0 + 5000 * MINUTE))
    assert [len(p) for p in pages] == [1000]
    assert len(server.requests) == 2


def test_iter_klines_rentang_kosong_tidak_mengirim_permintaan():
    session = FakeSession()
    client, _ = _client(session)
    assert list(client.iter_klines("BTCUSDT", "1m", T0 + MINUTE, T0)) == []
    assert session.calls == []


def test_kesalahan_program_tidak_ditelan_sebagai_gangguan_jaringan():
    client, sleeps = _client(FakeSession([TypeError("bug")]))
    with pytest.raises(TypeError):
        client.ping()
    assert sleeps == []
