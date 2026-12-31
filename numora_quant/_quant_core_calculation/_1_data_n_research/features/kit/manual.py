"""Pembangkit `docs/INDICATOR_MANUAL.md` dari docstring kit indikator.

Manual TIDAK ditulis tangan: tiap entri dibaca dari docstring fungsi itu sendiri, jadi manual tidak bisa
ketinggalan dari kode. Setelah mengubah atau menambah fungsi kit, bangkitkan ulang:

    python -m numora_quant._quant_core_calculation._1_data_n_research.features.kit.manual

Tes (`test_indicator_kit_manual.py`) menolak bila berkas di `docs/` tidak sama dengan hasil pembangkit, bila ada
fungsi publik tanpa bagian wajib, atau bila ada blok `Contoh:` yang tidak bisa dijalankan.

Bentuk docstring yang dibaca (urutan bebas, `Catatan:` boleh tidak ada):

    Ringkasan satu atau dua kalimat.

    Pine: `nama.di.pine(...)`

    Args:
        nama: Penjelasan.

    Returns:
        Penjelasan.

    Contoh:
        kode yang bisa dijalankan

    Catatan:
        - butir
"""

from __future__ import annotations

import inspect
import sys
import textwrap
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import barstate, color, inputs, ta, timeframe
from . import script as _script

SECTIONS = ("Pine", "Args", "Returns", "Contoh", "Catatan")
REQUIRED = ("Pine", "Args", "Returns", "Contoh")
MANUAL_PATH = Path(__file__).resolve().parents[5] / "docs" / "INDICATOR_MANUAL.md"
DRAW = ("plot", "hline", "fill", "bgcolor", "plotshape", "box", "line", "label", "polyline")


@dataclass(frozen=True)
class Entry:
    """Satu entri manual: nama tampil (mis. `ta.sma`), fungsinya, dan bagian docstring yang sudah dipisah."""

    name: str
    function: Callable[..., Any]
    summary: str
    parts: dict[str, str]

    @property
    def pine(self) -> str:
        return self.parts.get("Pine", "").strip()

    @property
    def example(self) -> str:
        return textwrap.dedent(self.parts.get("Contoh", "")).strip("\n")


def parse(name: str, function: Callable[..., Any]) -> Entry:
    """Pisahkan docstring `function` menjadi ringkasan dan bagian-bagiannya."""
    text = inspect.getdoc(function) or ""
    summary: list[str] = []
    parts: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        head = line.split(":", 1)[0]
        if head in SECTIONS and not line.startswith(" "):
            current = head
            parts[current] = [line.split(":", 1)[1].strip()] if head == "Pine" else []
            continue
        if current is None:
            summary.append(line)
        else:
            parts[current].append(line)
    joined = {key: "\n".join(lines).strip("\n") for key, lines in parts.items()}
    return Entry(name, function, " ".join(part.strip() for part in summary if part.strip()), joined)


def _public(module: Any) -> list[str]:
    return [name for name in module.__all__ if inspect.isfunction(getattr(module, name))]


def entries() -> dict[str, list[Entry]]:
    """Semua entri manual, per kelompok, dalam urutan tampil."""
    groups: dict[str, list[Entry]] = {
        "Deklarasi dan isian": [
            parse("indicator", _script.indicator),
            *(parse(f"inputs.{name}", getattr(inputs, name)) for name in ("int", "float", "bool")),
            parse("run", _script.run),
        ],
        "Gambar": [parse(f"s.{name}", getattr(_script.Script, name)) for name in DRAW],
        "ta": [parse(f"ta.{name}", getattr(ta, name)) for name in _public(ta)],
        "barstate": [parse(f"barstate.{name}", getattr(barstate, name)) for name in _public(barstate)],
        "timeframe": [parse(f"timeframe.{name}", getattr(timeframe, name)) for name in _public(timeframe)],
        "color": [parse(f"color.{name}", getattr(color, name)) for name in ("new", "rgb", "where")],
    }
    return groups


def _signature(entry: Entry) -> str:
    pieces: list[str] = []
    star = False
    for parameter in inspect.signature(entry.function).parameters.values():
        if parameter.name == "self":
            continue
        if parameter.kind is inspect.Parameter.KEYWORD_ONLY and not star:
            pieces.append("*")
            star = True
        if parameter.default is inspect.Parameter.empty:
            pieces.append(parameter.name)
        else:
            pieces.append(f"{parameter.name}={parameter.default!r}")
    return f"{entry.name}({', '.join(pieces)})"


