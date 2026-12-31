"""Riwayat gamma exposure dari arsip opsi dengan ZIP buatan, tanpa akses jaringan. Bukan uji strategi."""

from __future__ import annotations

import io
import zipfile

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io import metrics_store as ms
from numora_quant._quant_core_calculation._1_data_n_research.io import option_store as ops
from numora_quant._quant_core_calculation._1_data_n_research.io.base import DataSourceError
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_vision import ChecksumError
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import (
    PROJECT_HOLDOUT,
    HoldoutError,
    utc_ms,
)
from scripts.sync_option_gex import main

from ._binance_fakes import FakeResponse, FakeSession, checksum_text

T = utc_ms(2023, 6, 1)
DAY = ms.DAY_MS
HOUR = ops.HOUR_MS
SYMBOL = "BTCUSDT"
SPOT = 20_000.0


def line(day_ms, hour, expiry, strike, side, gamma, contracts, spot=SPOT, underlying=SYMBOL):
    """Satu baris CSV. Nilai USDT = kontrak x harga acuan, seperti di arsip asli."""
    date = pd.Timestamp(day_ms, unit="ms").strftime("%Y-%m-%d")
    name = f"BTC-{expiry}-{strike}-{side}"
    notional = "" if contracts == "" else f"{float(contracts) * spot:.8f}"
    cells = [date, f"{hour:02d}", name, underlying, side, f"{expiry}-{strike}"]
    cells += ["1"] * 4 + ["0E-8", "0E-8", "1", "2", "1", "1", '""', "0.5", "100", "0.6", "0.5", str(gamma), "1", "-1"]
    return ",".join([*cells, str(contracts), notional])


def csv(lines):
    return ("\n".join([",".join(ops._CSV), *lines]) + "\n").encode()


def day_zip(day_ms, lines):
    name = f"{SYMBOL}-EOHSummary-{pd.Timestamp(day_ms, unit='ms'):%Y-%m-%d}.csv"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, csv(lines).decode())
    return buffer.getvalue()


def server(files, bad_checksum=False):
    by_name = {f"{SYMBOL}-EOHSummary-{pd.Timestamp(day, unit='ms'):%Y-%m-%d}.zip": data for day, data in files.items()}

    def handler(url, params):
        name = url.rsplit("/", 1)[-1]
        if name.endswith(".CHECKSUM"):
            content = by_name[name.removesuffix(".CHECKSUM")]
            return FakeResponse(text="salah" if bad_checksum else checksum_text(content))
        return FakeResponse(content=by_name[name]) if name in by_name else FakeResponse(status=404)

    return FakeSession(handler=handler)


def chain(day_ms, hours=range(24)):
    """Tiap jam: dua call (20000 dan 22000), dua put (18000 dan 20000), dan satu kontrak tanpa open interest."""
    rows = []
    for hour in hours:
        rows += [
            line(day_ms, hour, "230630", 22000, "C", 0.00002, 100),
            line(day_ms, hour, "230630", 20000, "C", 0.00005, 10),
            line(day_ms, hour, "230630", 18000, "P", 0.00001, 300),
            line(day_ms, hour, "230929", 20000, "P", 0.00004, 20),
            line(day_ms, hour, "230929", 30000, "C", 0.00001, ""),
        ]
    return rows


