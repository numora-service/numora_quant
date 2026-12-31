"""Ubah hasil skrip (`ScriptResult`) menjadi kiriman JSON untuk chart: waktu dalam detik, hanya candle di layar.

Dipakai `sim_view.build`. Tidak menghitung apa pun; hanya memotong ke jendela layar dan menyusun bentuknya.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from .script import ScriptResult

Row = dict[str, Any]
OBJECTS = ("boxes", "lines", "labels", "polylines")


def _empty() -> Row:
    return {
        "bgcolors": [],
        "fills": [],
        "hlines": [],
        "shapes": [],
        "boxes": [],
        "lines": [],
        "labels": [],
        "polylines": [],
    }


def _first_color(paint: Any, fallback: str) -> str:
    if isinstance(paint, str):
        return paint
    return next((item for item in paint if item is not None), fallback)


def _plot(plot: Row, seconds: np.ndarray, positions: np.ndarray, fallback: str) -> Row:
    paint = plot["color"]
    data: list[Row] = []
    for position, time in zip(positions, seconds, strict=True):
        value = plot["values"][position]
        tint = paint if isinstance(paint, str) else paint[position]
        if not math.isfinite(value) or tint is None:
            data.append({"time": int(time)})
            continue
        point: Row = {"time": int(time), "value": round(float(value), 6)}
        if not isinstance(paint, str):
            point["color"] = tint
        data.append(point)
    return {
        "title": plot["title"],
        "style": plot["style"],
        "line_style": plot["linestyle"],
        "width": plot["linewidth"],
        "base": plot["histbase"],
        "overlay": plot["overlay"],
        "color": _first_color(paint, fallback),
        "data": data,
    }


def _fill(fill: Row, result: ScriptResult, seconds: np.ndarray, positions: np.ndarray) -> Row:
    if fill["kind"] == "hline":
        first, second = result.hlines[fill["a"]]["price"], result.hlines[fill["b"]]["price"]
        return {"band": [min(first, second), max(first, second)], "color": fill["color"]}
    upper, lower = result.plots[fill["a"]]["values"], result.plots[fill["b"]]["values"]
    paint = fill["color"]
    points: list[Row | None] = []
    for position, time in zip(positions, seconds, strict=True):
        tint = paint if isinstance(paint, str) else paint[position]
        if tint is None or not (math.isfinite(upper[position]) and math.isfinite(lower[position])):
            points.append(None)  # isi terputus di candle ini
            continue
        points.append(
            {
                "time": int(time),
                "a": round(float(upper[position]), 6),
                "b": round(float(lower[position]), 6),
                "color": tint,
            }
        )
    return {"points": points}


def to_chart(result: ScriptResult, keep: np.ndarray, *, fallback_color: str = "#2962FF") -> Row:
    """Kiriman chart untuk satu skrip.

    Args:
        result: Hasil `script.run`.
        keep: Deret benar/salah sepanjang tabel candle: candle mana yang tampil di layar.
        fallback_color: Warna keterangan bila plot diwarnai per candle dan semuanya kosong.

    Returns:
        `{"plots": [...], "price": gambar di panel harga, "own": gambar di panel sendiri, "counts": jumlah tiap
        jenis gambar}`. Waktu dalam detik (UTC). Objek yang seluruhnya di luar layar dibuang.
    """
    keep = np.asarray(keep, dtype=bool)
    positions = np.flatnonzero(keep)
    seconds = result.times[positions] // 1000
    out: Row = {"plots": [], "price": _empty(), "own": _empty()}
    if len(positions) == 0:
        out["counts"] = {}
        return out
    start, end = int(result.times[positions[0]]), int(result.times[positions[-1]])
    shown = {int(time) for time in result.times[positions]}

    def pane(item: Row) -> Row:
        return out["price"] if item["overlay"] else out["own"]

    out["plots"] = [_plot(plot, seconds, positions, fallback_color) for plot in result.plots]
    for line in result.hlines:
        pane(line)["hlines"].append(
            {
                "price": line["price"],
                "title": line["title"],
                "color": line["color"],
                "style": line["linestyle"],
                "width": line["linewidth"],
            }
        )
    for fill in result.fills:
        pane(fill)["fills"].append(_fill(fill, result, seconds, positions))
    for layer in result.bgcolors:
        pane(layer)["bgcolors"].extend(
            {"time": int(time), "color": layer["colors"][position]}
            for position, time in zip(positions, seconds, strict=True)
            if layer["colors"][position] is not None
        )
    for shape in result.shapes:
        points = [{**point, "time": point["time"] // 1000} for point in shape["points"] if point["time"] in shown]
        if points:
            pane(shape)["shapes"].append(
                {name: shape[name] for name in ("style", "location", "text", "textcolor", "size")} | {"points": points}
            )
    for box in result.boxes:
        left, right = box["left"], box["right"]
        if (right < start and box["extend"] not in ("right", "both")) or (
            left > end and box["extend"] not in ("left", "both")
        ):
            continue
        body = {name: value for name, value in box.items() if name != "overlay"}
        pane(box)["boxes"].append({**body, "left": left // 1000, "right": right // 1000})
    for line in result.lines:
        low, high = min(line["x1"], line["x2"]), max(line["x1"], line["x2"])
        if line["extend"] == "none" and (high < start or low > end):
            continue
        body = {name: value for name, value in line.items() if name != "overlay"}
        pane(line)["lines"].append({**body, "x1": line["x1"] // 1000, "x2": line["x2"] // 1000})
    for label in result.labels:
        if not start <= label["x"] <= end + (end - start):  # label boleh sedikit di kanan candle terakhir
            continue
        body = {name: value for name, value in label.items() if name != "overlay"}
        pane(label)["labels"].append({**body, "x": label["x"] // 1000})
    for poly in result.polylines:
        xs = [point[0] for point in poly["points"]]
        if max(xs) < start or min(xs) > end:
            continue
        body = {name: value for name, value in poly.items() if name not in ("overlay", "points")}
        pane(poly)["polylines"].append({**body, "points": [[x // 1000, y] for x, y in poly["points"]]})
    out["counts"] = {
        name: len(out["price"][name]) + len(out["own"][name]) for name in out["price"] if name != "bgcolors"
    } | {"bgcolors": len(out["price"]["bgcolors"]) + len(out["own"]["bgcolors"]), "plots": len(out["plots"])}
    return out


__all__ = ["to_chart"]
