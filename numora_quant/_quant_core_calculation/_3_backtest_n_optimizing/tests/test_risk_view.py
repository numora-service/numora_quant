"""Arsip buatan: dua kerugian, lalu kenaikan. Bukan uji strategi."""

import hashlib
import json

import pandas as pd
import pytest

from numora_quant._quant_core_calculation._3_backtest_n_optimizing import archive
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import monte_carlo as mc
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import risk_view as rv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import strategy_view as stv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.engine import TRADE_COLUMNS
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import PROJECT_HOLDOUT

from ._helpers import DAY, HOUR, T0

NAME = "random_entry"
ARGS = {"n_paths": "100", "method": "block", "block": "2", "seed": "17"}


def make_run(root, *, last=110, kind="backtest"):
    """100 -> 90 -> 72 -> last. Penurunan setelah dua trade pertama adalah 28%."""
    record = {
        "id": "T000001",
        "strategy": NAME,
        "n_tests": 1,
        "kind": kind,
        "touches_holdout": False,
        "initial_equity": 100,
        "n_trades": 3,
        "total_cost": 3,
        "verdict": "BELUM LAYAK",
        "metrics": {"final_equity": last, "net_return_pct": last - 100},
        "risk": {"max_drawdown": 0.15, "max_consecutive_losses": 2},
        "data_start": "2024-01-01 00:00",
        "data_end": "2024-01-04 00:00",
    }
    times = [T0 + i * DAY - HOUR for i in (1, 2, 3)]
    trades = pd.DataFrame(0.0, columns=list(TRADE_COLUMNS), index=range(3))
    trades["net_pnl"] = [-10, -18, last - 72]
    trades["fees"] = 1.0
    trades["signal_time"] = [t - 2 * HOUR for t in times]
    trades["entry_time"] = [t - HOUR for t in times]
    trades["exit_time"] = times
    trades["equity_before"] = [100, 90, 72]
    if kind == "walk_forward":
        trades["fold"] = 0
    equity = pd.DataFrame({"time_ms": times, "equity": [90, 72, last]})
    archive.save_run(root, record, trades, equity)
    return record


@pytest.fixture
def catalog(tmp_path):
    return stv.build_catalog(records=[make_run(tmp_path)])


def test_curve_wita_and_past_only(tmp_path):
    def curve(last):
        path = tmp_path / str(last)
        record = make_run(path, last=last, kind="walk_forward")
        return rv.equity_chart(stv.build_catalog(records=[record]), NAME, path)

    first, other = curve(110), curve(36)
    assert first["time"][0] == "2024-01-01 08:00:00"
    assert first["equity"] == [100, 90, 72, 110]
    assert first["drawdown"] == pytest.approx([0, 10, 28, 0])
    assert first["drawdown"][:-1] == other["drawdown"][:-1]
    assert other["drawdown"][-1] == 64
    assert "gabungan jendela uji" in first["note"] and "titik harian UTC" in first["note"]


def test_latest_only(tmp_path):
    old = make_run(tmp_path)
    catalog = stv.build_catalog(records=[old, dict(old, id="T000002")])
    assert not rv.archived_names(catalog, tmp_path)
    for view in (
        rv.equity_chart(catalog, NAME, tmp_path),
        rv.monte_carlo_view(catalog, NAME, runs_root=tmp_path, **ARGS),
    ):
        assert not view["available"]
        assert "--rearchive T000002" in view["message"]
    assert not rv.equity_chart(catalog, "unknown", tmp_path)["available"]


@pytest.mark.parametrize("error", ["holdout", "mismatch", "corrupt", "invalid_id"])
def test_fail_closed(tmp_path, error):
    record = make_run(tmp_path)
    if error == "holdout":
        path = tmp_path / record["id"] / archive.META_FILE
        meta = json.loads(path.read_text(encoding="utf-8"))
        meta["touches_holdout"] = True
        path.write_text(json.dumps(meta), encoding="utf-8")
    if error == "mismatch":
        record["n_trades"] += 1
    if error == "corrupt":
        (tmp_path / record["id"] / "equity.parquet").write_bytes(b"rusak")
    if error == "invalid_id":
        record["id"] = "../../xxx"
    catalog = stv.build_catalog(records=[record])
    for view in (
        rv.equity_chart(catalog, NAME, tmp_path),
        rv.monte_carlo_view(catalog, NAME, runs_root=tmp_path, **ARGS),
    ):
        assert not view["available"] and set(view) == {"available", "message"}
        assert str(tmp_path) not in view["message"]


@pytest.mark.parametrize(
    "filename,column,stamp",
    [
        (archive.TRADES_FILE, "exit_time", PROJECT_HOLDOUT.start_ms),
        (archive.EQUITY_FILE, "time_ms", T0 + 3 * DAY),
    ],
)
def test_invalid_times_hide_both_views(tmp_path, catalog, filename, column, stamp):
    """Ubah waktu sintetis dan cocokkan juga checksum agar penolakan benar-benar karena waktu."""
    folder = tmp_path / "T000001"
    path = folder / filename
    frame = pd.read_parquet(path)
    frame.loc[len(frame) - 1, column] = stamp
    frame.to_parquet(path, index=False)
    path_meta = folder / archive.META_FILE
    meta = json.loads(path_meta.read_text(encoding="utf-8"))
    meta["sha256"][filename] = hashlib.sha256(path.read_bytes()).hexdigest()
    path_meta.write_text(json.dumps(meta), encoding="utf-8")
    for view in (
        rv.equity_chart(catalog, NAME, tmp_path),
        rv.monte_carlo_view(catalog, NAME, runs_root=tmp_path, **ARGS),
    ):
        assert view["available"] is False and set(view) == {"available", "message"}
        assert not any(c.isdigit() for c in view["message"])


