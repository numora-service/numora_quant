"""Tata letak profil chart Research supaya TPO / VP / Delta tidak menempel di atas candle.

VP dan Delta di kiri candle, TPO di kanan candle. Semua ukuran = pecahan lebar segmen.
Mode ditentukan per daftar hasil:
  "candle"  : satu candle per segmen (chart jam / menit); profil masih di dalam slot candle itu.
  "outside" : segmen berisi banyak candle dan tidak berdempetan; profil di luar candle session.
  "inside"  : beberapa session berdempetan; profil di tepi session masing-masing agar tidak
              menimpa session tetangga.
"""
import pandas as pd

BODY = 0.06          # setengah lebar body candle kurus (chart tanpa footprint)
FOOTPRINT = 0.30     # setengah lebar footprint per candle (sama dengan Footprint_Figure)


def mode_of(results: list, segment_minutes: float, candle_minutes: float) -> str:
    if segment_minutes <= candle_minutes * 1.5:
        return "candle"
    starts = sorted(pd.to_datetime(r["Anchor_Time"]) for r in results)
    close = any((b - a).total_seconds() / 60.0 < segment_minutes * 1.8 for a, b in zip(starts, starts[1:]))
    return "inside" if close else "outside"


def boxes(panels, merge: bool, mode: str, footprint: bool = False) -> dict:
    """{panel: (mulai, lebar, garis dari, garis sampai)}, relatif ke waktu awal segmen."""
    left = [p for p in ("delta", "vp") if p in panels]
    merge = merge and len(left) == 2
    out = {}
    if mode == "candle":
        # tanpa footprint jaraknya sama dengan chart bentuk candle di Machine Learning
        clear = FOOTPRINT + 0.01 if footprint else BODY + 0.04
        start, end = -0.47, -clear
        right = (clear, 0.47)
    elif mode == "outside":
        start, end = (-0.37 if len(left) == 2 else -0.22), -0.02
        right = (1.02, 1.37)
    else:
        start, end = 0.0, (0.35 if len(left) == 2 else 0.25)
        right = (0.65, 0.99)
    room = end - start
    if len(left) == 2:
        first = room * (0.43 if merge else 0.47)
        spans = {"delta": (start, first), "vp": (start + room * (0.43 if merge else 0.53), room - room * (0.43 if merge else 0.53))}
    else:
        spans = {name: (start, room) for name in left}
    for name, (x, width) in spans.items():
        if mode == "candle":
            lines = (x, -(FOOTPRINT if footprint else BODY))     # garis menempel candle
        else:
            lines = (x, 1.0)
        out[name] = (x, width, *lines)
    if "tpo" in panels:
        x, stop = right
        first_line = (FOOTPRINT if footprint else BODY) if mode == "candle" else 0.0
        out["tpo"] = (x, stop - x, first_line, stop)
    return out


def placer(name: str, panels, merge: bool, mode: str, footprint: bool = False):
    """Fungsi (awal segmen, menit segmen) -> (kiri, lebar ms, garis dari, garis sampai)."""
    x, width, line_from, line_to = boxes(panels, merge, mode, footprint)[name]

    def place(anchor, segment_minutes: float):
        seg = pd.Timedelta(minutes=float(segment_minutes))
        return (anchor + seg * x, width * float(segment_minutes) * 60000.0,
                anchor + seg * line_from, anchor + seg * line_to)

    return place
