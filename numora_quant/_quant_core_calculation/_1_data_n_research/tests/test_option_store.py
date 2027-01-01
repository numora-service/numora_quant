"""Riwayat gamma exposure dari arsip opsi (ZIP buatan) dan potret REST tiruan, tanpa jaringan. Bukan uji strategi."""

from __future__ import annotations

import io
import zipfile

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io import metrics_store as ms
from numora_quant._quant_core_calculation._1_data_n_research.io import option_store as ops
from numora_quant._quant_core_calculation._1_data_n_research.io.base import DataSourceError, RateLimitError
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_client import RegionBlockedError
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_vision import ChecksumError
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import (
    PROJECT_HOLDOUT,
    HoldoutError,
    utc_ms,
)
from scripts.collect_option_gex import main as collect_main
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
    # Wall mengikuti open interest, bukan GEX: strike 20000 punya GEX terbesar tetapi open interest terkecil.
    near = ops.parse_eoh(
        csv([line(T, 0, "230630", 20000, "C", 0.0009, 10), line(T, 0, "230630", 24000, "C", 0.00001, 500)]), SYMBOL, T
    )
    assert ops.gex_table(near)[ops.CALL_WALL].iloc[0] == 24000.0


def test_strike_table_sums_each_strike_over_expiries_and_adds_up_to_the_snapshot_total():
    contracts = ops.parse_eoh(csv(chain(T, hours=[0, 1])), SYMBOL, T)
    table = ops.strike_table(contracts)
    unit = SPOT**2 * 0.01
    assert list(table.columns) == list(ops.STRIKE_COLUMNS) and table[ms.TIME].dtype == "int64"
    first = table[table[ms.TIME] == T + HOUR].set_index("strike")
    assert list(first.index) == [18000.0, 20000.0, 22000.0]  # urut naik; strike 30000 tanpa open interest dibuang
    assert first.loc[22000.0, "call_gex"] == pytest.approx(0.00002 * 100 * unit) and first.loc[22000.0, "put_gex"] == 0
    assert first.loc[18000.0, ops.NET] == pytest.approx(-0.00001 * 300 * unit)
    # Strike 20000: call kedaluwarsa Juni dan put kedaluwarsa September digabung di satu baris.
    assert first.loc[20000.0, "call_gex"] == pytest.approx(0.00005 * 10 * unit)
    assert first.loc[20000.0, "put_gex"] == pytest.approx(0.00004 * 20 * unit)
    assert first.loc[20000.0, ops.NET] == pytest.approx((0.00005 * 10 - 0.00004 * 20) * unit)
    assert first["spot"].to_numpy() == pytest.approx(np.full(3, SPOT))
    # Jumlah semua strike satu potret = angka potret itu di `gex_table`.
    totals = table.groupby(ms.TIME)[["call_gex", "put_gex", ops.NET]].sum()
    whole = ops.gex_table(contracts).set_index(ms.TIME)
    for name in ("call_gex", "put_gex", ops.NET):
        assert totals[name].to_numpy() == pytest.approx(whole[name].to_numpy())
    assert ops.strike_table(contracts[contracts["open_interest"].isna()]).empty
    assert list(ops.strike_table(contracts.iloc[:0]).columns) == list(ops.STRIKE_COLUMNS)
    # Kontrak yang sudah berakhir saat potret tidak ikut, sama seperti di `gex_table`.
    late = T + 29 * DAY  # 30 Juni 2023: kontrak 230630 berakhir 08.00 UTC
    rows = [line(late, 6, "230630", 20000, "C", 0.5, 10), line(late, 9, "230630", 20000, "C", 0.5, 10)]
    rows.append(line(late, 9, "230929", 21000, "C", 0.00001, 10))
    after = ops.strike_table(ops.parse_eoh(csv(rows), SYMBOL, late))
    assert after[after[ms.TIME] == late + 10 * HOUR]["strike"].tolist() == [21000.0]
    assert after[after[ms.TIME] == late + 7 * HOUR]["strike"].tolist() == [20000.0]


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
    assert report == {"written": 2, "rebuilt": 0, "skipped": 0, "hours": 27, "missing": ["2023-06-02"]}
    assert seen == [1, 2, 3]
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


