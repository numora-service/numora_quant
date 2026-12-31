"""Kurva modal dan simulasi dari arsip terakhir di Detail, tanpa mencari hasil terbaik.

Monte Carlo mengacak ulang trade tersimpan. Tidak menjalankan backtest, menulis ke tracker,
atau menambah jumlah pengujian. Halaman tidak membuka data pasar atau arsip holdout.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

from . import archive
from . import monte_carlo as mc
from . import strategy_view as stv
from .checklist import VERDICT_OK
from .tracker import KIND_WALK_FORWARD

Catalog = Mapping[str, Any]
Row = dict[str, Any]
Root = str | Path | None
WITA = ZoneInfo("Asia/Makassar")


class _ViewError(ValueError):
    """Pesan aman untuk layar, tanpa nama folder lokal atau isi catatan rusak."""


def _record(catalog: Catalog, name: str) -> Row:
    """Ambil catatan yang juga dipakai Detail, bukan arsip terbaru di disk."""
    for entry in catalog.get("entries", []):
        if entry["name"] == name:
            record = entry.get("record")
            if isinstance(record, dict) and record.get("touches_holdout") is False:
                return record
            break
    raise _ViewError("Belum ada hasil historis yang bisa ditampilkan untuk strategi ini.")


def archived_names(catalog: Catalog, runs_root: Root = None) -> list[str]:
    """Daftar pilihan Risk. Berkas diperiksa lengkap saat dibaca, bukan saat menyusun menu."""
    found = []
    for entry in catalog.get("entries", []):
        record = entry.get("record")
        if not record or record.get("touches_holdout") is not False:
            continue
        try:
            if archive.has_run(runs_root or archive.DEFAULT_RUNS_ROOT, record.get("id")):
                found.append(entry["name"])
        except (archive.ArchiveError, OSError):
            continue
    return found


def block_text(catalog: Catalog, name: str) -> str:
    """Panjang blok awal dalam trade, diturunkan dari jumlah trade tersimpan."""
    if not name:
        return ""
    count = _record(catalog, name).get("n_trades")
    return str(mc.default_block(count)) if isinstance(count, int) and 0 < count <= stv.MAX_COUNT else "1"


def _old_schema(folder: Path) -> bool:
    """Kenali versi lama sesudah penolakan, termasuk meta yang belum mencatat rentang waktu."""
    try:
        meta = json.loads((folder / archive.META_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    version = meta.get("schema_version") if isinstance(meta, dict) else None
    return type(version) is int and 0 < version < archive.SCHEMA_VERSION


def _read(record: Row, runs_root: Root) -> archive.RunArchive:
    """Tolak arsip yang rusak, dicadangkan, atau berbeda dengan angka di Detail."""
    root = runs_root or archive.DEFAULT_RUNS_ROOT
    try:
        key = archive.validate_id(record.get("id"))
        if not archive.has_run(root, key):
            if (Path(root) / key).exists():
                raise _ViewError("Arsip tidak lengkap. Periksa berkas metadata.")
            raise _ViewError(
                f"Arsip untuk catatan {key} belum ada. Buat dengan: python scripts/run_backtest.py --rearchive {key}"
            )
        try:
            run = archive.load_run(root, key)
        except archive.ArchiveError as exc:
            if _old_schema(Path(root) / key):
                raise _ViewError(
                    f"Arsip {key} masih memakai skema lama. Buat ulang dengan: "
                    f"python scripts/run_backtest.py --rearchive {key} --overwrite-archive"
                ) from exc
            raise
        if archive.check_against_record(run.meta, record):
            raise _ViewError("Arsip tidak cocok dengan catatan pengujian. Periksa kembali arsipnya.")
        return run
    except _ViewError:
        raise
    except (archive.ArchiveError, OSError, TypeError, KeyError, ValueError, AttributeError, OverflowError) as exc:
        raise _ViewError("Arsip tidak bisa dibaca. Periksa apakah rusak atau menyentuh holdout.") from exc


def _missing(message: str) -> Row:
    return {"available": False, "message": message}


def equity_chart(catalog: Catalog, name: str, runs_root: Root = None) -> Row:
    """Titik WITA, ekuitas USDT dan penurunan (%) dari puncak yang sudah terjadi sampai titik itu."""
    try:
        record = _record(catalog, name)
    except _ViewError as exc:
        return _missing(str(exc))
    return record_equity_chart(record, runs_root)


def record_equity_chart(record: Mapping[str, Any] | None, runs_root: Root = None) -> Row:
    """Kurva modal SATU catatan (halaman Backtesting & Optimization). Catatan holdout tidak dibaca."""
    try:
        if not isinstance(record, dict) or record.get("touches_holdout") is not False:
            raise _ViewError("Belum ada hasil historis yang bisa ditampilkan untuk catatan ini.")
        run = _read(record, runs_root)
        times, values = archive.equity_points(run)
        dates = [datetime.fromtimestamp(t / 1000, WITA).strftime("%Y-%m-%d %H:%M:%S") for t in times]
        if not values or not np.all(np.isfinite(values)) or values[0] <= 0 or np.any(np.diff(times) <= 0):
            return _missing("Kurva modal tidak sah. Periksa waktu dan ekuitas di arsip.")
        peak = np.maximum.accumulate(values)
        drawdown = (peak - values) / peak * 100
        note = f"Catatan {record['id']}, titik harian UTC, waktu tampil WITA"
        if record.get("kind") == KIND_WALK_FORWARD:
            note += ", gabungan jendela uji"
        return {"available": True, "time": dates, "equity": values, "drawdown": drawdown.tolist(), "note": note + "."}
    except _ViewError as exc:
        return _missing(str(exc))
    except (OSError, ValueError, TypeError, OverflowError, KeyError):
        return _missing("Kurva modal tidak bisa dibaca. Periksa arsipnya.")


def _integer(value: object, label: str, low: int, high: int = stv.MAX_COUNT) -> int:
    """Baca angka bulat dari isian tanpa memotong pecahan atau menerima nilai logika."""
    text = str(value).strip()
    if len(text) <= 13 and text.isascii() and text.isdecimal() and low <= int(text) <= high:
        return int(text)
    raise _ViewError(f"{label} harus bilangan bulat dari {stv.whole(low)} sampai {stv.whole(high)}.")


def _tables(summary: Row) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Tingkat kepekatan dihitung dari angka sebelum pembulatan, per baris persentil dan antarpeluang."""
    rows = mc.summary_rows(summary)
    for row, metric in zip(rows, mc.METRICS, strict=True):
        values = [summary["percentiles"][metric][str(q)] for q in mc.QUANTILES]
        values.append(summary["actual"][metric])
        keys = [f"p{q}" for q in mc.QUANTILES] + ["asli"]
        for key, shade in zip(keys, stv.opacities(values), strict=True):
            row[f"{key}_opacity"] = shade
    probabilities = mc.probability_rows(summary)
    shades = stv.opacities([summary[k] for k in ("prob_loss_pct", "prob_dd_limit_pct", "prob_streak_limit_pct")])
    for row, shade in zip(probabilities, shades, strict=True):
        row["opacity"] = shade
    return rows, probabilities