def test_parse_stamps_each_row_at_the_end_of_its_hour_and_refuses_changed_files():
    rows = [line(T, 23, "230630", 22000, "C", 0.00002, 100), line(T, 0, "230630", 18000, "P", 0.00001, 300)]
    frame = ops.parse_eoh(csv([*rows, rows[0]]), SYMBOL, T)  # baris ganda dan urutan acak
    assert list(frame.columns) == list(ops.CONTRACT_COLUMNS) and len(frame) == 2
    assert frame[ms.TIME].tolist() == [T + HOUR, T + DAY]  # jam 00 = potret 01.00; jam 23 = 00.00 hari berikutnya
    assert frame["contract"].tolist() == ["BTC-230630-18000-P", "BTC-230630-22000-C"]
    assert frame["expiry"].tolist() == ["230630", "230630"] and frame["side"].tolist() == ["P", "C"]
    assert frame["strike"].tolist() == [18000.0, 22000.0] and frame["open_interest"].tolist() == [300.0, 100.0]
    assert frame["open_interest_usdt"].iloc[1] == 100 * SPOT and frame["mark_iv"].iloc[0] == 0.6
    empty = ops.parse_eoh(csv([line(T, 5, "230630", 22000, "C", 0.00002, "")]), SYMBOL, T)
    assert np.isnan(empty["open_interest"].iloc[0]) and np.isnan(empty["open_interest_usdt"].iloc[0])
    for bad in (
        [line(T + DAY, 0, "230630", 22000, "C", 0.1, 1)],  # tanggal lain
        [line(T, 24, "230630", 22000, "C", 0.1, 1)],  # jam di luar 0 sampai 23
        [line(T, 0, "230630", 22000, "C", 0.1, 1, underlying="ETHUSDT")],
        [line(T, 0, "230630", 22000, "C", 0.1, 1).replace("-22000-C,", "-22000-P,", 1)],  # nama dan tipe berbeda
        [line(T, 0, "230630", "abc", "C", 0.1, 1)],
    ):
        with pytest.raises(DataSourceError):
            ops.parse_eoh(csv(bad), SYMBOL, T)
    with pytest.raises(DataSourceError, match="Kolom arsip"):
        ops.parse_eoh(b"date,hour,symbol\n2023-06-01,00,BTC-230630-22000-C\n", SYMBOL, T)


def test_gex_table_matches_the_formula_by_hand():
    contracts = ops.parse_eoh(csv(chain(T, hours=[0])), SYMBOL, T)
    (row,) = ops.gex_table(contracts).to_dict("records")
    unit = SPOT**2 * 0.01  # x gamma x kontrak = USDT per gerak 1%
    call = (0.00002 * 100 + 0.00005 * 10) * unit
    put = (0.00001 * 300 + 0.00004 * 20) * unit
    assert row[ms.TIME] == T + HOUR and row["spot"] == pytest.approx(SPOT)
    assert row["call_gex"] == pytest.approx(call) and row["put_gex"] == pytest.approx(put)
    assert row[ops.NET] == pytest.approx(call - put) and row[ops.TOTAL] == pytest.approx(call + put)
    assert (row[ops.CALL_WALL], row[ops.PUT_WALL]) == (22000.0, 18000.0)
    assert (row["call_oi"], row["put_oi"], row["contracts"]) == (110.0, 320.0, 4.0)  # kontrak tanpa OI tidak dihitung
    assert list(ops.gex_table(contracts).columns) == list(ops.GEX_COLUMNS)

    # Hanya put: GEX call nol, call wall kosong. Tanpa kontrak ber-OI: tidak ada baris.
    puts = ops.gex_table(contracts[contracts["side"] == "P"])
    assert puts["call_gex"].iloc[0] == 0.0 and np.isnan(puts[ops.CALL_WALL].iloc[0]) and puts[ops.NET].iloc[0] < 0
    assert ops.gex_table(contracts[contracts["open_interest"].isna()]).empty
    # Dua kedaluwarsa di strike yang sama dijumlahkan sebelum memilih wall.
    both = ops.parse_eoh(
        csv(
            [
                line(T, 0, "230630", 21000, "C", 0.00003, 10),
                line(T, 0, "230929", 21000, "C", 0.00003, 10),
                line(T, 0, "230630", 22000, "C", 0.00005, 10),
            ]
        ),
        SYMBOL,
        T,
    )
    assert ops.gex_table(both)[ops.CALL_WALL].iloc[0] == 21000.0