def test_gex_files_from_the_older_version_are_rebuilt_from_the_contract_table_without_downloading(tmp_path):
    files = {T: day_zip(T, chain(T))}
    ops.sync_gex(tmp_path, SYMBOL, T, T + DAY, session=server(files), sleep=lambda _: None)
    path = ops.option_folder(tmp_path, SYMBOL, "gex_1h") / "2023-06-01.parquet"
    fresh = pd.read_parquet(path)
    old = fresh.rename(columns={ops.CALL_WALL: "call_wall", ops.PUT_WALL: "put_wall"})
    old[["call_wall", "put_wall"]] = 1.0  # isi versi lama (wall menurut GEX) tidak boleh terbaca
    old.to_parquet(path)

    read = ops.read_gex(tmp_path, SYMBOL, T, T + DAY)  # membaca saja sudah benar, berkas belum disentuh
    assert set(read[ops.CALL_WALL]) == {22000.0} and "call_wall" in pd.read_parquet(path).columns
    silent = FakeSession()
    report = ops.sync_gex(tmp_path, SYMBOL, T, T + DAY, session=silent, sleep=lambda _: None)
    assert report == {"written": 0, "rebuilt": 1, "skipped": 0, "hours": 24, "missing": []} and silent.calls == []
    pd.testing.assert_frame_equal(pd.read_parquet(path), fresh)
    path.unlink()  # berkas GEX hilang: sama, dihitung ulang tanpa unduh
    assert ops.sync_gex(tmp_path, SYMBOL, T, T + DAY, session=silent)["rebuilt"] == 1 and silent.calls == []
    assert ops.sync_gex(tmp_path, SYMBOL, T, T + DAY, session=silent)["skipped"] == 1


NOW = utc_ms(2026, 12, 30) + 16 * HOUR + 30 * 60_000  # 30 Des 2026 16.30 UTC, sesudah holdout
INDEX = 50_150.0
# Bentuk baris disalin dari jawaban asli Binance 30 Des 2026 (angka sebagai teks, `bidIV` bisa "-1.0").
MARKS = [
    {"symbol": "BTC-270101-51250-P", "markPrice": "1205.332", "bidIV": "0.40390491", "askIV": "0.57961464"}
    | {"markIV": "0.546", "delta": "-0.81713233", "theta": "-208.41239272", "gamma": "0.00025014"},
    {"symbol": "BTC-270101-48000-C", "markPrice": "2183.251", "bidIV": "-1.0", "markIV": "0.603"}
    | {"delta": "0.95659477", "gamma": "0.00008556"},
    {"symbol": "BTC-270326-60000-C", "markPrice": "900.1", "markIV": "0.5", "delta": "0.2", "gamma": "0.00002"},
    {"symbol": "BTC-270326-45000-P", "markPrice": "800.5", "markIV": "0.55", "delta": "-0.2", "gamma": "0.00003"},
    {"symbol": "BTC-270326-70000-C", "markPrice": "100.0", "markIV": "0.6", "delta": "0.05", "gamma": "0.00001"},
    {"symbol": "ETH-270101-3000-C", "markPrice": "50.0", "markIV": "0.7", "delta": "0.5", "gamma": "0.001"},
]
HELD = {
    "BTC-270101-51250-P": 43.06,
    "BTC-270101-48000-C": 45.03,
    "BTC-270326-60000-C": 300.0,
    "BTC-270326-45000-P": 250.0,
}


def rest(stamp=NOW, unit=1, status=200, held=HELD, marks=MARKS):
    """REST opsi tiruan: `exchangeInfo`, `mark`, dan `openInterest` per tanggal kedaluwarsa."""

    def handler(url, params):
        if status != 200:
            return FakeResponse(status=status)
        if url.endswith("/eapi/v1/exchangeInfo"):
            listed = [
                {"symbol": row["symbol"], "underlying": row["symbol"][:3] + "USDT", "unit": unit, "side": "CALL"}
                for row in marks
            ]
            return FakeResponse(payload={"optionSymbols": listed, "rateLimits": []})
        if url.endswith("/eapi/v1/mark"):
            return FakeResponse(payload=marks)
        assert "/eapi/v1/openInterest?underlyingAsset=BTC&expiration=" in url
        expiry = url.rsplit("=", 1)[-1]
        rows = [
            {"symbol": name, "sumOpenInterest": f"{size}", "sumOpenInterestUsd": f"{size * INDEX}"}
            | {"timestamp": str(stamp)}
            for name, size in held.items()
            if name.split("-")[1] == expiry
        ]
        return FakeResponse(payload=rows)

    return FakeSession(handler=handler)