def test_old_schema_shows_rearchive_command(tmp_path, catalog):
    """Skema pertama belum menyimpan rentang, tetapi petunjuk perbaikan harus tetap muncul."""
    path = tmp_path / "T000001" / archive.META_FILE
    meta = json.loads(path.read_text(encoding="utf-8"))
    meta["schema_version"] = 1
    del meta["data_start"], meta["data_end"]
    path.write_text(json.dumps(meta), encoding="utf-8")
    for view in (
        rv.equity_chart(catalog, NAME, tmp_path),
        rv.monte_carlo_view(catalog, NAME, runs_root=tmp_path, **ARGS),
    ):
        assert view["available"] is False and set(view) == {"available", "message"}
        assert "skema lama" in view["message"]
        assert "--rearchive T000001 --overwrite-archive" in view["message"]


@pytest.mark.parametrize(
    "key,value",
    [
        ("n_paths", "99"),
        ("n_paths", "100001"),
        ("n_paths", "100.5"),
        ("n_paths", -100),
        ("seed", "-2"),
        ("seed", "2e3"),
        ("seed", False),
        ("seed", ""),
        ("method", "xyz"),
        ("block", "0"),
        ("block", "4"),
        ("block", "x"),
        ("block", 1.2),
    ],
)
def test_invalid_input(catalog, tmp_path, key, value):
    view = rv.monte_carlo_view(catalog, NAME, runs_root=tmp_path, **{**ARGS, key: value})
    assert not view["available"] and view["message"]


def test_max_cells(catalog, tmp_path, monkeypatch):
    monkeypatch.setattr(mc, "MAX_CELLS", 300)
    out = rv.monte_carlo_view(catalog, NAME, runs_root=tmp_path, **dict(ARGS, n_paths=101))
    assert "100" in out["message"]


@pytest.mark.parametrize("method", ["iid", "block"])
def test_deterministic_and_manual(catalog, tmp_path, method):
    assert rv.archived_names(catalog, tmp_path) == [NAME]
    assert rv.block_text(catalog, NAME) == "1"
    args = dict(ARGS, method=method)
    out = rv.monte_carlo_view(catalog, NAME, runs_root=tmp_path, **args)
    assert out["available"]
    assert out == rv.monte_carlo_view(catalog, NAME, runs_root=tmp_path, **args)
    json.dumps(out, allow_nan=False)
    assert out["fan"]["actual"] == pytest.approx([0, -10, -28, 10])
    assert out["rows"][1]["asli"].startswith("28,00%")
    assert "15,0%" in out["probabilities"][1]["peristiwa"]
    assert "2 trade" in out["probabilities"][2]["peristiwa"]
    assert len(out["warnings"]) == 2
    assert "3,00 USDT" in out["source"] and "1 pengujian strategi" in out["source"]
    assert "seed 17" in out["settings"]
    # Kesimpulan: 3 trade dan strategi belum layak, dan angkanya sama dengan tabel di bawahnya.
    assert out["headline"].endswith("jadi tidak ada angka di sini yang menjadi bukti untung.")
    topics = {row["topik"]: row["isi"] for row in out["conclusion"]}
    assert list(topics) == ["Hasil akhir", "Drawdown terdalam", "Rugi beruntun", "Urutan asli", "Catatan"]
    assert f"Nilai tengah {out['rows'][0]['p50']}" in topics["Hasil akhir"]
    assert out["probabilities"][0]["peluang"] in topics["Hasil akhir"]
    assert "Batas kill switch 15,0%" in topics["Drawdown terdalam"] and "28,00%" in topics["Urutan asli"]
    assert "Hanya 3 trade" in topics["Catatan"]
    assert ("Metode per trade" in topics["Catatan"]) == (method == "iid")
    # Sebaran hasil akhir: area merah sama dengan peluang rugi di tabel, dan tiap jalur terhitung tepat sekali.
    spread = out["distribution"]
    assert sum(spread["count"]) == 100 and len(spread["edges"]) == len(spread["count"]) + 1
    assert stv.percent(spread["loss_pct"], 1) == out["probabilities"][0]["peluang"]
    analysis = {row["topik"]: row for row in out["analysis"]}
    assert analysis["Area hijau"]["area"] == "hijau" and analysis["Area merah"]["area"] == "merah"
    assert out["probabilities"][0]["peluang"] in analysis["Area merah"]["isi"]
    assert 1 <= len(out["paths"]["paths"]) <= mc.SAMPLE_PATHS
    assert out["paths"]["trade"] == out["fan"]["trade"]


def test_no_risk(tmp_path):
    record = make_run(tmp_path)
    del record["risk"]
    out = rv.monte_carlo_view(stv.build_catalog(records=[record]), NAME, runs_root=tmp_path, **ARGS)
    assert [p["peluang"] for p in out["probabilities"][1:]] == ["-", "-"]
    assert out["probabilities"][0]["peluang"].endswith("%")


@pytest.mark.parametrize("dd,streak", [(None, 2), (10, None), (None, None)])
def test_limits_independent(dd, streak):
    result = mc.simulate([-0.1, -0.2], n_paths=100)
    s = mc.summary(result, dd_limit_pct=dd, loss_streak_limit=streak)
    assert s["prob_dd_limit_pct"] == (100 if dd else None)
    assert s["prob_streak_limit_pct"] == (100 if streak else None)
