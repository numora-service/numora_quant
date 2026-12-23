import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io import binance_api
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper import chart_loader as cl


def _klines(start, periods, freq, price=100.0):
    t = pd.date_range(start, periods=periods, freq=freq, tz="UTC")
    return pd.DataFrame({
        "datetime": t, "open": price, "high": price + 1, "low": price - 1, "close": price,
        "volume": 10.0, "close_time": 0, "quote_asset_volume": 1.0, "number_of_trades": 1,
        "taker_buy_base_asset_volume": 5.0, "taker_buy_quote_asset_volume": 1.0, "ignore": 0, "symbol": "BTCUSDT", "timeframe": "1m",
    })


def _write(root, tf, name, df):
    folder = root / "BTCUSDT" / "futures" / tf
    folder.mkdir(parents=True, exist_ok=True)
    df.to_parquet(folder / f"{name}.parquet", index=False)


@pytest.fixture
def offline(monkeypatch):
    def fail(*a, **k):
        raise ConnectionError("offline")
    monkeypatch.setattr(binance_api.BinanceAPI, "fetch_klines", fail)


def test_month_uses_1d_without_reading_1m(tmp_path, offline):
    _write(tmp_path, "1d", "2025-03-01", _klines("2025-03-01", 31, "1D"))
    df = cl.load_month_daily(tmp_path, "2025-03-15")
    assert len(df) == 31
    assert str(df.datetime.iloc[0]) == "2025-03-01 08:00:00+08:00"


def test_month_falls_back_to_local_1m(tmp_path, offline):
    _write(tmp_path, "1m", "2025-04-01", _klines("2025-04-01", 2880, "1min"))
    df = cl.load_month_daily(tmp_path, "2025-04-01")
    assert len(df) == 2 and df.volume.iloc[0] == 14400


def test_month_fills_empty_days_from_1m(tmp_path, offline):
    daily = _klines("2025-07-01", 31, "1D", price=200.0).drop([1])
    _write(tmp_path, "1d", "2025-07-01", daily)
    _write(tmp_path, "1m", "2025-07-02", _klines("2025-07-02", 1440, "1min"))
    df = cl.load_month_daily(tmp_path, "2025-07-01")
    assert len(df) == 31 and df.close.iloc[1] == 100.0 and df.close.iloc[0] == 200.0


def test_day_loads_only_that_day(tmp_path, offline):
    _write(tmp_path, "1m", "2025-05-01", _klines("2025-05-01", 1440, "1min"))
    _write(tmp_path, "1m", "2025-05-02", _klines("2025-05-02", 1440, "1min"))
    df = cl.load_day_1m(tmp_path, pd.Timestamp("2025-05-02 08:00", tz="Asia/Makassar"))
    assert len(df) == 1440 and df.datetime.min().day == 2
    assert "delta" in df.columns


def test_incomplete_day_is_downloaded_and_saved(tmp_path, monkeypatch):
    _write(tmp_path, "1m", "2025-06-01", _klines("2025-06-01", 1, "1min"))
    monkeypatch.setattr(binance_api.BinanceAPI, "fetch_klines",
                        lambda *a, **k: _klines("2025-06-01", 1440, "1min"))
    day = pd.Timestamp("2025-06-01", tz="UTC")
    assert len(cl.load_day_1m(tmp_path, day)) == 1440
    assert (tmp_path / "BTCUSDT" / "futures" / "1m" / "2025.parquet").exists()


def test_api_frame_keeps_number_of_trades():
    row = [1735689600000, "1", "2", "0.5", "1.5", "10", 1735775999999, "15", 7, "4", "6", "0"]
    df = binance_api.BinanceAPI._to_frame([row], symbol="BTCUSDT", timeframe="1d")
    assert df.number_of_trades.iloc[0] == 7


@pytest.mark.parametrize("derivative,url", [
    ("futures", "https://fapi.binance.com/fapi/v1/klines"),
    ("spot", "https://api.binance.com/api/v3/klines"),
    ("coinm", "https://dapi.binance.com/dapi/v1/klines"),
])
def test_binance_url(derivative, url):
    seen = []

    class Session:
        def get(self, u, **kwargs):
            seen.append(u)

            class Response:
                status_code = 200

                def json(self):
                    return []
            return Response()

    src = binance_api.BinanceAPI(session=Session(), sleep_between=0)
    src.fetch_klines("BTCUSDT", "1d", pd.Timestamp("2025-01-01"), pd.Timestamp("2025-01-02"), derivative=derivative)
    assert seen[0] == url