def test_snapshot_from_rest_has_the_archive_columns_and_one_time_stamp():
    session = rest()
    frame = ops.fetch_snapshot(SYMBOL, session)
    assert list(frame.columns) == list(ops.CONTRACT_COLUMNS) and set(frame[ms.TIME]) == {NOW}
    assert frame["contract"].tolist() == sorted(row["symbol"] for row in MARKS if row["symbol"].startswith("BTC"))
    put = frame.set_index("contract").loc["BTC-270101-51250-P"]
    assert (put["expiry"], put["side"], put["strike"]) == ("270101", "P", 51250.0)
    assert (put["gamma"], put["delta"], put["mark_iv"], put["mark_price"]) == (0.00025014, -0.81713233, 0.546, 1205.332)
    assert put["open_interest"] == 43.06 and put["open_interest_usdt"] == pytest.approx(43.06 * INDEX)
    assert np.isnan(frame.set_index("contract").loc["BTC-270326-70000-C", "open_interest"])  # tanpa OI tetap dicatat
    urls = [url for url, _ in session.calls]
    assert urls[:2] == [ops.OPTION_REST + "/eapi/v1/exchangeInfo", ops.OPTION_REST + "/eapi/v1/mark"]
    assert [url.rsplit("=", 1)[-1] for url in urls[2:]] == ["270101", "270326"]  # satu panggilan per kedaluwarsa

    (row,) = ops.gex_table(frame).to_dict("records")
    unit = INDEX**2 * 0.01
    call = (0.00008556 * 45.03 + 0.00002 * 300.0) * unit
    put_gex = (0.00025014 * 43.06 + 0.00003 * 250.0) * unit
    assert row["spot"] == pytest.approx(INDEX) and row["contracts"] == 4.0
    assert row[ops.NET] == pytest.approx(call - put_gex) and row[ops.TOTAL] == pytest.approx(call + put_gex)
    assert (row[ops.CALL_WALL], row[ops.PUT_WALL]) == (60000.0, 45000.0)


@pytest.mark.parametrize(
    ("session", "error", "text"),
    [
        (rest(status=451), RegionBlockedError, "451"),
        (rest(status=429), RateLimitError, "429"),
        (rest(status=500), DataSourceError, "HTTP 500"),
        (rest(unit=10), DataSourceError, "Satuan kontrak"),
        (rest(marks=[MARKS[-1]]), DataSourceError, "tidak mencatat kontrak"),
        (rest(held={}), DataSourceError, "tidak lengkap"),
        (rest(marks=[{"symbol": "BTC-270101-51250-P", "markPrice": "1"}]), DataSourceError, "Bentuk jawaban"),
        (FakeSession(handler=lambda url, params: FakeResponse(payload=None)), DataSourceError, "bukan JSON"),
    ],
)
def test_snapshot_refuses_blocked_limited_or_changed_answers(session, error, text, tmp_path):
    with pytest.raises(error, match=text):
        ops.collect_snapshot(tmp_path, SYMBOL, session=session)
    assert not list(tmp_path.rglob("*.parquet"))
    with pytest.raises(ValueError, match="tidak sah"):
        ops.fetch_snapshot("BTC/../x", FakeSession())


