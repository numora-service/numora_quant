"""Hitungan tangan dan arsip sintetis untuk Portofolio. Tracker proyek hanya dibaca untuk keadaan kosong."""

import json

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._2_strategy.strategies import STRATEGY_REGISTRY
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import archive
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import portfolio as pf
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import strategy_view as stv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.checklist import VERDICT_NO, VERDICT_OK
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.engine import TRADE_COLUMNS
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.portfolio_view import portfolio_view

from ._helpers import DAY, HOUR, T0

NAMES = ["donchian_breakout", "tsmom"]


def sample():
    """Dua deret tegak lurus selama 30 hari; sesudah itu -10%, +5% masing-masing."""
    dates = pd.date_range("2024-01-01", periods=32, tz="UTC")
    return pd.DataFrame(
        {
            "a": [0.01, -0.01, 0, 0, 0, 0] * 5 + [-0.10, 0.05],
            "b": [0, 0, 0.02, -0.02, 0, 0] * 5 + [-0.10, 0.05],
        },
        index=dates,
    )


@pytest.mark.parametrize("method,weight,share", [("equal", 0.5, 0.2), ("hrp", 0.8, 0.8), ("minimum", 0.8, 0.8)])
def test_two_manual(method, weight, share):
    """Kovarians sebanding diag(1,4). Kedua metode berbasis risiko memberi 4/(1+4) pada a."""
    out = pf.calculate(sample(), method)
    np.testing.assert_allclose(out.weights, [weight, 1 - weight])
    np.testing.assert_allclose(out.contributions, [share, 1 - share])
    np.testing.assert_allclose(out.daily, [-0.10, 0.05])
    assert out.annual_volatility == pytest.approx(0.15 * np.sqrt(365 / 2))
    assert out.drawdown == pytest.approx(0.10)
    assert any("kurang dari 30" in msg for msg in out.warnings)


def test_correlated_manual():
    """Matriks [[1, 0.5], [0.5, 4.25]]: minimum (4.25-0.5)/(1+4.25-1), beda dari HRP."""
    frame = sample()
    frame["b"] += 0.5 * frame["a"]
    assert pf.calculate(frame, "minimum").weights["a"] == pytest.approx(15 / 17)
    assert pf.calculate(frame, "hrp").weights["a"] == pytest.approx(17 / 21)


def test_three_manual():
    """Kelompok a,b punya bobot internal 2:1 dan varians 10/9, aset c varians 1."""
    frame = sample()
    frame["b"] = frame["a"] + frame["b"] / 2
    frame["c"] = [0, 0, 0, 0, 0.01, -0.01] * 5 + [0, 0]
    np.testing.assert_allclose(pf.calculate(frame, "hrp").weights, np.array([6, 3, 10]) / 19)
    np.testing.assert_allclose(pf.calculate(frame, "minimum").weights, [0.5, 0, 0.5], atol=1e-6)


def test_minimum_never_shorts():
    frame = sample()
    frame["b"] += 2 * frame["a"]
    np.testing.assert_allclose(pf.calculate(frame, "minimum").weights, [1, 0], atol=1e-7)


@pytest.mark.parametrize("method", pf.METHODS)
def test_no_lookahead(method):
    frame = sample()
    first = pf.calculate(frame, method)
    frame.iloc[-1, 0] = 0.98
    after = pf.calculate(frame, method)
    pd.testing.assert_series_equal(first.weights, after.weights)
    pd.testing.assert_series_equal(first.contributions, after.contributions)
    pd.testing.assert_series_equal(first.daily.iloc[:-1], after.daily.iloc[:-1])
    assert after.daily.iloc[-1] != first.daily.iloc[-1]


def test_date_intersection():
    frame = sample()
    frame.iloc[0, 0] = np.nan
    frame.iloc[15, 1] = np.nan
    expected = frame.dropna()
    frame.index = frame.index.tz_convert("Asia/Makassar")
    pd.testing.assert_frame_equal(pf.align_returns(frame.iloc[::-1]), expected, check_freq=False)
    with pytest.raises(pf.PortfolioError, match="terlalu pendek"):
        pf.calculate(frame)


def test_invalid_inputs():
    frame = sample()
    with pytest.raises(pf.PortfolioError, match="dua strategi"):
        pf.calculate(frame[["a"]])
    with pytest.raises(pf.PortfolioError, match="unik"):
        pf.calculate(frame[["a", "a"]])
    with pytest.raises(pf.PortfolioError, match="tanggal"):
        pf.calculate(pd.concat([frame, frame]))
    with pytest.raises(pf.PortfolioError, match="Metode"):
        pf.calculate(frame, "best")
    for bad in (np.inf, -1.0):
        frame.iloc[0, 0] = bad
        with pytest.raises(pf.PortfolioError, match="Return"):
            pf.calculate(frame)


