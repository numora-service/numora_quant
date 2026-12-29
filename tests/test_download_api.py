"""Tes endpoint unduhan FastAPI: candle lewat `sync_klines`, aggTrades tetap lewat jalur lama.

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
    calls = {"new": [], "old_monthly": [], "old_daily": []}
    board = JobBoard()
    monkeypatch.setattr(app_module, "download_jobs", board)

    def fake_job(job_board, job, data_dir, symbol, timeframe, start_date, end_date, **kwargs):
        calls["new"].append((job, data_dir, symbol, timeframe, start_date, end_date, kwargs))
        job_board.finish(job, ok=True, message="Selesai: tiruan.")

    monkeypatch.setattr(app_module, "run_download_job", fake_job)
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


def test_aggtrades_keep_the_old_route(api):
    client, calls, _ = api
    monthly = client.post("/fast_api/download_vision", json=_body(data_type="aggTrades")).json()
    daily = client.post("/fast_api/download_vision", json=_body(data_type="aggTrades", download_type="daily")).json()
    assert monthly["status"] == daily["status"] == "success"
    assert "job" not in monthly and "job" not in daily
    assert len(calls["old_monthly"]) == 1 and len(calls["old_daily"]) == 1
    assert calls["old_monthly"][0][-1] == "aggTrades"
    assert not calls["new"]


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
