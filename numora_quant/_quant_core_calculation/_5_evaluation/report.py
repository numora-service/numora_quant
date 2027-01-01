"""Angka evaluasi dari daftar trade yang SUDAH terjadi (sesi engine atau akun asli).

Semua fungsi murni: masuk daftar trade berbentuk `trade_log`, keluar angka. Tidak ada strategi yang dijalankan
ulang dan tidak ada data pasar yang dibaca, jadi evaluasi ini tidak menambah hitungan pengujian.

Catatan jujur yang melekat pada angkanya:

- Rincian per hari, per jam, per sisi adalah BANYAK perbandingan sekaligus. Baris yang tampak bagus dengan
  sedikit trade hampir selalu kebetulan; jangan dijadikan aturan strategi tanpa pengujian tercatat.
- Nilai p di sini tidak dikoreksi multiple testing.
- Hari dimulai 00.00 UTC (08.00 WITA), sama dengan bagian lain aplikasi.
"""

import math
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from statistics import median
from typing import Any

import numpy as np

from numora_quant._quant_core_calculation._3_backtest_n_optimizing.metrics import (
    longest_losing_streak,
    max_drawdown,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.stats import t_test_mean_positive
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.session_view import num

Row = dict[str, Any]

DAY_MS = 86_400_000
HOUR_MS = 3_600_000
WITA_MS = 8 * HOUR_MS
MIN_TRADES = 30  # sama dengan butir "Trade cukup" pada checklist backtest
DAY_NAMES = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
BREAKDOWNS = ("day", "hour", "side", "exit", "symbol", "month")
R_EDGES = (-2.0, -1.0, 0.0, 1.0, 2.0, 3.0)
_DAY_TEXT = re.compile(r"\d{4}-\d{2}-\d{2}")
R_LABELS = ("di bawah -2R", "-2R s.d. -1R", "-1R s.d. 0", "0 s.d. 1R", "1R s.d. 2R", "2R s.d. 3R", "di atas 3R")


# ---------------------------------------------------------------------- waktu
def day_number(time_ms: int) -> int:
    """Nomor hari sejak 1970; hari mulai 00.00 UTC = 08.00 WITA."""
    return int(time_ms) // DAY_MS


def day_name(time_ms: int) -> str:
    return DAY_NAMES[(day_number(time_ms) + 3) % 7]  # 1 Januari 1970 hari Kamis


def wita_hour(time_ms: int) -> int:
    return ((int(time_ms) + WITA_MS) // HOUR_MS) % 24


def day_text(time_ms: int) -> str:
    """Tanggal hari (mulai 08.00 WITA) sebagai 'YYYY-MM-DD'."""
    return str(np.datetime64(day_number(time_ms), "D"))


def parse_day(text: str) -> int | None:
    """'YYYY-MM-DD' menjadi nomor hari. Teks kosong atau tidak sah menjadi None."""
    raw = str(text).strip()
    if not _DAY_TEXT.fullmatch(raw):
        return None
    try:
        return int(np.datetime64(raw, "D").astype("int64"))
    except ValueError:
        return None


# ---------------------------------------------------------------------- saringan
def select(
    trades: Iterable[Mapping[str, Any]], *, start: str = "", end: str = "", side: str = "", symbol: str = ""
) -> list[Row]:
    """Trade yang MASUK pada hari `start` sampai `end` (keduanya ikut), dengan sisi dan simbol tertentu.

    Isian kosong berarti tidak disaring. Hasil terurut waktu keluar, supaya kurva dan rentetan rugi benar.
    """
    first, last = parse_day(start), parse_day(end)
    kept = []
    for trade in trades:
        day = day_number(trade["entry_time"])
        if first is not None and day < first:
            continue
        if last is not None and day > last:
            continue
        if side and trade["side"] != side:
            continue
        if symbol and trade["symbol"] != symbol:
            continue
        kept.append(dict(trade))
    kept.sort(key=lambda trade: (trade["exit_time"], trade["entry_time"]))
    return kept


# ---------------------------------------------------------------------- ringkasan
def _sum(trades: Sequence[Mapping[str, Any]], key: str) -> float:
    return float(sum(trade.get(key) or 0.0 for trade in trades))


def trade_cost(trade: Mapping[str, Any]) -> float:
    """Fee + slippage + funding satu trade. Bagian yang tidak diketahui sumbernya dihitung nol."""
    return float(sum(trade.get(key) or 0.0 for key in ("fees", "slippage_cost", "funding")))


def summarize(trades: Sequence[Mapping[str, Any]], capital: float | None = None) -> Row:
    """Angka ringkas daftar trade. `capital` (modal awal, USDT) hanya dipakai untuk angka persen.

    Satuan: `*_pnl`, biaya, dan `drawdown` dalam USDT; `*_pct` dalam persen; `hold_*` dalam menit. Yang tidak
    bisa dihitung bernilai None (mis. profit factor tanpa trade rugi, atau persen tanpa modal awal).
    """
    n = len(trades)
    net = np.asarray([trade["net_pnl"] for trade in trades], dtype=float)
    wins, losses = net[net > 0], net[net < 0]
    fees, slippage, funding = _sum(trades, "fees"), _sum(trades, "slippage_cost"), _sum(trades, "funding")
    cost = fees + slippage + funding
    net_total = float(net.sum()) if n else 0.0
    path = np.concatenate(([0.0], np.cumsum(net))) if n else np.zeros(1)
    drawdown = float(np.max(np.maximum.accumulate(path) - path))
    has_capital = capital is not None and capital > 0
    r_values = [float(trade["r_multiple"]) for trade in trades if trade.get("r_multiple") is not None]
    returns = [trade.get("return_pct") for trade in trades]
    by_return = n > 0 and all(value is not None for value in returns)
    basis = np.asarray(returns, dtype=float) if by_return else net
    t_stat, p_value = t_test_mean_positive(basis)
    holds = [(trade["exit_time"] - trade["entry_time"]) / 60_000 for trade in trades]
    notional = _sum(trades, "notional")
    loss_total = float(-losses.sum()) if losses.size else 0.0
    return {
        "n_trades": n,
        "wins": int(wins.size),
        "losses": int(losses.size),
        "flat": n - int(wins.size) - int(losses.size),
        "win_rate_pct": 100.0 * wins.size / n if n else None,
        "net_pnl": net_total,
        "gross_pnl": net_total + cost,
        "fees": fees,
        "slippage_cost": slippage,
        "funding": funding,
        "funding_known": all(trade.get("funding") is not None for trade in trades),
        "total_cost": cost,
        "cost_bps": 10_000.0 * cost / notional if notional > 0 else None,
        "notional": notional,
        "profit_factor": float(wins.sum()) / loss_total if loss_total > 0 else None,
        "avg_win": float(wins.mean()) if wins.size else None,
        "avg_loss": float(losses.mean()) if losses.size else None,
        "payoff": float(wins.mean()) / float(-losses.mean()) if wins.size and losses.size else None,
        "expectancy": net_total / n if n else None,
        "best": float(net.max()) if n else None,
        "worst": float(net.min()) if n else None,
        "losing_streak": longest_losing_streak(net) if n else 0,
        "drawdown": drawdown,
        "drawdown_pct": 100.0 * max_drawdown(float(capital or 0.0) + path) if has_capital else None,
        "return_pct": 100.0 * net_total / float(capital or 1.0) if has_capital else None,
        "capital": float(capital) if has_capital and capital is not None else None,
        "r_count": len(r_values),
        "mean_r": float(np.mean(r_values)) if r_values else None,
        "median_r": float(median(r_values)) if r_values else None,
        "hold_mean": float(np.mean(holds)) if holds else None,
        "hold_median": float(median(holds)) if holds else None,
        "t_stat": None if math.isnan(t_stat) else t_stat,
        "p_value": p_value if n >= 2 and not math.isnan(t_stat) else None,
        "test_basis": "return per trade (%)" if by_return else "hasil bersih per trade (USDT)",
        "first_ms": min((trade["entry_time"] for trade in trades), default=None),
        "last_ms": max((trade["exit_time"] for trade in trades), default=None),
        "enough": n >= MIN_TRADES,
    }


# ---------------------------------------------------------------------- rincian
def _month(time_ms: int) -> str:
    return day_text(time_ms)[:7]


_LABEL: dict[str, Callable[[Mapping[str, Any]], str]] = {
    "day": lambda trade: day_name(trade["entry_time"]),
    "hour": lambda trade: f"{wita_hour(trade['entry_time']):02d}.00",
    "side": lambda trade: str(trade["side"]),
    "exit": lambda trade: str(trade.get("exit_reason") or "-"),
    "symbol": lambda trade: str(trade["symbol"]),
    "month": lambda trade: _month(trade["entry_time"]),
}


def breakdown(trades: Sequence[Mapping[str, Any]], by: str) -> list[Row]:
    """Hasil per kelompok. `by`: day (nama hari), hour (jam masuk WITA), side, exit (alasan keluar), symbol, month.

    Kolom: `label, n, share_pct` (porsi jumlah trade), `win_rate_pct, net_pnl, mean_pnl, cost, mean_r`.
    Hari urut Senin sampai Minggu, jam dan bulan urut naik, sisanya urut jumlah trade terbanyak.

    Raises:
        ValueError: `by` bukan salah satu pilihan.
    """
    if by not in _LABEL:
        raise ValueError(f"rincian tidak dikenal: {by}")
    groups: dict[str, list[Mapping[str, Any]]] = {}
    for trade in trades:
        groups.setdefault(_LABEL[by](trade), []).append(trade)
    total = len(trades)
    rows: list[Row] = []
    for label, members in groups.items():
        net = [float(trade["net_pnl"]) for trade in members]
        r_values = [float(trade["r_multiple"]) for trade in members if trade.get("r_multiple") is not None]
        rows.append(
            {
                "label": label,
                "n": len(members),
                "share_pct": 100.0 * len(members) / total,
                "win_rate_pct": 100.0 * sum(1 for value in net if value > 0) / len(members),
                "net_pnl": float(sum(net)),
                "mean_pnl": float(sum(net)) / len(members),
                "cost": float(sum(trade_cost(trade) for trade in members)),
                "mean_r": float(np.mean(r_values)) if r_values else None,
            }
        )
    if by == "day":
        rows.sort(key=lambda row: DAY_NAMES.index(row["label"]))
    elif by in ("hour", "month"):
        rows.sort(key=lambda row: row["label"])
    else:
        rows.sort(key=lambda row: (-row["n"], row["label"]))
    return rows


def r_distribution(trades: Sequence[Mapping[str, Any]]) -> list[Row]:
    """Sebaran kelipatan R (hasil dibagi risiko awal). Kosong bila tidak ada trade yang punya R."""
    values = [
        (float(trade["r_multiple"]), float(trade["net_pnl"])) for trade in trades if trade.get("r_multiple") is not None
    ]
    if not values:
        return []
    counts = [0] * len(R_LABELS)
    nets = [0.0] * len(R_LABELS)
    for r_value, net in values:
        slot = int(np.searchsorted(R_EDGES, r_value, side="right"))
        counts[slot] += 1
        nets[slot] += net
    return [
        {"label": label, "n": count, "share_pct": 100.0 * count / len(values), "net_pnl": net}
        for label, count, net in zip(R_LABELS, counts, nets, strict=True)
    ]


def curve(trades: Sequence[Mapping[str, Any]]) -> Row:
    """Hasil bersih kumulatif dan penurunan dari puncak (USDT), satu titik tiap trade selesai.

    Titik pertama bernilai nol pada waktu masuk trade pertama. `time_ms` dalam milidetik UTC.
    """
    if not trades:
        return {"time_ms": [], "pnl": [], "drawdown": []}
    times = [int(trades[0]["entry_time"])] + [int(trade["exit_time"]) for trade in trades]
    path = np.concatenate(([0.0], np.cumsum([float(trade["net_pnl"]) for trade in trades])))
    drop = np.maximum.accumulate(path) - path
    return {"time_ms": times, "pnl": [float(v) for v in path], "drawdown": [float(v) for v in drop]}


# ---------------------------------------------------------------------- eksekusi
def _mean(values: Sequence[float]) -> float | None:
    return float(np.mean(values)) if values else None


def session_execution(orders: Sequence[Mapping[str, Any]]) -> Row:
    """Ringkas `orders.jsonl` sesi yang dicerminkan ke bursa (testnet atau Binance Demo Trading).

    `slip_bps` positif = isian bursa LEBIH BURUK daripada harga acuan akun paper. Angka ini ikut memuat gerak
    harga selama jeda antara candle tutup dan order sampai di bursa, bukan hanya selisih spread.

    `slip_cost` = perkiraan selisih itu dalam USDT (slip dikali nilai isian); positif = bursa lebih mahal.
    """
    final: dict[str, Mapping[str, Any]] = {}
    sent = rejected = unknown = 0
    codes: dict[str, int] = {}
    for row in orders:
        kind = row.get("kind")
        if kind == "intent":
            sent += 1
        elif kind == "result":
            final[str(row.get("client_id"))] = row
        elif kind == "rejected":
            rejected += 1
            code = str(row.get("code", "-"))
            codes[code] = codes.get(code, 0) + 1
        elif kind == "unknown":
            unknown += 1
    events: dict[str, Row] = {}
    slips: list[float] = []
    delays: list[float] = []
    slip_cost = 0.0
    filled = 0
    for row in final.values():
        try:
            executed = float(row.get("executed_qty") or 0.0)
        except (TypeError, ValueError):
            executed = 0.0
        if executed <= 0:
            continue
        filled += 1
        event = str(row.get("event") or "-")
        group = events.setdefault(event, {"event": event, "n": 0, "slips": [], "delays": []})
        group["n"] += 1
        slip, delay, paper = row.get("slip_bps"), row.get("delay_ms"), row.get("paper_price")
        if isinstance(slip, (int, float)) and not row.get("late"):
            slips.append(float(slip))
            group["slips"].append(float(slip))
            if isinstance(paper, (int, float)):
                slip_cost += float(slip) / 10_000.0 * executed * float(paper)
        if isinstance(delay, (int, float)):
            delays.append(float(delay))
            group["delays"].append(float(delay))
    return {
        "sent": sent,
        "filled": filled,
        "rejected": rejected,
        "unknown": unknown,
        "reject_codes": codes,
        "slip_mean": _mean(slips),
        "slip_median": float(median(slips)) if slips else None,
        "slip_worst": max(slips) if slips else None,
        "slip_count": len(slips),
        "slip_cost": slip_cost if slips else None,
        "delay_mean": _mean(delays),
        "delay_median": float(median(delays)) if delays else None,
        "events": [
            {
                "event": group["event"],
                "n": group["n"],
                "slip_mean": _mean(group["slips"]),
                "delay_mean": _mean(group["delays"]),
            }
            for group in sorted(events.values(), key=lambda g: (-g["n"], g["event"]))
        ],
    }


def real_execution(trades: Sequence[Mapping[str, Any]]) -> Row:
    """Mutu eksekusi akun asli dari trade yang disusun: porsi maker, tarif fee nyata, jumlah isian per trade."""
    notional = _sum(trades, "notional")
    known = [trade for trade in trades if trade.get("maker_notional") is not None]
    known_notional = _sum(known, "notional")
    fills = [int(trade["fills"]) for trade in trades if trade.get("fills") is not None]
    fees = _sum(trades, "fees")
    return {
        "notional": notional,
        "fee_bps": 10_000.0 * fees / notional if notional > 0 else None,
        "maker_pct": 100.0 * _sum(known, "maker_notional") / known_notional if known_notional > 0 else None,
        "fills": sum(fills),
        "fills_per_trade": sum(fills) / len(fills) if fills else None,
    }


# ---------------------------------------------------------------------- kesimpulan tertulis
def conclusion(stats: Mapping[str, Any], *, real: bool) -> list[str]:
    """Kalimat kesimpulan yang mengikuti angka. Tidak pernah menyatakan strategi menguntungkan."""
    n = int(stats["n_trades"])
    if n == 0:
        return ["Tidak ada trade selesai pada pilihan ini, jadi belum ada yang bisa dinilai."]
    lines = []
    net, cost = float(stats["net_pnl"]), float(stats["total_cost"])
    result = "rugi" if net < 0 else "untung" if net > 0 else "impas"
    lines.append(f"{n} trade selesai, hasil bersih {result} {num(abs(net))} USDT sesudah biaya {num(cost)} USDT.")
    if n < MIN_TRADES:
        lines.append(
            f"Jumlah trade di bawah {MIN_TRADES}: angka di halaman ini belum cukup untuk menyimpulkan apa pun, "
            "baik atau buruk."
        )
    p_value = stats.get("p_value")
    if p_value is None:
        lines.append("Nilai p belum bisa dihitung (perlu minimal dua trade dengan hasil berbeda).")
    elif p_value < 0.05 and n >= MIN_TRADES:
        lines.append(
            f"Rata-rata per trade positif dengan p = {num(p_value, 3)}. Nilai ini BELUM dikoreksi multiple testing "
            "dan satu rentang saja bukan bukti; bandingkan dengan catatan pengujian strateginya."
        )
    else:
        lines.append(
            f"Rata-rata per trade tidak dapat dibedakan dari nol (p = {num(p_value, 3)}), jadi hasil ini masih bisa "
            "dijelaskan oleh kebetulan."
        )
    gross = float(stats["gross_pnl"])
    if gross > 0 and cost > 0:
        share = 100.0 * cost / gross
        lines.append(
            f"Biaya memakan {num(share, 0)}% dari hasil sebelum biaya."
            + (" Hasil kotor habis oleh biaya." if share >= 100.0 else "")
        )
    elif gross <= 0:
        lines.append("Sebelum biaya pun hasilnya tidak positif, jadi masalahnya bukan hanya biaya.")
    if real:
        lines.append(
            "Akun asli: funding tidak ada di berkas riwayat trade, jadi hasil bersih di sini belum dipotong funding."
        )
    return lines
