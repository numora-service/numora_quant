"""Teks dan titik grafik sub-tab Portofolio. Tanpa dua kandidat, tidak ada angka gabungan."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import portfolio as pf
from . import strategy_view as stv
from .checklist import VERDICT_OK


def _weight_rows(selection: pf.Candidates, result: pf.Portfolio) -> list[dict[str, str]]:
    """Trade dan biaya milik catatan asal utuh, bukan transaksi portofolio baru."""
    weights = stv.opacities(result.weights.tolist())
    risks = stv.opacities([stv.number(v) for v in result.contributions.tolist()])
    rows = []
    for i, name in enumerate(result.weights.index):
        record = selection.records[name]
        rows.append(
            {
                "name": name,
                "id": record["id"],
                "weight": stv.rate(float(result.weights[name])),
                "weight_opacity": weights[i],
                "risk": stv.rate(float(result.contributions[name])),
                "risk_opacity": risks[i],
                "trades": stv.whole(record.get("n_trades")),
                "cost": stv.num(record.get("total_cost")),
            }
        )
    return rows


def _curve(daily: pd.Series) -> dict[str, list[Any]]:
    """Indeks 100 saat mulai. Titik berikutnya pada batas akhir hari UTC, pukul 08.00 WITA."""
    dates = daily.index + pd.Timedelta(days=1)
    times = dates.insert(0, daily.index[0]).tz_convert("Asia/Makassar")
    return {
        "time": times.strftime("%Y-%m-%d %H:%M").tolist(),
        "index": (100 * np.r_[1.0, (1 + daily).cumprod().to_numpy()]).tolist(),
    }


def portfolio_view(
    catalog: Mapping[str, Any], method: str = "equal", runs_root: str | Path | None = None
) -> dict[str, Any]:
    """Bangun tampilan dari katalog Strategy dan arsipnya, tanpa pengujian atau pemeringkatan ulang."""
    selected = pf.select_candidates(catalog, runs_root)
    can_choose = len(selected.records) >= 2
    view: dict[str, Any] = {
        "can_choose": can_choose,
        "available": False,
        "message": "",
        "excluded": selected.excluded,
        "rows": [],
        "summary": {},
        "warnings": [],
        "curve": {},
    }
    if not can_choose:
        if not selected.records and not any(r["verdict"] == VERDICT_OK for r in selected.excluded):
            view["message"] = "Belum ada strategi berputusan LAYAK. "
        view["message"] += (
            "Portofolio baru dihitung setelah minimal dua strategi lolos checklist dan punya arsip yang sah."
        )
        return view
    try:
        result = pf.calculate(selected.returns, method)
    except pf.PortfolioError as exc:
        view["message"] = str(exc)
        return view
    except (ArithmeticError, ValueError, np.linalg.LinAlgError):
        view["message"] = "Pembobotan gagal. Periksa data harian dan metode yang dipilih."
        return view
    curve = _curve(result.daily)
    view.update(
        available=True,
        rows=_weight_rows(selected, result),
        warnings=result.warnings,
        curve=curve,
        summary={
            "days": stv.whole(len(result.daily)),
            "period": f"{curve['time'][0]} sampai {curve['time'][-1]} WITA",
            "volatility": stv.rate(result.annual_volatility),
            "drawdown": stv.rate(result.drawdown),
            "tests": stv.whole(catalog.get("total_tests")),
        },
    )
    return view