def monte_carlo_view(
    catalog: Catalog,
    name: str,
    *,
    n_paths: int | str,
    method: str,
    block: int | str,
    seed: int | str,
    runs_root: Root = None,
) -> Row:
    """Acak ulang trade sesudah biaya tanpa backtest, penulisan tracker atau penambahan pengujian.

    Jalur sepanjang jumlah trade asli. Batas drawdown tersimpan sebagai pecahan dan ditampilkan dalam persen.
    """
    try:
        paths = _integer(n_paths, "Jumlah jalur", 100, 100_000)
        length = _integer(block, "Panjang blok", 1)
        rng_seed = _integer(seed, "Seed", 0)
        if method not in ("iid", "block"):
            raise _ViewError("Pilih metode acak per trade atau blok.")
        record = _record(catalog, name)
        run = _read(record, runs_root)
        n = len(run.trades)
        if not n:
            raise _ViewError("Belum ada trade tertutup untuk disimulasikan.")
        if paths * n > mc.MAX_CELLS:
            maximum = mc.MAX_CELLS // n
            if maximum < 100:
                raise _ViewError("Terlalu banyak trade untuk simulasi minimal 100 jalur.")
            raise _ViewError(f"Kurangi jumlah jalur menjadi paling banyak {stv.whole(maximum)} untuk arsip ini.")
        if method == "block" and length > n:
            raise _ViewError(f"Panjang blok tidak boleh melebihi jumlah trade ({stv.whole(n)}).")
        risk = record.get("risk")
        if not isinstance(risk, Mapping):
            risk = {}
        dd = stv.number(risk.get("max_drawdown"))
        streak = risk.get("max_consecutive_losses")
        if isinstance(streak, bool) or not isinstance(streak, int) or streak < 1:
            streak = None
        returns = mc.trade_returns(run.trades, run.meta["initial_equity"])
        with np.errstate(over="raise", invalid="raise"):
            result = mc.simulate(
                returns, n_paths=paths, method="iid" if method == "iid" else "block", block=length, seed=rng_seed
            )
            summary = mc.summary(
                result,
                dd_limit_pct=dd * 100 if dd and dd > 0 else None,
                loss_streak_limit=streak,
                actual=mc.actual_path(returns),
            )
            bands = mc.fan(result)
            original = np.concatenate(([1.0], np.cumprod(1.0 + returns)))
            bands["actual"] = ((original[np.asarray(bands["trade"], dtype=int)] - 1) * 100).tolist()
            spread = mc.distribution(result)
            sample = mc.sample_paths(result)
        rows, probabilities = _tables(summary)
        warnings = []
        if n < 30:
            warnings.append("Kurang dari 30 trade: angka belum bisa dipegang.")
        if record.get("verdict") != VERDICT_OK:
            warnings.append(
                "Strategi belum dinyatakan layak: simulasi ini mengukur risiko jalur, bukan bukti strategi untung."
            )
        tests = next(e["n_tests"] for e in catalog["entries"] if e["name"] == name)
        closing = mc.conclusion(summary, feasible=record.get("verdict") == VERDICT_OK)
        return {
            "available": True,
            "headline": closing["headline"],
            "conclusion": closing["rows"],
            "rows": rows,
            "probabilities": probabilities,
            "fan": bands,
            "distribution": spread,
            "paths": sample,
            "analysis": mc.distribution_rows(spread),
            "settings": mc.settings_text(summary),
            "warnings": warnings,
            "source": f"{name} · {record['id']} · {stv.whole(n)} trade · biaya {stv.num(run.meta['total_cost'])} USDT"
            f" · {stv.whole(tests)} pengujian strategi · {stv.whole(catalog.get('total_tests'))} pengujian total.",
        }
    except _ViewError as exc:
        return _missing(str(exc))
    except (ValueError, ArithmeticError, TypeError, KeyError, MemoryError):
        return _missing("Simulasi gagal. Periksa nilai trade dan modal arsip, atau kurangi jumlah jalur.")