def test_singular_and_flat():
    frame = sample()
    frame["b"] = frame["a"]
    out = pf.calculate(frame, "hrp")
    assert any("singular" in text for text in out.warnings)
    assert any("Korelasi" in text for text in out.warnings)
    np.testing.assert_allclose(out.weights, [0.5, 0.5])
    with pytest.raises(pf.PortfolioError, match="singular"):
        pf.calculate(frame, "minimum")
    frame["b"] = -frame["a"]
    assert pf.calculate(frame).contributions.isna().all()
    frame["b"] = 0.0
    with pytest.raises(pf.PortfolioError, match="tanpa variasi"):
        pf.calculate(frame, "hrp")


def make_records(root):
    """Dua arsip harian yang diketahui bobotnya tanpa menguji strategi apa pun."""
    records = []
    for i, name in enumerate(NAMES):
        daily = sample().iloc[:, i].to_numpy()
        times = T0 + np.arange(len(daily)) * DAY + 23 * HOUR
        equity = 100 * np.cumprod(1 + daily)
        record = {
            "id": f"T{i + 1:06d}",
            "strategy": name,
            "kind": "backtest",
            "n_tests": 1,
            "touches_holdout": False,
            "initial_equity": 100.0,
            "n_trades": 32,
            "total_cost": 3.2,
            "verdict": VERDICT_OK,
            "data_start": "2024-01-01 00:00",
            "data_end": "2024-02-02 00:00",
            "metrics": {"final_equity": float(equity[-1]), "net_return_pct": float(equity[-1] - 100)},
        }
        trades = pd.DataFrame(0.0, columns=list(TRADE_COLUMNS), index=range(len(daily)))
        trades["signal_time"] = times - 2 * HOUR
        trades["entry_time"] = times - HOUR
        trades["exit_time"] = times
        trades["fees"] = 0.1
        trades["net_pnl"] = np.diff(np.r_[100.0, equity])
        trades["equity_before"] = np.r_[100.0, equity[:-1]]
        archive.save_run(root, record, trades, pd.DataFrame({"time_ms": times, "equity": equity}))
        records.append(record)
    return records


def catalog(records):
    return stv.build_catalog({n: STRATEGY_REGISTRY[n] for n in NAMES}, records)


@pytest.mark.parametrize("method", pf.METHODS)
def test_prepared_view(method, tmp_path):
    view = portfolio_view(catalog(make_records(tmp_path)), method, tmp_path)
    assert view["can_choose"] and view["available"] and not view["excluded"]
    assert view["summary"]["drawdown"] == "10,00%"
    assert view["summary"]["tests"] == "2"
    np.testing.assert_allclose(view["curve"]["index"], [100, 90, 94.5])
    assert view["curve"]["time"][0] == "2024-01-31 08:00"
    a, b = view["rows"]
    assert a["weight"] == ("50,00%" if method == "equal" else "80,00%")
    assert a["cost"] == "3,20" and a["trades"] == "32"
    if method != "equal":
        assert float(a["weight_opacity"]) > float(b["weight_opacity"])
    json.dumps(view, allow_nan=False)


@pytest.mark.parametrize(
    "overrides",
    [
        {"verdict": VERDICT_NO},
        {"touches_holdout": True},
        {"touches_holdout": None},
        {"data_end": "2026-05-02 00:00"},
        {},
        {"checklist": {"verdict": VERDICT_NO}},
    ],
)
def test_no_fallback_to_older_result(tmp_path, overrides):
    records = make_records(tmp_path)
    records.append({**records[0], "id": "T000003", **overrides})
    view = portfolio_view(catalog(records), runs_root=tmp_path)
    assert not view["available"] and not view["rows"] and not view["curve"]
    assert view["excluded"][0]["name"] == NAMES[0]
    assert view["excluded"][0]["reason"]


def test_mismatch_and_damage(tmp_path):
    records = make_records(tmp_path)
    records[0]["total_cost"] = 999
    (tmp_path / records[1]["id"] / archive.EQUITY_FILE).write_bytes(b"rusak")
    out = pf.select_candidates(catalog(records), tmp_path)
    assert not out.records and "tidak cocok" in out.excluded[0]["reason"]
    assert "tidak terbaca" in out.excluded[1]["reason"]


def test_tracker_snapshot_empty(monkeypatch):
    """Tracker asli sampai T000019, tanpa membuka arsip atau mengunci keputusan riset di masa depan."""
    records = stv.read_records()
    assert records[18]["id"] == "T000019"
    snapshot = stv.build_catalog(records=records[:19])
    monkeypatch.setattr(archive, "load_run", lambda *a, **k: pytest.fail("Tidak boleh membuka arsip"))
    assert not pf.select_candidates(snapshot).records
    view = portfolio_view(snapshot)
    assert not view["can_choose"] and not view["available"]
    assert "Belum ada strategi berputusan LAYAK" in view["message"]
    assert not view["rows"] and not view["summary"] and not view["curve"]
    assert len(view["excluded"]) == len(snapshot["entries"])