def test_snapshots_are_appended_to_the_day_file_and_show_up_in_read_gex(tmp_path):
    day = NOW // DAY * DAY
    first = ops.collect_snapshot(tmp_path, SYMBOL, session=rest())
    assert first[ms.TIME].tolist() == [NOW] and first["contracts"].tolist() == [4.0]
    later = NOW + 5 * 60_000
    more = dict(HELD) | {"BTC-270326-70000-C": 900.0}
    second = ops.collect_snapshot(tmp_path, SYMBOL, session=rest(stamp=later, held=more))
    assert second[ms.TIME].tolist() == [later] and second[ops.CALL_WALL].tolist() == [70000.0]
    again = ops.collect_snapshot(tmp_path, SYMBOL, session=rest(stamp=later, held=more))  # cap waktu sama: diganti
    pd.testing.assert_frame_equal(again, second)

    gex = ops.read_gex(tmp_path, SYMBOL, day, day + DAY)
    assert gex[ms.TIME].tolist() == [NOW, later] and gex[ops.CALL_WALL].tolist() == [60000.0, 70000.0]
    assert len(ops.read_contracts(tmp_path, SYMBOL, day, day + DAY)) == 2 * 5
    names = [path.name for path in ops.option_folder(tmp_path, SYMBOL, "eoh").iterdir()]
    assert names == ["2026-12-30.parquet"]
    summary = ops.gex_summary(gex)  # dua potret dalam satu jam = satu jam terisi, bukan lubang negatif
    assert summary["potret"] == 2 and summary["jam_tanpa_potret_di_tengah"] == 0

    # Potret bercap tepat 00.00 UTC masuk berkas hari sebelumnya, seperti arsip, dan terbaca dari hari berikutnya.
    midnight = ops.collect_snapshot(tmp_path, SYMBOL, session=rest(stamp=day + DAY))
    assert midnight[ms.TIME].tolist() == [day + DAY] and len(list(tmp_path.rglob("eoh/*.parquet"))) == 1
    assert ops.read_gex(tmp_path, SYMBOL, day + DAY, day + 2 * DAY)[ms.TIME].tolist() == [day + DAY]
    # Candle 1 jam 16.00 tutup 17.00 memakai potret 16.35; candle 15.00 (tutup 16.00) tidak memakai apa pun.
    matched = ms.align(gex, [day + 15 * HOUR, day + 16 * HOUR], HOUR, columns=(ops.CALL_WALL,), spacing_ms=HOUR)
    assert np.isnan(matched[ops.CALL_WALL].iloc[0]) and matched[ops.CALL_WALL].iloc[1] == 70000.0


def test_a_snapshot_inside_the_holdout_or_with_mixed_stamps_is_not_written(tmp_path):
    inside = PROJECT_HOLDOUT.start_ms + 3 * DAY + HOUR
    with pytest.raises(HoldoutError):
        ops.collect_snapshot(tmp_path, SYMBOL, session=rest(stamp=inside))
    frame = ops.fetch_snapshot(SYMBOL, rest())
    mixed = frame.copy()
    mixed.loc[0, ms.TIME] = NOW + 1
    for bad in (mixed, frame.iloc[0:0]):
        with pytest.raises(ValueError, match="satu cap waktu"):
            ops.append_snapshot(tmp_path, SYMBOL, bad)
    assert not list(tmp_path.rglob("*.parquet"))


def test_collector_script_prints_one_line_per_snapshot_and_stops_on_a_blocked_network(monkeypatch, tmp_path, capsys):
    frame = ops.gex_table(ops.fetch_snapshot(SYMBOL, rest()))
    answers = [frame, DataSourceError("HTTP 500"), frame.iloc[0:0], KeyboardInterrupt()]
    waits = []

    def fake_collect(folder, symbol):
        item = answers.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    monkeypatch.setattr("scripts.collect_option_gex.collect_snapshot", fake_collect)
    monkeypatch.setattr("scripts.collect_option_gex.time.sleep", waits.append)
    assert collect_main(["--data-dir", str(tmp_path)]) == 0 and waits == []  # bawaan: satu potret lalu selesai
    out = capsys.readouterr().out
    assert "2026-12-31 00.30 WITA | 4 kontrak" in out and "call wall 60,000 | put wall 45,000" in out
    assert collect_main(["--data-dir", str(tmp_path), "--every", "60"]) == 0  # gagal sekali, lanjut, lalu Ctrl+C
    captured = capsys.readouterr()
    assert waits == [3600.0, 3600.0] and "dilewati: HTTP 500" in captured.err and "GEX tidak dihitung" in captured.out
    answers.append(RegionBlockedError("HTTP 451"))
    assert collect_main(["--every", "5"]) == 1 and "jaringan yang diizinkan" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        collect_main(["--every", "1"])
