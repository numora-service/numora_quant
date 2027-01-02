"""Hitung mundur candle di chart live Execution: kapan dinyalakan, saklarnya, dan kode chart-nya.

Tanpa server dan tanpa jaringan. Angka hitung mundurnya sendiri dihitung browser (assets/numora_live_chart.js);
di sini diperiksa bahwa Python hanya menyalakannya untuk sesi yang prosesnya hidup, dan rumusnya lewat node bila ada.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from numora_quant._quant_core_calculation._4_execution_n_paper_trade import session_view as sv
from numora_quant._quant_core_visual._4_execution_n_paper_trade import index as page
from numora_quant._quant_core_visual._4_execution_n_paper_trade.tests.test_execution_indicators import (  # noqa: F401
    recorded,
    sent,
    state,
)

CHART_JS = Path(__file__).resolve().parents[4] / "assets" / "numora_live_chart.js"


def test_countdown_is_on_only_while_the_session_process_runs(state, monkeypatch):  # noqa: F811
    obj, folder = state
    call, payload = sent(obj._refresh(full=True))
    assert call == "setData" and payload["countdown"] is False  # sesi rekaman sudah selesai: tidak ada candle berjalan
    monkeypatch.setattr(sv, "_health", lambda live, beat_age: sv.HEALTH_RUNNING)
    call, payload = sent(obj._refresh())
    assert call == "update" and payload["countdown"] is True  # ikut tiap kiriman, jadi sesi yang mati segera padam
    monkeypatch.setattr(sv, "_health", lambda live, beat_age: sv.HEALTH_STALE)
    call, payload = sent(obj._refresh())
    assert payload["countdown"] is False  # denyut usang: data tidak lagi mengikuti pasar


def test_countdown_switch_turns_it_off_and_rebuilds_the_chart(state, monkeypatch):  # noqa: F811
    obj, folder = state
    monkeypatch.setattr(sv, "_health", lambda live, beat_age: sv.HEALTH_RUNNING)
    call, payload = sent(obj._refresh(full=True))
    assert payload["countdown"] is True and payload["chart_seconds"] == 5 * 60  # timeframe chart ikut terkirim
    call, payload = sent(obj.set_flag("Show_Countdown", False))
    assert call == "setData" and payload["countdown"] is False
    call, payload = sent(obj.set_flag("Show_Countdown", True))
    assert payload["countdown"] is True


def test_settings_card_has_the_countdown_switch():
    text = str(page._chart_settings())
    assert "Hitung mundur candle" in text and "Mengikuti timeframe chart" in text


def test_chart_code_attaches_the_countdown_to_the_price_axis():
    code = CHART_JS.read_text(encoding="utf-8")
    for needle in (
        "countdownPrimitive(held)",
        "priceAxisViews",
        "payload.countdown",
        "countdownSeconds: countdownSeconds",
    ):
        assert needle in code


@pytest.mark.skipif(shutil.which("node") is None, reason="node tidak terpasang")
def test_countdown_formula_follows_the_chart_timeframe():
    open_time = 1_798_819_200  # kelipatan 900 detik
    cases = [
        (900, open_time, open_time + 10, "14:50"),
        (900, open_time, open_time, "15:00"),
        (900, open_time, open_time + 899.6, "00:01"),
        (900, open_time, open_time + 905, "14:55"),  # candle baru belum punya transaksi: hitung candle saat ini
        (900, open_time, open_time + 1800, ""),  # candle terakhir sudah lama: bukan data saat ini
        (60, open_time, open_time - 3, "01:00"),  # jam komputer sedikit tertinggal dari bursa
        (60, open_time, open_time - 30, ""),
        (2700, open_time, open_time + 60, "44:00"),  # 45 menit
        (3600, open_time, open_time + 1, "59:59"),
        (14400, open_time, open_time + 5, "03:59:55"),  # di atas satu jam: jam ikut ditulis
        (86400, open_time, open_time + 86399, "00:00:01"),
        (60, None, open_time, ""),
    ]
    script = (
        "global.window = {}; global.document = {};"
        f"require({json.dumps(str(CHART_JS))});"
        "const N = window.NumoraLive;"
        f"const cases = {json.dumps(cases)};"
        "console.log(JSON.stringify(cases.map(c => N.countdownText(N.countdownSeconds(c[0], c[1], c[2]), c[0]))));"
    )
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60, check=True)
    assert json.loads(done.stdout) == [case[3] for case in cases]
