"""Laporan teks penilaian model volatilitas, dengan panduan baca singkat."""

from __future__ import annotations

import math
from typing import Any

from .evaluate import CONFORMAL, HYPOTHESES, EvalReport


def _num(value: float, digits: int = 2, suffix: str = "") -> str:
    return "-" if value is None or not math.isfinite(value) else f"{value:.{digits}f}{suffix}"


def _year_text(year: dict[str, Any]) -> str:
    text = f"{year['year']} {'lebih tepat' if year['better'] else 'TIDAK lebih tepat'}"
    return text if year["judged"] else f"{text} (hanya {year['n']} session, tidak ikut menentukan)"


def format_eval_report(report: EvalReport, record_ids: list[str] | None = None) -> str:
    """Susun laporan yang bisa dibaca tanpa membuka kode."""
    s = report.settings
    lines = [
        "Penilaian model volatilitas (besar gerakan session berikutnya, bukan arah)",
        f"Data session    : {report.data_start} sampai {report.data_end}",
        f"Jendela dinilai : {report.eval_start} sampai {report.eval_end}, {report.n_sessions} session",
        f"Mesin boosting  : {report.engine}; latih HAR-X {s.train_days} hari; nama hari {s.weeks} minggu",
        f"Jumlah pengujian: {report.family_tests} di kelompok ini (termasuk 5 kandidat di penilaian ini)",
    ]
    if record_ids:
        lines.append(f"Catatan tracker : {', '.join(record_ids)}")
    if report.eval_start > s.eval_from:
        lines.append(
            f"Catatan: session {s.eval_from} sampai sebelum {report.eval_start} tidak dinilai, karena belum semua "
            "model punya tebakan di sana."
        )
    if report.touches_holdout:
        lines.append("PERHATIAN: rentang ini menyentuh holdout.")
    lines += [
        "",
        "Cara baca: R2 = bagian naik turun range yang tertebak (1 sempurna, 0 setara menebak rata-rata).",
        "'Meleset' = rata-rata selisih tebakan dan kenyataan, dalam poin persen range. Makin kecil makin baik.",
        "Kandidat lulus bila lebih tepat dari pembandingnya, p terkoreksi di bawah "
        f"{s.alpha:g}, dan lebih tepat di setiap tahun yang berisi minimal {s.min_year_sessions} session.",
        "",
        "Tebakan range:",
        f"  {'model':<28}{'peran':<12}{'R2':>7}{'meleset':>9}  {'lawan':<10}{'p terkoreksi':>13}  kesimpulan",
    ]
    for p in report.points:
        versus = p.versus or "-"
        adjusted = _num(p.p_adjusted, 4) if p.role == "kandidat" else "-"
        verdict = p.verdict or "-"
        scores = f"{_num(p.r2, 3):>7}{_num(p.miss_pp, 2):>9}"
        lines.append(f"  {p.name:<28}{p.role:<12}{scores}  {versus:<10}{adjusted:>13}  {verdict}")
    for p in report.points:
        if p.role != "kandidat":
            continue
        years = ", ".join(_year_text(y) for y in p.years)
        lines.append(f"  {p.name} vs {p.versus} per tahun: {years}")
        for reason in p.reasons:
            lines.append(f"    gagal karena: {reason}")
    lines += [
        "",
        "Area harga (jarak terjauh dari harga awal session):",
        "Cara baca: 'isi' = bagian session yang geraknya tidak melewati batas. Idealnya sama dengan janji.",
        f"  {'area':<12}{'janji':>7}{'isi awal':>10}{'isi conformal':>15}{'selisih thn awal':>18}{'conformal':>11}"
        f"{'geser batas':>13}",
    ]
    for a in report.areas:
        lines.append(
            f"  {a.name:<12}{a.target:>7.0%}{a.raw:>10.1%}{a.calibrated:>15.1%}{a.raw_worst_year_gap:>18.1%}"
            f"{a.calibrated_worst_year_gap:>11.1%}{_num(a.mean_shift_pct, 1, '%'):>13}"
        )
        per_year = ", ".join(f"{y['year']}: {y['raw']:.1%} -> {y['calibrated']:.1%}" for y in a.years)
        lines.append(f"    per tahun (awal -> conformal): {per_year}")
    lines.append(f"  {CONFORMAL}: {report.conformal_verdict}")
    for reason in report.conformal_reasons:
        lines.append(f"    gagal karena: {reason}")
    h = report.hmm
    lines += [
        "",
        "Rezim HMM (2 keadaan dari range yang sudah dinormalisasi nama hari):",
        "Cara baca: tiap session ditebak 'tenang' atau 'ramai' untuk BESOK, dari data sampai hari ini.",
        f"  Session yang ditebak ramai       : {_num(h['share_high'] * 100, 1, '%')} dari {h['n']}",
        f"  Range rata-rata saat ditebak tenang: {_num(h['range_pct_when_calm'], 2, '%')}; "
        f"saat ditebak ramai: {_num(h['range_pct_when_busy'], 2, '%')}",
        f"  Peluang ramai bertahan ke besok  : {_num(h['stay_busy_last_fit'] * 100, 1, '%')} (model terakhir); "
        f"{h['switches']} kali berganti keadaan",
        "",
        "Hipotesis yang ditulis sebelum dijalankan:",
    ]
    for name, text in HYPOTHESES.items():
        lines.append(f"  - {name}: {text}")
    lines += [
        "",
        "Tidak ada trade dan tidak ada biaya di penilaian ini. Lulus di sini berarti tebakannya lebih tepat,",
        "belum berarti menguntungkan. Ini hasil pada data masa lalu, bukan janji untuk masa depan.",
    ]
    return "\n".join(lines)
