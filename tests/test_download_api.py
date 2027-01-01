"""Tes endpoint unduhan FastAPI: candle, transaksi, dan open interest lewat papan tugas yang sama.

Tidak ada panggilan jaringan: fungsi pengunduh diganti tiruan lewat monkeypatch.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import numora_quant.numora_quant as app_module
from numora_quant._quant_core_calculation._1_data_n_research.io.sync_service import JobBoard


def _body(**changes):
    body = {
        "symbol": "btcusdt",
        "interval": "1m",
        "start_date": "2026-01-01",
        "end_date": "2026-02-01",
        "download_type": "monthly",
        "DATA_DIR": "unused",
        "derivative": "futures",
        "data_type": "klines",
    }
    body.update(changes)
    return body


@pytest.fixture
def api(monkeypatch):
    calls = {"new": [], "trades": [], "metrics": [], "option": [], "funding": [], "old_monthly": [], "old_daily": []}
    board = JobBoard()
    monkeypatch.setattr(app_module, "download_jobs", board)

    def fake_job(job_board, job, data_dir, symbol, timeframe, start_date, end_date, **kwargs):
        calls["new"].append((job, data_dir, symbol, timeframe, start_date, end_date, kwargs))
        job_board.finish(job, ok=True, message="Selesai: tiruan.")

    def fake_trades(job_board, job, data_dir, symbol, start_date, end_date, **kwargs):
        calls["trades"].append((job, data_dir, symbol, start_date, end_date, kwargs))
        job_board.finish(job, ok=True, message="Selesai: transaksi tiruan.")

    def fake_metrics(job_board, job, data_dir, symbol, start_date, end_date, **kwargs):
        calls["metrics"].append((job, data_dir, symbol, start_date, end_date, kwargs))
        job_board.finish(job, ok=True, message="Selesai: open interest tiruan.")

    monkeypatch.setattr(app_module, "run_download_job", fake_job)
    monkeypatch.setattr(app_module, "run_trades_job", fake_trades)
    monkeypatch.setattr(app_module, "run_metrics_job", fake_metrics)

    def fake_other(name):
        def run(job_board, job, data_dir, symbol, start_date, end_date, **kwargs):
            calls[name].append((job, data_dir, symbol, start_date, end_date, kwargs))
            job_board.finish(job, ok=True, message=f"Selesai: {name} tiruan.")

        return run

    monkeypatch.setattr(app_module, "run_option_job", fake_other("option"))
    monkeypatch.setattr(app_module, "run_funding_job", fake_other("funding"))
    monkeypatch.setattr(
        app_module, "download_and_process_binance_vision", lambda *args: calls["old_monthly"].append(args)
    )
    monkeypatch.setattr(
        app_module, "download_and_process_binance_vision_daily", lambda *args: calls["old_daily"].append(args)
    )
    return TestClient(app_module.fast_api), calls, board


def test_klines_go_to_the_new_sync_and_report_a_job(api):
    client, calls, _ = api
    response = client.post("/fast_api/download_vision", json=_body())
    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert response.json()["job"] == "BTCUSDT:futures:1m"
    job, data_dir, symbol, timeframe, start, end, kwargs = calls["new"][0]
    assert (symbol, timeframe, start, end) == ("BTCUSDT", "1m", "2026-01-01", "2026-02-01")
    assert kwargs == {"derivative": "futures", "period": "monthly"}
    assert not calls["old_monthly"] and not calls["old_daily"]

    status = client.get("/fast_api/download_status", params={"job": job}).json()
    assert status["state"] == "done" and status["ok"] is True
    assert status["message"] == "Selesai: tiruan."


def test_aggtrades_report_a_job_and_never_use_the_old_route(api):
    client, calls, _ = api
    monthly = client.post("/fast_api/download_vision", json=_body(data_type="aggTrades", derivative="Spot")).json()
    assert monthly["status"] == "success" and monthly["job"] == "BTCUSDT:spot:aggtrades"
    job, data_dir, symbol, start, end, kwargs = calls["trades"][0]
    assert (data_dir, symbol, start, end) == ("unused", "BTCUSDT", "2026-01-01", "2026-02-01")
    assert kwargs == {"derivative": "spot", "period": "monthly"}
    daily = client.post("/fast_api/download_vision", json=_body(data_type="aggTrades", download_type="daily")).json()
    assert daily["job"] == "BTCUSDT:futures:aggtrades" and calls["trades"][1][-1]["period"] == "daily"
    assert not calls["old_monthly"] and not calls["old_daily"] and not calls["new"]
    status = client.get("/fast_api/download_status", params={"job": job}).json()
    assert status["state"] == "done" and status["message"] == "Selesai: transaksi tiruan."


def test_open_interest_reports_a_job(api):
    client, calls, _ = api
    body = _body(data_type="openInterest", download_type="daily", start_date="2026-04-01", end_date="2026-04-30")
    answer = client.post("/fast_api/download_vision", json=body).json()
    assert answer["status"] == "success" and answer["job"] == "BTCUSDT:futures:metrics"
    job, data_dir, symbol, start, end, kwargs = calls["metrics"][0]
    assert (symbol, start, end, kwargs) == ("BTCUSDT", "2026-04-01", "2026-04-30", {"period": "daily"})
    assert not calls["trades"] and not calls["new"] and not calls["old_daily"]


@pytest.mark.parametrize(
    ("data_type", "bucket", "job", "start", "end"),
    [
        ("optionGex", "option", "BTCUSDT:option:gex", "2023-06-01", "2023-06-30"),
        ("funding", "funding", "BTCUSDT:futures:funding", "2024-01-01", "2024-03-31"),
    ],
)
def test_gamma_and_funding_report_a_job(api, data_type, bucket, job, start, end):
    client, calls, _ = api
    body = _body(data_type=data_type, download_type="daily", start_date=start, end_date=end)
    answer = client.post("/fast_api/download_vision", json=body).json()
    assert answer["status"] == "success" and answer["job"] == job
    assert calls[bucket] == [(job, "unused", "BTCUSDT", start, end, {"period": "daily"})]
    assert not calls["metrics"] and not calls["trades"] and not calls["new"] and not calls["old_daily"]
    status = client.get("/fast_api/download_status", params={"job": job}).json()
    assert status["state"] == "done" and status["message"] == f"Selesai: {bucket} tiruan."


@pytest.mark.parametrize(
    ("data_type", "bucket"), [("openInterest", "metrics"), ("optionGex", "option"), ("funding", "funding")]
)
def test_download_all_needs_no_dates(api, data_type, bucket):
    client, calls, _ = api
    body = _body(data_type=data_type, download_type="full", start_date="", end_date="")
    answer = client.post("/fast_api/download_vision", json=body).json()
    assert answer["status"] == "success"
    assert [call[-1] for call in calls[bucket]] == [{"period": "full"}]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"data_type": "optionGex", "start_date": "2024-01-01", "end_date": "2024-01-31"}, "Arsip opsi Binance"),
        ({"data_type": "funding", "start_date": "2026-04-01", "end_date": "2026-05-01"}, "holdout"),
        ({"data_type": "funding", "derivative": "spot"}, "hanya ada di futures"),
        ({"data_type": "aggTrades", "download_type": "full"}, "Unduh semua hanya"),
        ({"data_type": "openInterest", "start_date": "2026-04-01", "end_date": "2026-05-01"}, "holdout"),
        ({"data_type": "openInterest", "derivative": "spot"}, "hanya ada di futures"),
        ({"data_type": "aggTrades", "symbol": "../x"}, "Simbol"),
        ({"data_type": "aggTrades", "start_date": "2026-03-01", "end_date": "2026-01-01"}, "lebih awal"),
    ],
)
def test_bad_trade_and_open_interest_requests_start_nothing(api, changes, message):
    client, calls, board = api
    answer = client.post("/fast_api/download_vision", json=_body(**changes)).json()
    assert answer["status"] == "rejected" and message in answer["message"]
    assert not any(calls.values())


def test_second_request_for_running_trades_is_refused(api):
    client, calls, board = api
    assert board.start("BTCUSDT:futures:aggtrades")
    answer = client.post("/fast_api/download_vision", json=_body(data_type="aggTrades")).json()
    assert answer["status"] == "busy" and not calls["trades"]


def test_unsupported_timeframe_keeps_the_old_route(api):
    client, calls, _ = api
    client.post("/fast_api/download_vision", json=_body(interval="1mo"))
    assert len(calls["old_monthly"]) == 1 and not calls["new"]


@pytest.mark.parametrize(
    "changes",
    [
        {"symbol": "../etc"},
        {"derivative": "options"},
        {"start_date": "2026-03-01", "end_date": "2026-01-01"},
        {"start_date": "bukan tanggal"},
        {"download_type": "weekly"},
    ],
)
def test_bad_requests_are_rejected_before_any_download(api, changes):
    client, calls, _ = api
    body = client.post("/fast_api/download_vision", json=_body(**changes)).json()
    assert body["status"] == "rejected" and body["message"]
    assert not calls["new"] and not calls["old_monthly"] and not calls["old_daily"]


def test_second_request_for_a_running_series_is_refused(api):
    client, calls, board = api
    assert board.start("BTCUSDT:futures:1m")
    body = client.post("/fast_api/download_vision", json=_body()).json()
    assert body["status"] == "busy" and "masih berjalan" in body["message"]
    assert not calls["new"]
    # Timeframe lain adalah rangkaian lain, jadi tetap boleh berjalan.
    assert client.post("/fast_api/download_vision", json=_body(interval="1d")).json()["status"] == "success"


def test_unknown_job_status_is_reported_not_raised(api):
    client, _, _ = api
    status = client.get("/fast_api/download_status", params={"job": "TIDAKADA:futures:1m"}).json()
    assert status["state"] == "unknown" and status["ok"] is False