def test_contracts_that_already_expired_at_the_snapshot_are_left_out():
    # Kontrak 230601 berakhir 08.00 UTC tanggal 1 Juni. Baris jam 06 = potret 07.00 (masih hidup), baris jam 07 =
    # potret 08.00 (sudah berakhir), baris jam 08 = potret 09.00.
    rows = [line(T, hour, "230601", 20000, "P", 0.05, 100) for hour in (6, 7, 8)]
    rows += [line(T, hour, "230630", 22000, "C", 0.00002, 100) for hour in (6, 7, 8)]
    table = ops.gex_table(ops.parse_eoh(csv(rows), SYMBOL, T)).set_index(ms.TIME)
    unit = SPOT**2 * 0.01
    assert table.loc[T + 7 * HOUR, "put_gex"] == pytest.approx(0.05 * 100 * unit)
    assert table.loc[T + 7 * HOUR, "contracts"] == 2.0 and table.loc[T + 7 * HOUR, ops.PUT_WALL] == 20000.0
    for stamp in (T + 8 * HOUR, T + 9 * HOUR):
        assert table.loc[stamp, "put_gex"] == 0.0 and table.loc[stamp, "contracts"] == 1.0
        assert np.isnan(table.loc[stamp, ops.PUT_WALL]) and table.loc[stamp, ops.NET] == pytest.approx(
            0.00002 * 100 * unit
        )


def test_sync_writes_contracts_and_hourly_gex_and_the_last_hour_is_read_with_the_next_day(tmp_path):
    files = {T: day_zip(T, chain(T)), T + 2 * DAY: day_zip(T + 2 * DAY, chain(T + 2 * DAY, hours=range(3)))}
    session = server(files)
    seen = []
    report = ops.sync_gex(
        tmp_path, SYMBOL, T, T + 3 * DAY, session=session, sleep=lambda _: None, progress=lambda a, b: seen.append(a)
    )
    assert report == {"written": 2, "skipped": 0, "hours": 27, "missing": ["2023-06-02"]} and seen == [1, 2, 3]
    assert any(
        url.endswith("/option/daily/EOHSummary/BTCUSDT/BTCUSDT-EOHSummary-2023-06-01.zip") for url, _ in session.calls
    )
    for kind in ("eoh", "gex_1h"):
        folder = ops.option_folder(tmp_path, SYMBOL, kind)
        assert folder == tmp_path / SYMBOL / "option" / kind
        assert sorted(path.name for path in folder.iterdir()) == ["2023-06-01.parquet", "2023-06-03.parquet"]

    again = server(files)
    report = ops.sync_gex(tmp_path, SYMBOL, T, T + 3 * DAY, session=again, sleep=lambda _: None, workers=1)
    assert (report["written"], report["skipped"]) == (0, 2) and all("2023-06-02" in url for url, _ in again.calls)
    report = ops.sync_gex(tmp_path, SYMBOL, T, T + DAY, session=server(files), sleep=lambda _: None, refresh=True)
    assert (report["written"], report["hours"]) == (1, 24)

    first = ops.read_gex(tmp_path, SYMBOL, T, T + DAY)
    assert first[ms.TIME].tolist() == [T + (i + 1) * HOUR for i in range(23)]  # potret 00.00 esok milik hari esok
    second = ops.read_gex(tmp_path, SYMBOL, T + DAY, T + 2 * DAY)
    assert second[ms.TIME].tolist() == [T + DAY]  # jam 23 kemarin, dibaca dari berkas kemarin
    whole = ops.read_gex(tmp_path, SYMBOL, T, T + 3 * DAY)
    assert len(whole) == 27 and whole[ms.TIME].is_monotonic_increasing
    assert len(ops.read_contracts(tmp_path, SYMBOL, T, T + 3 * DAY)) == 27 * 5
    assert ops.read_gex(tmp_path, SYMBOL, T + 10 * DAY, T + 11 * DAY).empty
    summary = ops.gex_summary(whole)
    assert summary["potret"] == 27 and summary["jam_tanpa_potret_di_tengah"] == 24
    assert summary["bagian_jam_net_positif"] == 0.0 and summary["kontrak_median"] == 4.0
    assert ops.gex_summary(ops.read_gex(tmp_path, SYMBOL, T + 10 * DAY, T + 11 * DAY)) == {"potret": 0}


