"""Angka evaluasi: ringkasan, saringan, rincian, kurva, eksekusi, dan kesimpulan tertulis."""

import math

import numpy as np
import pytest
from scipy import stats as sps

from numora_quant._quant_core_calculation._5_evaluation import report
from numora_quant._quant_core_calculation._5_evaluation import trade_log as tl

from ._helpers import DAY, HOUR, T0, trade

NETS = [10.0, -5.0, -5.0, 20.0, -8.0, 0.0]


def trades(nets=NETS, **extra):
    rows = [tl.session_trade(trade(k * 30, net, r=net / 10.0, **extra), "BTCUSDT") for k, net in enumerate(nets)]
    return [row for row in rows if row is not None]


def test_summary_numbers_match_hand_calculation():
    s = report.summarize(trades(), 1000.0)
    assert (s["n_trades"], s["wins"], s["losses"], s["flat"]) == (6, 2, 3, 1)
    assert s["net_pnl"] == pytest.approx(12.0) and s["win_rate_pct"] == pytest.approx(100 * 2 / 6)
    assert (s["fees"], s["slippage_cost"], s["funding"]) == (6.0, 3.0, 0.0)
    assert s["total_cost"] == pytest.approx(9.0) and s["gross_pnl"] == pytest.approx(21.0)
    assert s["profit_factor"] == pytest.approx(30.0 / 18.0) and s["payoff"] == pytest.approx(15.0 / 6.0)
    assert s["expectancy"] == pytest.approx(2.0) and (s["best"], s["worst"]) == (20.0, -8.0)
    assert s["losing_streak"] == 2
    assert s["drawdown"] == pytest.approx(10.0)  # puncak 10 lalu turun ke 0
    assert s["drawdown_pct"] == pytest.approx(100 * 10.0 / 1010.0)
    assert s["return_pct"] == pytest.approx(1.2) and s["capital"] == 1000.0
    assert s["mean_r"] == pytest.approx(0.2) and s["r_count"] == 6
    assert s["hold_mean"] == pytest.approx(60.0) and s["hold_median"] == pytest.approx(60.0)
    assert s["cost_bps"] == pytest.approx(10_000 * 9.0 / (6 * 0.01 * 160_100.0))
    returns = np.asarray(NETS) / 100.0  # return_pct = 100 * net / 10.000
    expected = sps.ttest_1samp(returns, 0.0, alternative="greater")
    assert s["t_stat"] == pytest.approx(expected.statistic) and s["p_value"] == pytest.approx(expected.pvalue)
    assert s["test_basis"].startswith("return") and not s["enough"] and s["funding_known"]
    assert (s["first_ms"], s["last_ms"]) == (T0, T0 + 151 * HOUR)


def test_summary_without_capital_trades_or_losses_reports_none_not_a_made_up_number():
    empty = report.summarize([])
    assert empty["n_trades"] == 0 and empty["net_pnl"] == 0.0 and empty["drawdown"] == 0.0
    assert all(empty[key] is None for key in ("win_rate_pct", "profit_factor", "expectancy", "p_value", "t_stat"))
    only_wins = report.summarize(trades([5.0, 7.0]))
    assert only_wins["profit_factor"] is None and only_wins["avg_loss"] is None and only_wins["payoff"] is None
    assert only_wins["drawdown_pct"] is None and only_wins["return_pct"] is None and only_wins["capital"] is None
    assert report.summarize(trades([5.0]))["p_value"] is None
    assert report.summarize(trades(), 0.0)["return_pct"] is None


def test_the_test_uses_net_pnl_when_returns_are_unknown_and_funding_unknown_is_flagged():
    real = [{**row, "return_pct": None, "funding": None, "r_multiple": None} for row in trades()]
    s = report.summarize(real)
    expected = sps.ttest_1samp(NETS, 0.0, alternative="greater")
    assert s["p_value"] == pytest.approx(expected.pvalue) and s["test_basis"].startswith("hasil bersih")
    assert not s["funding_known"] and s["mean_r"] is None and s["r_count"] == 0
    assert s["enough"] is False and report.summarize(trades([1.0, -1.0] * 15))["enough"] is True


def test_days_start_at_eight_wita_and_hours_are_wita():
    assert report.day_name(T0) == "Senin" and report.day_name(T0 - 1) == "Minggu"
    assert report.wita_hour(T0) == 8 and report.wita_hour(T0 + 16 * HOUR) == 0
    assert report.day_text(T0) == "2026-11-02" and report.day_text(T0 - 1) == "2026-11-01"
    assert report.parse_day("2026-11-02") == T0 // DAY
    assert [report.parse_day(text) for text in ("", "kapan", "2026-13-40", "2026-11-2")] == [None] * 4