def _arguments(text: str) -> list[str]:
    """Bagian `Args:` menjadi butir Markdown. Baris lanjutan (menjorok lebih dalam) disambung ke butirnya."""
    items: list[str] = []
    for line in textwrap.dedent(text).splitlines():
        if not line.strip():
            continue
        if line.startswith(" ") and items:
            items[-1] += " " + line.strip()
            continue
        name, _, rest = line.partition(":")
        items.append(f"- `{name.strip()}`: {rest.strip()}")
    return items


def _paragraph(text: str) -> str:
    return " ".join(line.strip() for line in textwrap.dedent(text).splitlines() if line.strip())


def _notes(text: str) -> list[str]:
    items: list[str] = []
    for line in textwrap.dedent(text).splitlines():
        if not line.strip():
            continue
        if line.lstrip().startswith("- "):
            items.append(line.strip())
        elif items:
            items[-1] += " " + line.strip()
        else:
            items.append("- " + line.strip())
    return items


def _entry_markdown(entry: Entry) -> list[str]:
    lines = [f"### {entry.name}()", "", entry.summary, "", "Sintaks:", "", "```python", _signature(entry), "```", ""]
    arguments = _arguments(entry.parts.get("Args", ""))
    if arguments:
        lines += ["Argumen:", "", *arguments, ""]
    lines += [f"Hasil: {_paragraph(entry.parts.get('Returns', ''))}", ""]
    lines += ["Contoh:", "", "```python", entry.example, "```", ""]
    notes = _notes(entry.parts.get("Catatan", ""))
    if notes:
        lines += ["Catatan:", "", *notes, ""]
    lines += [f"Padanan Pine: {entry.pine}", ""]
    return lines


def _prose(name: str) -> str:
    """Teks tetap manual (pembuka dan penutup), disimpan di samping file ini supaya tabelnya mudah dibaca."""
    return (Path(__file__).resolve().parent / name).read_text(encoding="utf-8")


def render() -> str:
    """Seluruh isi manual sebagai teks Markdown."""
    groups = entries()
    lines = [_prose("manual_intro.md").rstrip("\n"), "", "## Daftar isi referensi", ""]
    for group, items in groups.items():
        lines.append(f"- {group}: " + ", ".join(f"`{entry.name}`" for entry in items))
    lines.append("")
    for group, items in groups.items():
        lines += [f"## Referensi: {group}", ""]
        for entry in items:
            lines += _entry_markdown(entry)
    lines += ["## Tabel Pine ke Numora", "", "| Pine | Numora |", "| --- | --- |"]
    for items in groups.values():
        for entry in items:
            lines.append(f"| {entry.pine.replace('|', '/')} | `{entry.name}` |")
    lines.append("")
    quoted = {
        name: ", ".join(f'`"{item}"`' for item in getattr(_script, name.upper()))
        for name in (
            "plot_styles",
            "line_styles",
            "extends",
            "xlocs",
            "shapes",
            "locations",
            "sizes",
            "label_styles",
            "ylocs",
        )
    }
    lines.append(_prose("manual_outro.md").format(max_objects=_script.MAX_OBJECTS, **quoted).rstrip("\n"))
    return "\n".join(lines) + "\n"


def main(arguments: list[str] | None = None) -> int:
    """Tulis manual ke `docs/INDICATOR_MANUAL.md`. Dengan `--check`: hanya periksa, keluar 1 bila berbeda."""
    arguments = sys.argv[1:] if arguments is None else arguments
    text = render()
    if "--check" in arguments:
        same = MANUAL_PATH.exists() and MANUAL_PATH.read_text(encoding="utf-8") == text
        print("Manual sudah sinkron." if same else f"Manual TIDAK sinkron. Jalankan ulang tanpa --check: {MANUAL_PATH}")
        return 0 if same else 1
    MANUAL_PATH.write_text(text, encoding="utf-8")
    print(f"Manual ditulis: {MANUAL_PATH} ({len(text.splitlines())} baris)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
