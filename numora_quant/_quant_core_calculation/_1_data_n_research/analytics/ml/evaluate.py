"""Penilaian model volatilitas: pembanding sederhana, HAR-X, LightGBM, HMM, dan conformal, dihitung maju.

Kegunaan: satu tempat yang menjawab "model mana yang benar-benar lebih tepat dari tebakan sederhana, dan
apakah area harganya menepati janji". Hipotesis dan kriteria lulus tiap kandidat ditulis di file ini SEBELUM
dijalankan pada data asli, dan setiap kandidat yang dinilai dicatat ke test tracker.

Model ini menebak BESAR gerakan, bukan arah. Di sini tidak ada trade dan tidak ada biaya; yang diukur
ketepatan tebakan. Lulus di sini belum berarti menguntungkan untuk trading.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from ...._3_backtest_n_optimizing.holdout import PROJECT_HOLDOUT, HoldoutPermit, HoldoutPolicy, check_range
from ...._3_backtest_n_optimizing.tracker import KIND_MODEL_EVAL, TestTracker
from .. import volatility as vol
from .baselines import (
    ewma_forecast,
    har_forecast,
    harx_columns,
    naive_forecast,
    next_log_range,
    walk_forward_ols,
    weekday_mean_forecast,
)
from .conformal import conformal_upper
from .evaluation import coverage, diebold_mariano, mean_abs_miss_pp, pinball_loss, r2_score
from .hmm import regime_walk_forward
from .sessions import DAY_MS

FAMILY = "prediksi volatilitas"

NAIVE, WEEKDAY, EWMA, HAR = "Naif (sama dengan hari ini)", "Rata-rata hari yang sama", "EWMA", "HAR biasa"
HARX, LGBM, BLEND = "HAR-X", "LightGBM", "Gabungan HAR-X + LightGBM"
HARX_HMM, CONFORMAL = "HAR-X + HMM", "Conformal area harga"
BENCHMARKS = (NAIVE, WEEKDAY, EWMA, HAR)
POINT_CANDIDATES = (HARX, LGBM, BLEND, HARX_HMM)
REFERENCE = {HARX: HAR, LGBM: HAR, BLEND: HAR, HARX_HMM: HARX}

PASS, FAIL = "LULUS", "GAGAL"

_BEATS = (
    "{a} lebih tepat dari {b} untuk log range session berikutnya pada jendela penilaian. Lulus bila rata-rata "
    "kesalahan kuadratnya lebih kecil, uji Diebold-Mariano satu sisi dikali jumlah pengujian di kelompok ini "
    "di bawah {alpha}, dan lebih kecil di setiap tahun kalender jendela itu yang berisi minimal 60 session."
)
HYPOTHESES: dict[str, str] = {
    HARX: _BEATS.format(a=HARX, b=HAR, alpha="0,05") + " Perkiraan sebelum diuji: lulus.",
    LGBM: _BEATS.format(a=LGBM, b=HAR, alpha="0,05") + " Perkiraan sebelum diuji: lulus.",
    BLEND: _BEATS.format(a=BLEND, b=HAR, alpha="0,05") + " Perkiraan sebelum diuji: lulus.",
    HARX_HMM: (
        "Menambah peluang rezim ramai dari HMM (2 keadaan, range dinormalisasi nama hari) ke HAR-X membuat "
        "tebakan lebih tepat dari HAR-X saja. Kriteria sama: kesalahan kuadrat lebih kecil, Diebold-Mariano "
        "terkoreksi di bawah 0,05, dan lebih kecil di setiap tahun yang berisi minimal 60 session. Perkiraan "
        "sebelum diuji: gagal."
    ),
    CONFORMAL: (
        "Kalibrasi conformal membuat isi area harga dalam dan luar lebih dekat ke angka yang dijanjikan. Lulus "
        "bila untuk kedua area: isi keseluruhan berjarak paling banyak 3 poin persen dari janji, dan "
        "penyimpangan tahunan terbesar (tahun berisi minimal 60 session) tidak lebih besar dari sebelum "
        "dikalibrasi. Perkiraan sebelum diuji: "
        "tidak pasti, karena area sebelum dikalibrasi sudah dekat dengan janji."
    ),
}


@dataclass(frozen=True)
class EvalSettings:
    """Pengaturan penilaian. Bawaan mengikuti bawaan tab Machine Learning.

    Args:
        eval_from: Tanggal session pertama yang dinilai.
        calib_year_from: Tahun pertama tebakan dihitung. Tebakan sebelum `eval_from` hanya dipakai sebagai
            bahan kalibrasi conformal dan data latih HAR-X + HMM, tidak ikut dinilai.
        train_days: Panjang jendela latih HAR-X dalam hari.
        weeks: Jumlah minggu untuk rata-rata nama hari.
        inner: Isi area dalam yang dijanjikan (0,5 = separuh session).
        outer: Isi area luar yang dijanjikan.
        hmm_states: Jumlah keadaan HMM.
        conformal_window: Jumlah selisih terakhir yang dipakai conformal.
        min_scores: Jumlah selisih terkecil sebelum conformal mulai menggeser batas.
        engine: Mesin gradient boosting ("LightGBM" atau "scikit-learn"); kosong = pilih otomatis.
        alpha: Batas p terkoreksi.
        tolerance_pp: Jarak terbesar isi area dari janji, dalam poin persen.
        min_year_sessions: Tahun kalender dengan session lebih sedikit dari ini tetap dilaporkan tetapi tidak
            ikut menentukan lulus atau gagal, karena beberapa session saja tidak membuktikan apa-apa.
    """

    eval_from: str = "2024-01-01"
    calib_year_from: int = 2021
    train_days: int = 730
    weeks: int = 52
    inner: float = 0.5
    outer: float = 0.9
    hmm_states: int = 2
    conformal_window: int = 250
    min_scores: int = 100
    engine: str = ""
    alpha: float = 0.05
    tolerance_pp: float = 3.0
    min_year_sessions: int = 60

    def __post_init__(self) -> None:
        if not 0.0 < self.inner < self.outer < 1.0:
            raise ValueError("inner harus lebih kecil dari outer, keduanya di antara 0 dan 1")
        if self.train_days < vol.MIN_TRAIN:
            raise ValueError(f"train_days minimal {vol.MIN_TRAIN}")
        if self.calib_year_from > pd.Timestamp(self.eval_from).year:
            raise ValueError("calib_year_from tidak boleh sesudah tahun eval_from")


@dataclass(frozen=True)
class PointScore:
    """Ketepatan satu model tebakan range pada jendela penilaian."""

    name: str
    role: str
    n: int
    r2: float
    miss_pp: float
    mse: float
    versus: str = ""
    dm_statistic: float = math.nan
    p_value: float = math.nan
    p_adjusted: float = math.nan
    years: tuple[dict[str, Any], ...] = ()
    verdict: str = ""
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class AreaScore:
    """Isi satu area harga sebelum dan sesudah kalibrasi conformal."""

    name: str
    target: float
    n: int
    raw: float
    calibrated: float
    raw_worst_year_gap: float
    calibrated_worst_year_gap: float
    raw_pinball: float
    calibrated_pinball: float
    mean_shift_pct: float
    years: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class EvalReport:
    """Hasil penilaian lengkap."""

    settings: EvalSettings
    engine: str
    data_start: str
    data_end: str
    eval_start: str
    eval_end: str
    n_sessions: int
    touches_holdout: bool
    family_tests: int
    points: tuple[PointScore, ...]
    areas: tuple[AreaScore, ...]
    conformal_verdict: str
    conformal_reasons: tuple[str, ...]
    hmm: dict[str, Any]
    table: pd.DataFrame = field(repr=False, compare=False, default_factory=pd.DataFrame)

    def candidates(self) -> dict[str, str]:
        """Nama kandidat dan kesimpulannya."""
        out = {p.name: p.verdict for p in self.points if p.role == "kandidat"}
        out[CONFORMAL] = self.conformal_verdict
        return out


N_NEW_TESTS = len(POINT_CANDIDATES) + 1


def build_forecasts(days: pd.DataFrame, settings: EvalSettings) -> tuple[pd.DataFrame, str, pd.DataFrame]:
    """Semua tebakan dalam satu tabel. Baris i = tebakan untuk session i+1 yang dibuat saat session i tutup.

    Returns:
        (tabel tebakan, nama mesin gradient boosting, tabel rezim HMM).
    """
    engine = settings.engine or vol.quantile_engine()
    base = vol.predict(
        days, settings.calib_year_from, settings.inner, settings.outer, settings.train_days, settings.weeks, engine
    )
    features = vol.features(days)
    target = next_log_range(days)
    regime = regime_walk_forward(
        days, year_from=settings.calib_year_from, n_states=settings.hmm_states, weeks=settings.weeks
    )
    with_hmm = features[harx_columns(features)].assign(p_high_next=regime["p_high_next"])
    table = pd.DataFrame(index=days.index)
    table["target_date"] = days["date"].shift(-1)
    table.loc[table.index[-1], "target_date"] = days["date"].iloc[-1] + pd.Timedelta(days=1)
    table["actual"] = target
    table[NAIVE] = naive_forecast(days)
    table[WEEKDAY] = weekday_mean_forecast(days, settings.weeks)
    table[EWMA] = ewma_forecast(days)
    table[HAR] = har_forecast(days, year_from=settings.calib_year_from, train_days=settings.train_days)
    table[HARX], table[LGBM], table[BLEND] = base[vol.HARX], base[vol.LGBM], base[vol.BLEND]
    table[HARX_HMM] = walk_forward_ols(
        days, with_hmm, target, year_from=settings.calib_year_from, train_days=settings.train_days
    )
    table["reach"], table["inner"], table["outer"] = base["reach"], base["inner"], base["outer"]
    for name, level in (("inner", settings.inner), ("outer", settings.outer)):
        fixed = conformal_upper(
            table[name], table["reach"], level=level, window=settings.conformal_window, min_scores=settings.min_scores
        )
        table[f"{name}_conformal"] = fixed["bound"].where(table[name].notna())
        table[f"{name}_calibrated"] = fixed["calibrated"]
    return table, engine, regime


def _year_rows(sample: pd.DataFrame) -> list[tuple[int, pd.DataFrame]]:
    return [(int(year), part) for year, part in sample.groupby(sample["target_date"].dt.year)]


def _point_scores(sample: pd.DataFrame, family_tests: int, alpha: float, min_year: int) -> list[PointScore]:
    actual = sample["actual"].to_numpy(dtype=float)
    loss = {name: (actual - sample[name].to_numpy(dtype=float)) ** 2 for name in (*BENCHMARKS, *POINT_CANDIDATES)}
    out: list[PointScore] = []
    for name in (*BENCHMARKS, *POINT_CANDIDATES):
        common: dict[str, Any] = {
            "name": name,
            "n": len(sample),
            "r2": r2_score(actual, sample[name].to_numpy(dtype=float)),
            "miss_pp": mean_abs_miss_pp(actual, sample[name].to_numpy(dtype=float)),
            "mse": float(loss[name].mean()),
        }
        if name in BENCHMARKS:
            out.append(PointScore(role="pembanding", **common))
            continue
        reference = REFERENCE[name]
        dm = diebold_mariano(loss[name], loss[reference])
        adjusted = min(1.0, dm.p_value * family_tests) if math.isfinite(dm.p_value) else math.nan
        years = []
        for year, part in _year_rows(sample):
            a = part["actual"].to_numpy(dtype=float)
            mine = float(((a - part[name].to_numpy(dtype=float)) ** 2).mean())
            theirs = float(((a - part[reference].to_numpy(dtype=float)) ** 2).mean())
            years.append(
                {
                    "year": year,
                    "n": len(part),
                    "mse": mine,
                    "mse_reference": theirs,
                    "better": mine < theirs,
                    "judged": len(part) >= min_year,
                }
            )
        reasons = []
        if not common["mse"] < float(loss[reference].mean()):
            reasons.append(f"kesalahan kuadrat tidak lebih kecil dari {reference}")
        if not (math.isfinite(adjusted) and adjusted < alpha):
            reasons.append(f"p terkoreksi {adjusted:.4f} tidak di bawah {alpha}")
        worse = [str(y["year"]) for y in years if y["judged"] and not y["better"]]
        if worse:
            reasons.append(f"tidak lebih tepat di tahun {', '.join(worse)}")
        if not any(y["judged"] for y in years):
            reasons.append(f"tidak ada tahun kalender berisi minimal {min_year} session untuk diperiksa")
        out.append(
            PointScore(
                role="kandidat",
                versus=reference,
                dm_statistic=dm.statistic,
                p_value=dm.p_value,
                p_adjusted=adjusted,
                years=tuple(years),
                verdict=FAIL if reasons else PASS,
                reasons=tuple(reasons),
                **common,
            )
        )
    return out


def _area_scores(sample: pd.DataFrame, settings: EvalSettings) -> tuple[list[AreaScore], str, list[str]]:
    areas: list[AreaScore] = []
    reasons: list[str] = []
    tolerance = settings.tolerance_pp / 100.0
    reach = sample["reach"].to_numpy(dtype=float)
    for name, level in (("inner", settings.inner), ("outer", settings.outer)):
        raw = sample[name].to_numpy(dtype=float)
        fixed = sample[f"{name}_conformal"].to_numpy(dtype=float)
        years = []
        for year, part in _year_rows(sample):
            years.append(
                {
                    "year": year,
                    "n": len(part),
                    "judged": len(part) >= settings.min_year_sessions,
                    "raw": coverage(part["reach"].to_numpy(dtype=float), part[name].to_numpy(dtype=float)),
                    "calibrated": coverage(
                        part["reach"].to_numpy(dtype=float), part[f"{name}_conformal"].to_numpy(dtype=float)
                    ),
                }
            )
        judged = [y for y in years if y["judged"]]
        overall = {"raw": coverage(reach, raw), "calibrated": coverage(reach, fixed)}
        gaps = {key: max(abs(y[key] - level) for y in (judged or [overall])) for key in ("raw", "calibrated")}
        area = AreaScore(
            name="Area dalam" if name == "inner" else "Area luar",
            target=level,
            n=len(sample),
            raw=overall["raw"],
            calibrated=overall["calibrated"],
            raw_worst_year_gap=gaps["raw"],
            calibrated_worst_year_gap=gaps["calibrated"],
            raw_pinball=pinball_loss(reach, raw, level),
            calibrated_pinball=pinball_loss(reach, fixed, level),
            mean_shift_pct=float((np.exp(fixed - raw) - 1.0).mean() * 100.0),
            years=tuple(years),
        )
        areas.append(area)
        if abs(area.calibrated - level) > tolerance + 1e-12:
            reasons.append(
                f"{area.name}: isi {area.calibrated:.1%} berjarak lebih dari {settings.tolerance_pp:g} poin persen "
                f"dari janji {level:.0%}"
            )
        if area.calibrated_worst_year_gap > area.raw_worst_year_gap + 1e-12:
            reasons.append(
                f"{area.name}: penyimpangan tahunan terbesar naik dari {area.raw_worst_year_gap:.1%} "
                f"menjadi {area.calibrated_worst_year_gap:.1%}"
            )
    return areas, (FAIL if reasons else PASS), reasons


def _hmm_summary(sample: pd.DataFrame, regime: pd.DataFrame) -> dict[str, Any]:
    rows = regime.loc[sample.index]
    likely_high = rows["p_high_next"].to_numpy(dtype=float) >= 0.5
    actual_pct = np.exp(sample["actual"].to_numpy(dtype=float)) * 100.0
    z_next = regime["z"].shift(-1).loc[sample.index].to_numpy(dtype=float)

    def mean(values: np.ndarray, mask: np.ndarray) -> float:
        picked = values[mask & np.isfinite(values)]
        return float(picked.mean()) if picked.size else math.nan

    return {
        "n": int(len(rows)),
        "share_high": float(likely_high.mean()) if len(rows) else math.nan,
        "range_pct_when_calm": mean(actual_pct, ~likely_high),
        "range_pct_when_busy": mean(actual_pct, likely_high),
        "normalized_when_calm": mean(z_next, ~likely_high),
        "normalized_when_busy": mean(z_next, likely_high),
        "stay_busy_last_fit": float(rows["stay_high"].iloc[-1]) if len(rows) else math.nan,
        "switches": int(np.abs(np.diff(likely_high.astype(int))).sum()) if len(rows) > 1 else 0,
    }


def evaluate_volatility(
    days: pd.DataFrame,
    settings: EvalSettings | None = None,
    *,
    family_tests_before: int = 0,
    holdout: HoldoutPolicy | None = PROJECT_HOLDOUT,
    permit: HoldoutPermit | None = None,
) -> EvalReport:
    """Nilai semua model pada `days`. Rentang yang menyentuh holdout ditolak kecuali ada `permit`.

    Args:
        days: Tabel session dari `daily_sessions`.
        settings: Pengaturan penilaian.
        family_tests_before: Jumlah pengujian yang sudah tercatat di kelompok ini; dipakai untuk koreksi.
        holdout: Aturan holdout. `None` hanya untuk data buatan di tes.
        permit: Izin tercatat dari `TestTracker.open_holdout`.
    """
    settings = settings or EvalSettings()
    dates = days["date"]
    start_ms = int(dates.iloc[0].value // 1_000_000)
    end_ms = int(dates.iloc[-1].value // 1_000_000) + DAY_MS
    touches = check_range(start_ms, end_ms, holdout, permit)
    table, engine, regime = build_forecasts(days, settings)
    needed = ["actual", *BENCHMARKS, *POINT_CANDIDATES, "reach", "inner", "outer", "inner_conformal", "outer_conformal"]
    in_window = table["target_date"] >= pd.Timestamp(settings.eval_from)
    complete = table[needed].notna().all(axis=1) & table["inner_calibrated"] & table["outer_calibrated"]
    sample = table[in_window & complete]
    if len(sample) < 60:
        raise ValueError(f"Hanya {len(sample)} session yang bisa dinilai; butuh minimal 60.")
    family_tests = family_tests_before + N_NEW_TESTS
    points = _point_scores(sample, family_tests, settings.alpha, settings.min_year_sessions)
    areas, conformal_verdict, conformal_reasons = _area_scores(sample, settings)
    return EvalReport(
        settings=settings,
        engine=engine,
        data_start=dates.iloc[0].strftime("%Y-%m-%d"),
        data_end=dates.iloc[-1].strftime("%Y-%m-%d"),
        eval_start=sample["target_date"].iloc[0].strftime("%Y-%m-%d"),
        eval_end=sample["target_date"].iloc[-1].strftime("%Y-%m-%d"),
        n_sessions=len(sample),
        touches_holdout=touches,
        family_tests=family_tests,
        points=tuple(points),
        areas=tuple(areas),
        conformal_verdict=conformal_verdict,
        conformal_reasons=tuple(conformal_reasons),
        hmm=_hmm_summary(sample, regime),
        table=table,
    )


def record_evaluation(
    report: EvalReport,
    tracker: TestTracker,
    *,
    symbol: str = "BTCUSDT",
    market: str = "futures",
    note: str = "",
    permit: HoldoutPermit | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Catat tiap kandidat sebagai satu pengujian di test tracker (kelompok "prediksi volatilitas")."""
    common: dict[str, Any] = {
        "symbol": symbol,
        "market": market,
        "data_start": report.data_start,
        "data_end": report.data_end,
        "eval_start": report.eval_start,
        "eval_end": report.eval_end,
        "n_sessions": report.n_sessions,
        "touches_holdout": report.touches_holdout,
        "holdout_permit": permit.record_id if permit is not None else None,
        "params": {**asdict(report.settings), "engine": report.engine},
        "n_trades": 0,
        "total_cost": 0.0,
        "family_tests_used": report.family_tests,
        "benchmarks": {
            p.name: {"r2": p.r2, "miss_pp": p.miss_pp, "mse": p.mse} for p in report.points if p.role == "pembanding"
        },
    }
    fixed_note = "Penilaian ketepatan tebakan, bukan strategi: tidak ada trade dan tidak ada biaya."
    full_note = f"{fixed_note} {note}".strip()
    records = []
    for point in report.points:
        if point.role != "kandidat":
            continue
        records.append(
            tracker.append(
                kind=KIND_MODEL_EVAL,
                family=FAMILY,
                n_tests=1,
                strategy=point.name,
                hypothesis=HYPOTHESES[point.name],
                note=full_note,
                now=now,
                metrics={k: v for k, v in asdict(point).items() if k not in ("name", "role", "verdict", "reasons")},
                p_value=point.p_value,
                verdict=point.verdict,
                reasons=list(point.reasons),
                **common,
            )
        )
    records.append(
        tracker.append(
            kind=KIND_MODEL_EVAL,
            family=FAMILY,
            n_tests=1,
            strategy=CONFORMAL,
            hypothesis=HYPOTHESES[CONFORMAL],
            note=full_note,
            now=now,
            metrics={"areas": [asdict(area) for area in report.areas]},
            p_value=None,
            verdict=report.conformal_verdict,
            reasons=list(report.conformal_reasons),
            **common,
        )
    )
    return records