def test_select_filters_by_entry_day_side_and_symbol_and_sorts_by_exit():
    rows = trades()  # masuk tiap 30 jam: hari 0, 1, 2, 3, 5, 6
    rows[1] = {**rows[1], "side": "SHORT"}
    rows[2] = {**rows[2], "symbol": "ETHUSDT"}
    assert len(report.select(reversed(rows))) == 6
    assert [t["net_pnl"] for t in report.select(reversed(rows))] == NETS
    picked = report.select(rows, start="2026-11-03", end="2026-11-05")
    assert [t["net_pnl"] for t in picked] == [-5.0, -5.0, 20.0]
    assert [t["net_pnl"] for t in report.select(rows, side="SHORT")] == [-5.0]
    assert [t["symbol"] for t in report.select(rows, symbol="ETHUSDT")] == ["ETHUSDT"]
    assert len(report.select(rows, start="bukan tanggal")) == 6
    assert report.select(rows, start="2027-01-01") == []


def test_breakdowns_group_and_order_rows():
    rows = trades()
    days = report.breakdown(rows, "day")
    assert [row["label"] for row in days] == ["Senin", "Selasa", "Rabu", "Kamis", "Sabtu", "Minggu"]
    assert sum(row["n"] for row in days) == 6 and sum(row["share_pct"] for row in days) == pytest.approx(100.0)
    assert sum(row["net_pnl"] for row in days) == pytest.approx(12.0)
    hours = report.breakdown(rows, "hour")
    assert [row["label"] for row in hours] == ["02.00", "08.00", "14.00", "20.00"]  # 08.00 + kelipatan 30 jam
    side = report.breakdown(rows, "side")
    assert side == [
        {
            "label": "LONG",
            "n": 6,
            "share_pct": 100.0,
            "win_rate_pct": pytest.approx(100 * 2 / 6),
            "net_pnl": pytest.approx(12.0),
            "mean_pnl": pytest.approx(2.0),
            "cost": pytest.approx(9.0),
            "mean_r": pytest.approx(0.2),
        }
    ]
    assert [row["label"] for row in report.breakdown(rows, "exit")] == ["STOP"]
    assert [row["label"] for row in report.breakdown(rows, "month")] == ["2026-11"]
    assert report.breakdown([], "day") == []
    with pytest.raises(ValueError, match="tidak dikenal"):
        report.breakdown(rows, "bulan")


def test_r_distribution_counts_every_trade_once_and_is_empty_without_r():
    rows = trades([-25.0, -10.0, -5.0, 0.0, 5.0, 15.0, 25.0, 40.0])  # R = -2,5 -1 -0,5 0 0,5 1,5 2,5 4
    buckets = report.r_distribution(rows)
    assert [b["label"] for b in buckets] == list(report.R_LABELS)
    assert [b["n"] for b in buckets] == [1, 0, 2, 2, 1, 1, 1]  # -1R tepat masuk "-1R s.d. 0"
    assert sum(b["share_pct"] for b in buckets) == pytest.approx(100.0)
    assert sum(b["net_pnl"] for b in buckets) == pytest.approx(45.0)
    assert report.r_distribution([{**row, "r_multiple": None} for row in rows]) == []


def test_curve_starts_at_zero_and_drawdown_is_never_negative():
    points = report.curve(trades())
    assert points["pnl"] == pytest.approx([0.0, 10.0, 5.0, 0.0, 20.0, 12.0, 12.0])
    assert points["drawdown"] == pytest.approx([0.0, 0.0, 5.0, 10.0, 0.0, 8.0, 8.0])
    assert points["time_ms"][0] == T0 and points["time_ms"][1] == T0 + HOUR and len(points["time_ms"]) == 7
    assert report.curve([]) == {"time_ms": [], "pnl": [], "drawdown": []}