def test_bad_checksum_holdout_and_bad_ranges_write_nothing(tmp_path):
    files = {T: day_zip(T, chain(T))}
    with pytest.raises(ChecksumError):
        ops.sync_gex(tmp_path, SYMBOL, T, T + DAY, session=server(files, bad_checksum=True), sleep=lambda _: None)
    session = FakeSession()
    lo = PROJECT_HOLDOUT.start_ms - DAY
    with pytest.raises(HoldoutError):
        ops.sync_gex(tmp_path, SYMBOL, lo, lo + 2 * DAY, session=session)
    with pytest.raises(HoldoutError):
        ops.read_gex(tmp_path, SYMBOL, lo, lo + 2 * DAY)
    with pytest.raises(ValueError, match="00.00 UTC"):
        ops.sync_gex(tmp_path, SYMBOL, T + 1, T + DAY, session=session)
    with pytest.raises(ValueError, match="bersamaan"):
        ops.sync_gex(tmp_path, SYMBOL, T, T + DAY, session=session, workers=9)
    assert session.calls == [] and not list(tmp_path.rglob("*.parquet"))


def test_hourly_gex_is_matched_to_candles_without_using_a_later_snapshot(tmp_path):
    ops.sync_gex(tmp_path, SYMBOL, T, T + DAY, session=server({T: day_zip(T, chain(T))}), sleep=lambda _: None)
    gex = ops.read_gex(tmp_path, SYMBOL, T, T + DAY)
    gex[ops.NET] = np.arange(len(gex), dtype=float)  # potret 01.00 = 0, 02.00 = 1, ...
    names = (ops.NET, ops.TOTAL)
    hourly = ms.align(gex, [T, T + HOUR, T + 2 * HOUR], HOUR, columns=names, spacing_ms=HOUR)
    # Candle 00.00 tutup 01.00: potret 01.00 belum boleh dipakai. Candle 01.00 memakai potret 01.00.
    assert np.isnan(hourly[ops.NET].iloc[0]) and hourly[ops.NET].iloc[1:].tolist() == [0.0, 1.0]
    assert list(hourly.columns) == list(names)
    quarter = HOUR // 4
    small = ms.align(gex, [T + HOUR + i * quarter for i in range(8)], quarter, columns=names, spacing_ms=HOUR)
    assert small[ops.NET].tolist() == [0.0] * 4 + [1.0] * 4  # candle 15 menit mengulang potret jam itu
    changed = gex.copy()
    changed.loc[changed[ms.TIME] >= T + 3 * HOUR, ops.NET] = 99.0
    opens = [T + HOUR, T + 2 * HOUR - quarter]
    pd.testing.assert_frame_equal(
        ms.align(gex, opens, quarter, columns=names, spacing_ms=HOUR),
        ms.align(changed, opens, quarter, columns=names, spacing_ms=HOUR),
    )


def test_script_defaults_cover_the_whole_archive(monkeypatch, tmp_path, capsys):
    calls = []

    def fake_sync(folder, symbol, lo, hi, **kwargs):
        calls.append((lo, hi, kwargs["permit"], kwargs["refresh"]))
        return {"written": 1, "skipped": 0, "hours": 24, "missing": ["2023-09-08"]}

    frame = ops.gex_table(ops.parse_eoh(csv(chain(T, hours=[0])), SYMBOL, T))
    monkeypatch.setattr("scripts.sync_option_gex.sync_gex", fake_sync)
    monkeypatch.setattr("scripts.sync_option_gex.read_gex", lambda *a, **k: frame)
    assert main(["--data-dir", str(tmp_path)]) == 0
    assert calls == [(ops.ARCHIVE_START_MS, ops.ARCHIVE_END_MS, None, False)]
    out = capsys.readouterr().out
    assert '"potret": 1' in out and "2023-09-08" in out
    monkeypatch.setattr("scripts.sync_option_gex.read_gex", lambda *a, **k: ops._empty(ops.GEX_COLUMNS))
    assert main(["--data-dir", str(tmp_path), "--refresh"]) == 1 and calls[-1][3] is True
    with pytest.raises(SystemExit):
        main(["--start", "2026-04-30", "--end", "2026-05-01"])
    with pytest.raises(SystemExit):
        main(["--start", "2023-06-02", "--end", "2023-06-01"])
    assert len(calls) == 2
