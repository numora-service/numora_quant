"""Riwayat funding dengan halaman dan ZIP buatan, tanpa akses jaringan."""

from __future__ import annotations

import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.base import DataSourceError
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_vision import ChecksumError
from numora_quant._quant_core_calculation._1_data_n_research.io.funding_store import (
    funding_summary,
    read_funding,
    sync_funding,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import (
    PROJECT_HOLDOUT,
    HoldoutError,
    utc_ms,
)
from scripts.sync_funding import main

from ._binance_fakes import FakeResponse, FakeSession, checksum_text, kline_zip

T = utc_ms(2024, 1, 1)
H = 3_600_000
SYMBOL = "BTCUSDT"


def row(stamp, rate="0.001"):
    return dict(symbol=SYMBOL, fundingTime=stamp, fundingRate=rate, markPrice="100.25")


def test_pages_roundtrip(tmp_path):
    pages = [row(T + i * H) for i in range(200)]
    last = row(T + 199 * H + 3)
    del last["markPrice"]
    session = FakeSession([FakeResponse(payload=pages), FakeResponse(payload=[last])])
    pauses = []
    end = T + 200 * H
    data = sync_funding(tmp_path, SYMBOL, T, end, source="rest", session=session, sleep=pauses.append)
    assert pauses == [0.8]
    assert session.calls[1] == (
        "https://fapi.binance.com/fapi/v1/fundingRate",
        {"symbol": SYMBOL, "startTime": T + 199 * H + 1, "endTime": end - 1, "limit": 200},
    )
    assert len(data) == 201
    assert data.mark_price.iloc[0] == 100.25
    assert pd.isna(data.mark_price.iloc[-1])
    pd.testing.assert_frame_equal(data, read_funding(tmp_path, SYMBOL, T, end))
    assert len(read_funding(tmp_path, SYMBOL, T + H, T + 2 * H)) == 1


@pytest.mark.parametrize(
    "rows", [[row(T), row(T)], [row(T + 1), row(T)], [row(T, "nan")], [row(T, "inf")], [row(T + H)]]
)
def test_bad_rows(tmp_path, rows):
    with pytest.raises((DataSourceError, ValueError)):
        sync_funding(tmp_path, SYMBOL, T, T + H, source="rest", session=FakeSession([FakeResponse(payload=rows)]))
    assert not list(tmp_path.rglob("*.parquet"))


def test_gap_not_filled(tmp_path):
    session = FakeSession([FakeResponse(payload=[row(T), row(T + 16 * H)])])
    with pytest.warns(UserWarning, match="lubang"):
        sync_funding(tmp_path, SYMBOL, T, T + 24 * H, source="rest", session=session)
    with pytest.warns(UserWarning, match="lubang"):
        data = read_funding(tmp_path, SYMBOL, T, T + 24 * H)
    assert len(data) == 2
    assert data.attrs["gaps"] == [(T, T + 16 * H)]


def test_locked_before_io(tmp_path):
    session = FakeSession([])
    end = PROJECT_HOLDOUT.start_ms + 1
    with pytest.raises(HoldoutError):
        read_funding(tmp_path, SYMBOL, T, end)
    for source in ("vision", "rest"):
        with pytest.raises(HoldoutError):
            sync_funding(tmp_path, SYMBOL, T, end, session=session, source=source)
    # Permintaan hari uji maju tidak boleh menarik satu ZIP berisi sebagian holdout.
    with pytest.raises(HoldoutError):
        sync_funding(tmp_path, SYMBOL, PROJECT_HOLDOUT.end_ms, PROJECT_HOLDOUT.end_ms + H, session=session)
    assert session.calls == []


def test_script_range(monkeypatch):
    def fake_sync(folder, symbol, lo, hi, **kwargs):
        assert (lo, hi, kwargs["source"], kwargs["permit"]) == (
            utc_ms(2020, 1, 1),
            PROJECT_HOLDOUT.start_ms,
            "vision",
            None,
        )
        frame = pd.DataFrame({"funding_time": [T], "funding_rate": [-0.01]})
        frame.attrs["gaps"] = []
        return frame

    monkeypatch.setattr("scripts.sync_funding.sync_funding", fake_sync)
    assert main([]) == 0
    with pytest.raises(SystemExit):
        main(["--end", "2026-05-01"])


@pytest.mark.parametrize("header", [True, False])
def test_archive_and_refresh(tmp_path, header):
    rows = [["calc_time", "funding_interval_hours", "last_funding_rate"]] if header else []
    rows.extend([[T, 8, "-0.0001"], [T + 4 * H + 5, 4, "0.0002"], [T + 8 * H, 4, "0.001"]])
    content = kline_zip(rows, name="BTCUSDT-fundingRate-2024-01.csv")
    session = FakeSession(
        [FakeResponse(payload=[row(T)]), FakeResponse(content=content), FakeResponse(text=checksum_text(content))]
    )
    sync_funding(tmp_path, SYMBOL, T, T + H, source="rest", session=session)
    sync_funding(tmp_path, SYMBOL, T, T + 8 * H, session=session, sleep=lambda _: None)
    assert session.calls[-1][0].endswith("/um/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-2024-01.zip.CHECKSUM")
    frame = read_funding(tmp_path, SYMBOL, T, T + 9 * H)
    assert frame.funding_time.tolist() == [T, T + 4 * H + 5]
    assert frame.funding_rate.tolist() == [-0.0001, 0.0002]
    assert frame.mark_price.iloc[0] == 100.25 and pd.isna(frame.mark_price.iloc[1])


def test_bad_checksum(tmp_path):
    with pytest.raises(ChecksumError):
        sync_funding(
            tmp_path,
            SYMBOL,
            T,
            T + H,
            session=FakeSession([FakeResponse(content=b"x"), FakeResponse(text="salah")]),
            sleep=lambda _: None,
        )
    assert not list(tmp_path.rglob("*.parquet"))


def test_summary():
    frame = pd.DataFrame({"funding_time": [T - 4 * H, T, T + 4 * H], "funding_rate": [0.001, -0.002, 0.0007]})
    stats = funding_summary(frame)
    assert stats["mean_rate"] == pytest.approx(-0.0001)
    assert stats["annualized_rate"] == pytest.approx(-0.0001 * 6 * 365)
    assert stats["positive_share"] == pytest.approx(2 / 3)
    assert (stats["largest_rate"], stats["largest_time"]) == (-0.002, T)
    assert stats["by_year"][2023]["annualized_rate"] is None
    assert stats["by_year"][2024]["count"] == 2
