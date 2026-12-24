import pandas as pd

from numora_quant._quant_core_calculation._1_data_n_research.analytics import seasonality as sn
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper import chart_loader as cl

from .test_chart_loader import _klines, _write, offline  # noqa: F401


def _days(start, periods):
    t = pd.date_range(start, periods=periods, freq="D", tz="UTC")
    return pd.DataFrame({"datetime": t, "open": 100.0, "high": 102.0, "low": 98.0, "close": [101.0 if i % 2 == 0 else 99.0 for i in range(periods)]})


def test_returns_weekday_and_periods():
    d = sn.daily_returns(_days("2024-01-01", 45))          # 1 Jan 2024 = Senin
    assert d.weekday.iloc[0] == 0 and round(d.ret.iloc[0], 6) == 1.0
    m = sn.period_returns(d, "month")
    assert m.full.tolist() == [True, False]
    assert round(m.ret.iloc[0], 6) == 1.0                  # open 1 Jan 100, close 31 Jan 101
    assert sn.period_returns(d, "year").full.tolist() == [False]


def test_streak_and_pvalue():
    assert sn.longest_streak([1, 1, -1, 1, 1, 1], True) == 3
    assert sn.longest_streak([1, -1, -1, 0], False) == 3
    assert round(sn.binom_p(7, 7, 0.5), 6) == round(2 / 128, 6)
    assert sn.binom_p(5, 10, 0.5) == 1.0


def test_history_merges_1d_and_1m_without_running_day(tmp_path, offline):
    _write(tmp_path, "1d", "2019-09-01", _klines("2019-09-09", 2, "1D", price=200.0))
    _write(tmp_path, "1m", "2019-09-11", _klines("2019-09-11", 1440, "1min"))
    _write(tmp_path, "1m", "2019-09-12", _klines("2019-09-12", 10, "1min"))   # hari tidak utuh
    h = cl.load_daily_history(tmp_path)
    assert [t.day for t in h.datetime] == [9, 10, 11]
    assert h.close.tolist() == [200.0, 200.0, 100.0]
