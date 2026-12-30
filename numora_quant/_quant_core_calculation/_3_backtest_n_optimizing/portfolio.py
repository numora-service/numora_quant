"""Pembobotan strategi dari return harian setelah biaya. Tidak menulis tracker atau menjalankan backtest.

Perhitungan memakai pecahan (0,01 berarti 1%). Bobot ditetapkan dari awal riwayat bersama dan baru
diterapkan sesudahnya. Pemilihan strategi berdasarkan putusan terbaru tetap bersifat retrospektif.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import leaves_list, linkage
from scipy.optimize import minimize
from scipy.spatial.distance import squareform

from . import archive
from . import strategy_view as stv
from .checklist import FAIL, VERDICT_OK
from .metrics import DAYS_PER_YEAR, max_drawdown

METHODS = {"equal": "Sama rata", "hrp": "HRP", "minimum": "Varians minimum"}
TRAIN_DAYS = 30
MIN_DAYS = TRAIN_DAYS + 2
NEAR_CORRELATION = 0.98


class PortfolioError(ValueError):
    """Data tidak cukup atau pembobotan gagal. Pesan aman untuk ditampilkan."""


@dataclass(frozen=True)
class Candidates:
    """Deret harian yang lolos, catatan sumbernya, dan alasan setiap strategi yang tidak ikut."""

    returns: pd.DataFrame
    records: dict[str, dict[str, Any]]
    excluded: list[dict[str, str]]


@dataclass(frozen=True)
class Portfolio:
    """Bobot dan kontribusi risiko masa penaksiran, serta hasil harian sesudahnya. Semua dalam pecahan."""

    weights: pd.Series
    contributions: pd.Series
    daily: pd.Series
    annual_volatility: float
    drawdown: float
    warnings: list[str]


def _reason(record: Mapping[str, Any]) -> str:
    """Sebut butir yang gagal, bukan angka kinerja strategi yang tidak layak."""
    checklist = record.get("checklist")
    items = checklist.get("items") if isinstance(checklist, Mapping) else None
    failed = (
        [
            item["name"]
            for item in items
            if isinstance(item, Mapping) and item.get("status") == FAIL and isinstance(item.get("name"), str)
        ]
        if isinstance(items, list)
        else []
    )
    return "Belum lolos: " + ", ".join(failed) + "." if failed else "Checklist belum dinyatakan lulus."


def _eligible_record(entry: Mapping[str, Any]) -> dict[str, Any]:
    """Jangan kembali ke hasil lama bila hasil historis paling baru disembunyikan dari Detail."""
    record = entry.get("record")
    labels = {stv.KIND_LABEL[k] for k in stv.RESULT_KINDS}
    latest = next((r for r in reversed(entry.get("history", [])) if r["kind"] in labels), None)
    if latest and (not record or latest["id"] != record.get("id")):
        raise PortfolioError("Hasil terakhir menyentuh holdout atau tidak memiliki tanda holdout yang sah.")
    if not isinstance(record, dict):
        raise PortfolioError("Belum ada hasil historis.")
    if record.get("kind") not in stv.RESULT_KINDS or record.get("touches_holdout") is not False:
        raise PortfolioError("Bukan hasil historis yang bebas holdout.")
    if record.get("strategy") != entry["name"]:
        raise PortfolioError("Nama strategi berbeda dari catatan.")
    return record


def _read_daily(record: Mapping[str, Any], root: str | Path) -> pd.Series:
    """Periksa kelengkapan arsip dan abaikan perubahan modal lintas jeda yang bukan return sehari."""
    try:
        key = archive.validate_id(record.get("id"))
        if not archive.has_run(root, key):
            raise PortfolioError("Arsip hasil terakhir belum ada.")
        run = archive.load_run(root, key)
        if archive.check_against_record(run.meta, record):
            raise PortfolioError("Arsip tidak cocok dengan catatan terakhir.")
        if (run.equity["equity"] <= 0).any() or not np.isfinite(run.equity["equity"]).all():
            raise PortfolioError("Modal arsip tidak sah.")
        daily = archive.daily_returns(run)
        if daily.empty or not daily.index.is_unique or not daily.index.is_monotonic_increasing:
            raise PortfolioError("Riwayat harian kosong atau tanggalnya tidak sah.")
        start = pd.Timestamp(run.meta["data_start"], tz="UTC").normalize()
        previous = daily.index.to_series().shift(1, fill_value=start - pd.Timedelta(days=1))
        return daily.loc[(daily.index - previous) == pd.Timedelta(days=1)]
    except PortfolioError:
        raise
    except (archive.ArchiveError, OSError, ArithmeticError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise PortfolioError("Arsip tidak terbaca, tidak sah, atau menyentuh holdout.") from exc


def select_candidates(catalog: Mapping[str, Any], runs_root: str | Path | None = None) -> Candidates:
    """Terima hanya hasil terakhir LAYAK di katalog Strategy. Tidak membaca arsip strategi yang ditolak."""
    series: dict[str, pd.Series] = {}
    records: dict[str, dict[str, Any]] = {}
    excluded = []
    for entry in catalog.get("entries", []):
        name = entry["name"]
        verdict = stv.EMPTY
        try:
            record = _eligible_record(entry)
            verdict = str(record.get("verdict") or stv.EMPTY)
            checklist = record.get("checklist")
            if verdict != VERDICT_OK or (isinstance(checklist, Mapping) and checklist.get("verdict") != VERDICT_OK):
                raise PortfolioError(_reason(record))
            daily = _read_daily(record, runs_root or archive.DEFAULT_RUNS_ROOT)
            if daily.empty:
                raise PortfolioError("Tidak ada return satu hari yang bisa dipakai.")
            series[name] = daily
            records[name] = record
        except PortfolioError as exc:
            excluded.append({"name": name, "verdict": verdict, "reason": str(exc)})
    return Candidates(pd.DataFrame(series), records, excluded)


def align_returns(returns: pd.DataFrame) -> pd.DataFrame:
    """Ambil irisan tanggal UTC yang lengkap, tanpa mengganti data hilang dengan nol atau meneruskan nilai."""
    if returns.shape[1] < 2:
        raise PortfolioError("Portofolio memerlukan minimal dua strategi.")
    if not returns.columns.is_unique or not isinstance(returns.index, pd.DatetimeIndex):
        raise PortfolioError("Nama strategi harus unik dan indeks harus berupa tanggal.")
    dates = pd.to_datetime(returns.index, utc=True).normalize()
    if dates.hasnans or not dates.is_unique:
        raise PortfolioError("Setiap tanggal UTC harus muncul tepat satu kali.")
    try:
        common = returns.set_axis(dates).astype(float).sort_index().dropna()
    except (TypeError, ValueError) as exc:
        raise PortfolioError("Return harian harus berupa angka.") from exc
    values = common.to_numpy()
    if not np.isfinite(values).all() or np.any(values <= -1):
        raise PortfolioError("Return harian tidak sah atau modal habis.")
    return common


def _group_variance(cov: np.ndarray, indices: np.ndarray) -> float:
    """Varians kelompok dengan bobot internal berbanding terbalik terhadap varians tiap anggota."""
    block = cov[np.ix_(indices, indices)]
    inverse = 1.0 / np.diag(block)
    weights = inverse / inverse.sum()
    return float(weights @ block @ weights)


def _hrp(cov: np.ndarray, corr: np.ndarray) -> np.ndarray:
    """HRP: jarak korelasi, tautan tunggal, urutan daun pohon, lalu pembagian dua berulang."""
    distance = np.sqrt(np.clip((1 - corr) / 2, 0, 1))
    tree = linkage(squareform(distance, checks=False), method="single")
    pending = [leaves_list(tree)]
    weights = np.ones(len(cov))
    while pending:
        group = pending.pop()
        if len(group) == 1:
            continue
        middle = len(group) // 2
        left, right = group[:middle], group[middle:]
        a, b = _group_variance(cov, left), _group_variance(cov, right)
        if a + b <= 0:
            raise PortfolioError("Risiko dua kelompok sama-sama nol. HRP tidak bisa membagi bobot.")
        weights[left] *= b / (a + b)
        weights[right] *= a / (a + b)
        pending.extend([left, right])
    return weights


def _minimum(cov: np.ndarray) -> np.ndarray:
    """Minimalkan varians tanpa bobot negatif. Skala disamakan agar toleransi tidak bergantung satuan."""
    n = len(cov)
    scaled = cov / np.diag(cov).max()
    result = minimize(
        lambda w: float(w @ scaled @ w),
        x0=np.full(n, 1.0 / n),
        jac=lambda w: 2 * scaled @ w,
        bounds=[(0.0, 1.0)] * n,
        constraints={"type": "eq", "fun": lambda w: w.sum() - 1.0, "jac": lambda w: np.ones(n)},
        method="SLSQP",
        options={"ftol": 1e-12, "maxiter": 500},
    )
    if not result.success or not np.isfinite(result.x).all() or abs(result.x.sum() - 1) > 1e-7:
        raise PortfolioError("Pencarian varians minimum tidak selesai dengan bobot yang sah.")
    weights = np.clip(result.x, 0, 1)
    return np.asarray(weights / weights.sum(), dtype=float)


def _weights(cov: np.ndarray, method: str, warnings: list[str]) -> np.ndarray:
    """Periksa matriks sebelum memilih metode. Tidak mengganti metode secara diam-diam."""
    if method not in METHODS:
        raise PortfolioError("Metode bobot tidak dikenal.")
    if not np.isfinite(cov).all():
        raise PortfolioError("Matriks kovarians tidak sah.")
    singular = np.linalg.matrix_rank(cov) < len(cov)
    if singular:
        warnings.append("Kovarians singular: sebagian deret tidak memberi informasi risiko yang berbeda.")
    sigma = np.sqrt(np.diag(cov))
    scale = np.outer(sigma, sigma)
    corr = np.divide(cov, scale, out=np.zeros_like(cov), where=scale > 0)
    if np.any(corr[np.triu_indices(len(cov), 1)] >= NEAR_CORRELATION):
        warnings.append("Korelasi mendekati 1. Beberapa strategi bergerak hampir sama.")
    if method == "equal":
        return np.full(len(cov), 1 / len(cov))
    if np.any(sigma == 0):
        raise PortfolioError("Kovarians singular: ada strategi tanpa variasi. Coba bobot sama rata.")
    if method == "hrp":
        return _hrp(cov, corr)
    if singular:
        raise PortfolioError("Kovarians singular. Varians minimum tidak ditampilkan; pilih metode lain.")
    return _minimum(cov)


def calculate(returns: pd.DataFrame, method: str = "equal") -> Portfolio:
    """Taksir bobot dari 30 tanggal bersama pertama. Terapkan bobot tetap mulai tanggal ke-31, bukan sebelumnya."""
    common = align_returns(returns)
    if len(common) < MIN_DAYS:
        raise PortfolioError(f"Riwayat bersama terlalu pendek: perlu minimal {MIN_DAYS} hari lengkap.")
    warnings = []
    if len(common) < len(returns) or (common.index.to_series().diff() > pd.Timedelta(days=1)).any():
        warnings.append("Hanya tanggal dengan data lengkap semua strategi yang dipakai. Hari kosong dilewati.")
    if len(common) - TRAIN_DAYS < 30:
        warnings.append("Riwayat bersama setelah pembobotan kurang dari 30 hari. Risiko belum stabil.")
    cov = common.iloc[:TRAIN_DAYS].cov().to_numpy()
    w = _weights(cov, method, warnings)
    variance = float(w @ cov @ w)
    if variance <= np.finfo(float).eps * np.diag(cov).max():
        contribution = np.full(len(w), np.nan)
        warnings.append("Varians gabungan saat pembobotan nol. Kontribusi risiko tidak dapat dihitung.")
    else:
        contribution = w * (cov @ w) / variance
    daily = common.iloc[TRAIN_DAYS:] @ w
    equity = np.r_[1.0, (1 + daily).cumprod().to_numpy()]
    volatility = float(daily.std(ddof=1) * np.sqrt(DAYS_PER_YEAR))
    if not np.isfinite(equity).all() or not np.isfinite(volatility):
        raise PortfolioError("Kurva atau volatilitas tidak dapat dihitung dari data ini.")
    return Portfolio(
        pd.Series(w, index=common.columns),
        pd.Series(contribution, index=common.columns),
        daily,
        volatility,
        max_drawdown(equity),
        warnings,
    )