def test_exchange_orders_are_summarised_from_the_last_result_of_each_order():
    orders = [
        {"kind": "session"},
        {"kind": "intent", "client_id": "a", "event": "entry"},
        {"kind": "result", "client_id": "a", "event": "entry", "executed_qty": "0.005", "slip_bps": 9.0},
        {
            "kind": "result",
            "client_id": "a",
            "event": "entry",
            "executed_qty": "0.010",
            "slip_bps": 2.0,
            "delay_ms": 400,
            "paper_price": 80_000.0,
        },
        {"kind": "intent", "client_id": "b", "event": "exit"},
        {
            "kind": "result",
            "client_id": "b",
            "event": "exit",
            "executed_qty": "0.010",
            "slip_bps": -1.0,
            "delay_ms": 600,
            "paper_price": 81_000.0,
        },
        {"kind": "intent", "client_id": "c", "event": "entry"},
        {"kind": "rejected", "client_id": "c", "code": -2019},
        {"kind": "intent", "client_id": "d", "event": "entry"},
        {"kind": "unknown", "client_id": "d"},
        {"kind": "result", "client_id": "e", "event": "exit", "executed_qty": "0.010", "slip_bps": 50.0, "late": True},
        {"kind": "result", "client_id": "f", "event": "exit", "executed_qty": "0", "slip_bps": None},
    ]
    data = report.session_execution(orders)
    assert (data["sent"], data["filled"], data["rejected"], data["unknown"]) == (4, 3, 1, 1)
    assert data["reject_codes"] == {"-2019": 1}
    assert data["slip_count"] == 2 and data["slip_mean"] == pytest.approx(0.5) and data["slip_worst"] == 2.0
    assert data["slip_cost"] == pytest.approx(2e-4 * 0.01 * 80_000 - 1e-4 * 0.01 * 81_000)
    assert data["delay_mean"] == pytest.approx(500.0) and data["delay_median"] == pytest.approx(500.0)
    assert data["events"] == [
        {"event": "exit", "n": 2, "slip_mean": pytest.approx(-1.0), "delay_mean": pytest.approx(600.0)},
        {"event": "entry", "n": 1, "slip_mean": pytest.approx(2.0), "delay_mean": pytest.approx(400.0)},
    ]
    empty = report.session_execution([])
    assert empty["sent"] == 0 and empty["slip_mean"] is None and empty["slip_cost"] is None and empty["events"] == []


def test_real_execution_reports_fee_rate_and_maker_share_only_when_known():
    rows = [
        {"notional": 1000.0, "maker_notional": 250.0, "fees": 0.4, "fills": 2},
        {"notional": 3000.0, "maker_notional": 750.0, "fees": 1.2, "fills": 4},
    ]
    data = report.real_execution(rows)
    assert data["fee_bps"] == pytest.approx(4.0) and data["maker_pct"] == pytest.approx(25.0)
    assert data["fills"] == 6 and data["fills_per_trade"] == pytest.approx(3.0)
    unknown = report.real_execution([{**rows[0], "maker_notional": None}])
    assert unknown["maker_pct"] is None
    assert report.real_execution([])["fee_bps"] is None


def test_conclusion_follows_the_numbers_and_never_claims_profitability():
    few = report.conclusion(report.summarize(trades()), real=False)
    assert few[0] == "6 trade selesai, hasil bersih untung 12,00 USDT sesudah biaya 9,00 USDT."
    assert any("di bawah 30" in line for line in few) and any("tidak dapat dibedakan dari nol" in line for line in few)
    assert any("Biaya memakan 43%" in line for line in few)
    strong = report.conclusion(report.summarize(trades([5.0, 6.0, 7.0] * 12)), real=True)
    assert any("BELUM dikoreksi multiple testing" in line for line in strong)
    assert any("belum dipotong funding" in line for line in strong)
    assert not any("di bawah 30" in line for line in strong)
    loss = report.conclusion(report.summarize(trades([-5.0, -6.0])), real=False)
    assert "rugi 11,00 USDT" in loss[0] and any("bukan hanya biaya" in line for line in loss)
    eaten = report.conclusion(report.summarize(trades([-0.5, -0.6], fees=1.0, slip=0.0)), real=False)
    assert any("Hasil kotor habis oleh biaya" in line for line in eaten)
    assert report.conclusion(report.summarize([]), real=False) == [
        "Tidak ada trade selesai pada pilihan ini, jadi belum ada yang bisa dinilai."
    ]
    one = report.conclusion(report.summarize(trades([3.0])), real=False)
    assert any("Nilai p belum bisa dihitung" in line for line in one)
    text = " ".join(few + strong + loss + eaten + one).lower()
    assert not any(word in text for word in ("menguntungkan", "layak", "pasti", "terbukti"))
    assert math.isfinite(report.summarize(trades())["p_value"])
