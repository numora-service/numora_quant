"""Laporan teks hasil pengujian, dalam kalimat sederhana."""

from __future__ import annotations

import math
from typing import Any

from .._2_strategy.risk.models import REASON_TEXT
from .holdout import format_ms
from .runner import RunReport


def _num(value: Any, digits: int = 2, suffix: str = "") -> str:
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return "-"
    return f"{value:,.{digits}f}{suffix}"


def format_report(report: RunReport, *, title: str = "") -> str:
    """Susun laporan satu pengujian. Selalu memuat jumlah trade, biaya, dan jumlah pengujian."""
    s = report.summary
    r = report.result
    lines: list[str] = []
    if title:
        lines.append(title)
    lines.append(f'Catatan tracker : {report.record["id"]} (keluarga "{report.record["family"]}")')
    lines.append(f"Rentang (UTC)   : {format_ms(r.start_ms)} sampai {format_ms(r.end_ms)}, {r.n_bars:,} candle")
    if r.touches_holdout:
        lines.append("PERHATIAN       : rentang ini menyentuh HOLDOUT. Salin hasilnya ke docs/PROGRESS.md.")
    wf = report.walk_forward
    if wf is not None:
        traded = int((wf.folds["test_trades"] > 0).sum())
        lines.append(
            f"Walk-forward    : {len(wf.folds)} lipatan ({traded} berdagang), {wf.n_configs} kombinasi parameter, "
            f"{wf.n_train_runs} backtest di jendela latih, dipilih menurut {wf.objective}"
        )
        lines.append(
            "                  Angka di bawah hanya dari jendela UJI (data yang tidak dipakai memilih parameter)."
        )
    overfit = report.record.get("pbo")
    if wf is not None and isinstance(overfit, dict):
        if overfit.get("value") is None:
            lines.append(f"PBO             : tidak bisa dihitung ({overfit.get('reason') or 'sebab tidak tercatat'})")
        else:
            lines.append(
                f"PBO             : {_num(overfit['value'], 3)} dari {overfit['n_splits']} pembagian, "
                f"{overfit['n_configs']} kombinasi, {overfit['n_days_used']:,} hari uji"
            )
            lines.append(
                "                  Seberapa sering kombinasi terbaik di satu separuh waktu jatuh ke separuh bawah"
            )
            lines.append(
                "                  di separuh lainnya. Dekat 0 = pilihan bertahan; 0,5 ke atas = pilihan tidak"
            )
            lines.append("                  lebih baik dari menebak. Diagnostik; tidak mengubah putusan checklist.")
    lines.append("")
    lines.append("Cara baca: 'return' adalah persen terhadap ekuitas. 'R' adalah hasil dibagi risiko yang")
    lines.append("dipertaruhkan: -1 R berarti rugi sebesar rencana saat stop kena. p kecil (di bawah 0,05)")
    lines.append("berarti hasil positif itu sulit dijelaskan kebetulan; p dikoreksi dengan jumlah pengujian.")
    lines.append("")
    lines.append(f"Jumlah trade            : {s['n_trades']:,}")
    lines.append(
        f"Ekuitas awal -> akhir   : {_num(s['initial_equity'])} -> {_num(s['final_equity'])} "
        f"({_num(s['net_return_pct'], 2, '%')})"
    )
    lines.append(f"Untung rugi kotor       : {_num(s['gross_pnl'])}")
    lines.append(
        f"Biaya total             : {_num(s['total_cost'])} (fee {_num(s['fees'])}, "
        f"slippage {_num(s['slippage_cost'])}, funding {_num(s['funding'])})"
    )
    lines.append(f"Untung rugi bersih      : {_num(s['net_pnl'])}")
    lines.append(f"Tarif biaya per sisi    : fee {r.fee_rate:.4%}, slippage {r.slippage_rate:.4%}")
    lines.append(f"Trade menang            : {_num(s['win_rate_pct'], 1, '%')}")
    lines.append(
        f"Rata-rata per trade     : {_num(s['mean_trade_return_pct'], 3, '%')} ekuitas, {_num(s['mean_r'], 3)} R "
        f"(median {_num(s['median_trade_return_pct'], 3, '%')})"
    )
    lines.append(f"Profit factor           : {_num(s['profit_factor'])}")
    lines.append(f"Drawdown terdalam       : {_num(s['max_drawdown_pct'], 2, '%')}")
    lines.append(f"Rugi beruntun terpanjang: {s['longest_losing_streak']} trade")
    lines.append(f"Sharpe harian disetahunkan: {_num(s['sharpe_annual'])} ({s['n_days']:,} hari)")
    lines.append(f"Waktu di dalam posisi   : {_num(s['exposure_pct'], 1, '%')}")
    lines.append(f"Uji t return per trade  : t = {_num(s['t_stat'])}, p = {_num(s['p_value'], 4)}")
    lines.append(
        f"Jumlah pengujian        : {s['family_tests']:,} di keluarga ini, {s['all_tests']:,} di seluruh tracker"
    )
    lines.append(
        f"p terkoreksi            : {_num(s['p_adjusted'], 4)} (keluarga), "
        f"{_num(s['p_adjusted_all'], 4)} (semua pengujian)"
    )
    lines.append(f"Deflated Sharpe Ratio   : {_num(s['dsr'], 3)} (di atas 0,95 baru meyakinkan)")
    lines.append(
        f"Sinyal masuk            : {s['entry_signals']:,} sampai ke risk engine, {s['rejected_signals']:,} ditolak, "
        f"{r.ignored_in_position:,} diabaikan karena masih ada posisi"
    )
    for reason, count in sorted(r.rejections.items(), key=lambda item: -item[1]):
        lines.append(f"  ditolak {count:,}x {reason}: {REASON_TEXT.get(reason, '')}")
    if r.kill_switch_ms is not None:
        lines.append(
            f"KILL SWITCH aktif pada {format_ms(r.kill_switch_ms)} UTC. Sesudah itu tidak ada posisi baru"
            + (" di lipatan itu." if wf is not None else " sampai akhir data.")
        )
    if not report.periods.empty:
        lines.append("")
        lines.append("Per tahun (waktu masuk trade, UTC):")
        lines.append("  tahun   trade   bersih        rata2/trade   menang   biaya")
        for row in report.periods.itertuples(index=False):
            lines.append(
                f"  {row.period:<6}{row.n_trades:>7,}{row.net_pnl:>12,.2f}{row.mean_trade_return_pct:>13.3f}%"
                f"{row.win_rate_pct:>8.1f}%{row.total_cost:>10,.2f}"
            )
    if wf is not None and not wf.folds.empty:
        lines.append("")
        lines.append("Per lipatan (jendela uji):")
        lines.append("  no  uji mulai         trade   return    parameter terpilih")
        for row in wf.folds.itertuples(index=False):
            chosen = "-" if row.params is None else ", ".join(f"{k}={v}" for k, v in row.params.items())
            lines.append(
                f"  {row.fold:>2}  {format_ms(row.test_start_ms)}{row.test_trades:>7,}"
                f"{row.test_net_return_pct:>8.2f}%   {chosen}"
            )
    lines.append("")
    lines.append("Checklist kelayakan:")
    for item in report.checklist.items:
        lines.append(f"  [{item.status}] {item.name}: {item.detail}")
    lines.append(f"Kesimpulan: {report.checklist.verdict}")
    lines.append("Ini hasil simulasi pada data masa lalu, bukan janji hasil di masa depan.")
    return "\n".join(lines)
