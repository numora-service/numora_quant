"""Isi layar Trade Evaluation sebagai teks siap tampil. Layar hanya menata; semua hitungan ada di sini.

Dua sumber, satu bentuk keluaran:

- `SOURCE_SESSION`: sesi engine (paper, replay, demo, testnet / Binance Demo Trading).
- `SOURCE_REAL`: berkas riwayat trade akun asli yang diimpor (tanpa API key).

Waktu ditampilkan dalam WITA. Angka memakai titik ribuan dan koma desimal.
"""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from numora_quant._quant_core_calculation._4_execution_n_paper_trade import session_view as sv
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.journal import DEFAULT_RUNTIME_DIR
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.session_view import num, wita

from . import report
from . import trade_log as tl

Row = dict[str, Any]

SOURCE_SESSION = "Sesi demo"
SOURCE_REAL = "Akun asli"
SOURCES = (SOURCE_SESSION, SOURCE_REAL)
SIDES = {"": "Semua sisi", "LONG": "LONG", "SHORT": "SHORT"}
ALL_SYMBOLS = "Semua simbol"
MAX_TABLE_ROWS = 500
BREAK_TABS = {
    "Hari": "day",
    "Jam": "hour",
    "Sisi": "side",
    "Keluar": "exit",
    "Simbol": "symbol",
    "Bulan": "month",
    "R": "r",
}
BREAK_GUIDE = {
    "Hari": "Nama hari saat trade MASUK; hari dimulai 08.00 WITA.",
    "Jam": "Jam saat trade MASUK, dalam WITA.",
    "Sisi": "LONG = untung bila harga naik, SHORT = untung bila harga turun.",
    "Keluar": "Alasan trade ditutup. Akun asli tidak mencatat alasan, jadi hanya tampil '-'.",
    "Simbol": "Kontrak yang diperdagangkan.",
    "Bulan": "Bulan saat trade MASUK (hari dimulai 08.00 WITA).",
    "R": "R = hasil trade dibagi risiko awalnya (jarak ke stop). -1R = kena stop penuh.",
}
MODE_TEXT = {
    "paper": "paper (harga langsung, uang simulasi)",
    "replay": "replay (candle tersimpan)",
    "parity": "parity (uji kesamaan dengan backtest)",
    "demo": "demo (candle buatan)",
    "testnet": "testnet / Binance Demo Trading (order dikirim ke bursa simulasi)",
}
DEFAULT_FORM = {"start": "", "end": "", "side": "", "symbol": "", "capital": ""}
EMPTY_CURVE: Row = {"time": [], "pnl": [], "drawdown": []}


def empty_view(message: str = "") -> Row:
    """Layar tanpa sumber terpilih. `message` tampil sebagai peringatan."""
    return {
        "ready": False,
        "error": message,
        "about": [],
        "warnings": [],
        "lines": [],
        "summary": [],
        "costs": [],
        "curve": dict(EMPTY_CURVE),
        "breakdowns": {name: [] for name in BREAK_TABS},
        "execution": [],
        "execution_note": "",
        "execution_rows": [],
        "trades": [],
        "trades_note": "",
        "symbols": [],
        "has_r": False,
        "capital": "",
    }


# ---------------------------------------------------------------------- format
def _money(value: Any, *, signed: bool = False, digits: int = 2) -> str:
    text = num(value, digits, signed=signed)
    return text if text == "-" else f"{text} USDT"


def _pct(value: Any, digits: int = 1, *, signed: bool = False) -> str:
    text = num(value, digits, signed=signed)
    return text if text == "-" else f"{text}%"


def _hold(minutes: Any) -> str:
    if not isinstance(minutes, (int, float)) or minutes != minutes:
        return "-"
    whole = int(round(minutes))
    days, rest = divmod(whole, 1440)
    hours, mins = divmod(rest, 60)
    if days:
        return f"{days} h {hours} j"
    if hours:
        return f"{hours} j {mins:02d} m"
    return f"{mins} m"


def _line(label: str, value: str, hint: str = "") -> Row:
    return {"label": label, "value": value, "hint": hint}


def _alpha(value: float, top: float) -> str:
    """Kepekatan latar sel: nilai tertinggi paling pekat. Satu warna saja; tidak ada merah."""
    if top <= 0 or value <= 0:
        return "0"
    return f"{0.1 + 0.7 * max(0.0, value) / top:.2f}"


def parse_capital(text: Any) -> float | None:
    """Modal awal dari isian bebas. Kosong, bukan angka, atau tidak positif menjadi None."""
    raw = str(text).strip()
    value, _ = tl._number(raw.replace(".", "").replace(",", ".") if "," in raw else raw)
    return value if value is not None and value > 0 else None


# ---------------------------------------------------------------------- bagian layar
def _summary(stats: Mapping[str, Any]) -> list[Row]:
    n = stats["n_trades"]
    capital = stats["capital"]
    net = _money(stats["net_pnl"], signed=True)
    if capital is not None:
        net += f" ({_pct(stats['return_pct'], 2, signed=True)} dari modal awal {num(capital)})"
    drawdown = _money(stats["drawdown"])
    if stats["drawdown_pct"] is not None:
        drawdown += f" ({_pct(stats['drawdown_pct'], 2)})"
    rows = [
        _line("Jumlah trade", f"{n} ({stats['wins']} menang, {stats['losses']} rugi, {stats['flat']} impas)"),
        _line("Rentang", f"{wita(stats['first_ms'])} s.d. {wita(stats['last_ms'])} WITA" if n else "-"),
        _line("Hasil bersih", net, "Sudah dipotong semua biaya yang tercatat."),
        _line("Sebelum biaya", _money(stats["gross_pnl"], signed=True)),
        _line("Trade menang", _pct(stats["win_rate_pct"]), "Porsi trade dengan hasil bersih di atas nol."),
        _line(
            "Profit factor",
            num(stats["profit_factor"]),
            "Jumlah untung dibagi jumlah rugi (sesudah biaya). Di bawah 1 = rugi. '-' = belum ada trade rugi.",
        ),
        _line("Rata-rata per trade", _money(stats["expectancy"], signed=True), "Hasil bersih dibagi jumlah trade."),
        _line(
            "Rata-rata menang / rugi",
            f"{_money(stats['avg_win'], signed=True)} / {_money(stats['avg_loss'], signed=True)}",
            "Dibandingkan dengan porsi menang: menang jarang tetapi besar bisa tetap menutup rugi kecil yang sering.",
        ),
        _line("Terbaik / terburuk", f"{_money(stats['best'], signed=True)} / {_money(stats['worst'], signed=True)}"),
        _line(
            "Rata-rata R",
            f"{num(stats['mean_r'], 2, signed=True)} R (median {num(stats['median_r'], 2, signed=True)} R)"
            if stats["r_count"]
            else "- (sumber ini tidak mencatat risiko awal)",
            "R = hasil dibagi risiko awal trade. Rata-rata R di atas nol berarti rata-rata trade menutup risikonya.",
        ),
        _line("Rugi beruntun terpanjang", f"{stats['losing_streak']} trade"),
        _line(
            "Penurunan terdalam",
            drawdown,
            "Jarak terjauh dari puncak hasil kumulatif ke lembah sesudahnya, dihitung tiap trade selesai.",
        ),
        _line("Lama pegang", f"rata-rata {_hold(stats['hold_mean'])}, median {_hold(stats['hold_median'])}"),
        _line(
            "Uji rata-rata di atas nol",
            f"t = {num(stats['t_stat'], 2, signed=True)}, p = {num(stats['p_value'], 3)}",
            f"Uji t satu sisi atas {stats['test_basis']}. p kecil = sulit dijelaskan kebetulan. Belum dikoreksi "
            "multiple testing.",
        ),
    ]
    return rows


def _costs(stats: Mapping[str, Any], *, real: bool) -> list[Row]:
    funding = _money(stats["funding"], digits=4) if stats["funding_known"] else "tidak ada di berkas"
    slippage = "sudah termasuk di harga isian" if real else _money(stats["slippage_cost"], digits=4)
    return [
        _line("Biaya total", _money(stats["total_cost"], digits=4), "Fee + slippage + funding yang tercatat."),
        _line("Fee", _money(stats["fees"], digits=4)),
        _line("Slippage", slippage, "Selisih harga isian terhadap harga acuan."),
        _line("Funding", funding, "Bayaran berkala antara pemegang long dan short di kontrak perpetual."),
        _line("Nilai transaksi", _money(stats["notional"]), "Jumlah harga kali ukuran, masuk dan keluar."),
        _line(
            "Biaya per nilai transaksi",
            f"{num(stats['cost_bps'], 2)} bps" if stats["cost_bps"] is not None else "-",
            "1 bps = 0,01%. Bandingkan dengan biaya yang dipakai saat backtest.",
        ),
    ]


def _break_rows(rows: Sequence[Mapping[str, Any]]) -> list[Row]:
    top_share = max((row["share_pct"] for row in rows), default=0.0)
    top_win = max((row.get("win_rate_pct", 0.0) for row in rows), default=0.0)
    shown = []
    for row in rows:
        has_win = "win_rate_pct" in row
        shown.append(
            {
                "label": str(row["label"]),
                "n": str(row["n"]),
                "share": _pct(row["share_pct"]),
                "share_alpha": _alpha(row["share_pct"], top_share),
                "win_rate": _pct(row["win_rate_pct"]) if has_win else "-",
                "win_alpha": _alpha(row["win_rate_pct"], top_win) if has_win else "0",
                "net_pnl": num(row["net_pnl"], 2, signed=True),
                "mean_pnl": num(row.get("mean_pnl"), 2, signed=True),
                "cost": num(row.get("cost"), 2),
                "mean_r": num(row.get("mean_r"), 2, signed=True),
            }
        )
    return shown


def _trade_rows(trades: Sequence[Mapping[str, Any]]) -> list[Row]:
    rows = []
    total = 0.0
    for number, trade in enumerate(trades, start=1):
        total += float(trade["net_pnl"])
        rows.append(
            {
                "no": str(number),
                "symbol": str(trade["symbol"]),
                "entry_time": wita(trade["entry_time"]),
                "exit_time": wita(trade["exit_time"]),
                "side": str(trade["side"]),
                "qty": num(trade["qty"], 3),
                "entry_price": num(trade["entry_price"]),
                "exit_price": num(trade["exit_price"]),
                "exit_reason": str(trade["exit_reason"]),
                "hold": _hold((trade["exit_time"] - trade["entry_time"]) / 60_000),
                "costs": num(report.trade_cost(trade), 4),
                "net_pnl": num(trade["net_pnl"], 4, signed=True),
                "r_multiple": num(trade["r_multiple"], 2, signed=True),
                "cumulative": num(total, 2, signed=True),
            }
        )
    rows.reverse()  # terbaru di atas
    return rows[:MAX_TABLE_ROWS]


def _curve(trades: Sequence[Mapping[str, Any]]) -> Row:
    points = report.curve(trades)
    return {
        "time": [wita(time_ms, seconds=True) for time_ms in points["time_ms"]],
        "pnl": points["pnl"],
        "drawdown": points["drawdown"],
    }


def _session_about(loaded: Mapping[str, Any]) -> tuple[list[Row], list[str], float | None]:
    info, identity = loaded["info"], loaded["identity"]
    mode = str(info.get("mode") or "")
    capital = identity.get("initial_equity")
    capital = float(capital) if isinstance(capital, (int, float)) and capital > 0 else None
    fee, slip = identity.get("fee_rate"), identity.get("slippage_rate")
    model = "-"
    if isinstance(fee, (int, float)) and isinstance(slip, (int, float)):
        model = f"fee {num(fee * 10_000, 1)} bps, slippage {num(slip * 10_000, 1)} bps per sisi"
    about = [
        _line("Sesi", str(loaded["name"])),
        _line("Mode", MODE_TEXT.get(mode, mode or "tidak tercatat")),
        _line("Sumber data", str(info.get("data_source") or "-")),
        _line("Strategi", str(identity.get("strategy") or "-")),
        _line("Simbol dan candle", f"{identity.get('symbol', '-')}, {identity.get('timeframe_minutes', '-')} menit"),
        _line("Modal awal", _money(capital)),
        _line("Model biaya paper", model, "Biaya yang dikenakan akun paper pada tiap isian."),
        _line("Cermin ke bursa", "ya (ada catatan order bursa)" if loaded["mirrored"] else "tidak"),
        _line("Catatan tracker", str(info.get("tracker_id") or "-")),
        _line("Hipotesis", str(info.get("hypothesis") or "-")),
    ]
    warnings = []
    if str(info.get("data_source")) == "synthetic":
        warnings.append("Sesi ini memakai candle BUATAN. Angkanya hanya contoh tampilan, bukan hasil pasar.")
    if loaded["skipped"]:
        warnings.append(f"{loaded['skipped']} baris trade tidak utuh dan dilewati.")
    return about, warnings, capital


def _session_execution(loaded: Mapping[str, Any]) -> tuple[list[Row], str, list[Row]]:
    if not loaded["mirrored"]:
        note = (
            "Sesi ini tidak mengirim order ke bursa, jadi tidak ada isian bursa untuk dibandingkan. Harga isian dan "
            "biaya berasal dari model akun paper (lihat Model biaya paper)."
        )
        return [], note, []
    data = report.session_execution(loaded["orders"])
    codes = ", ".join(f"kode {code}: {count}" for code, count in data["reject_codes"].items())
    lines = [
        _line("Order dikirim", str(data["sent"])),
        _line("Terisi", str(data["filled"])),
        _line("Ditolak bursa", f"{data['rejected']}" + (f" ({codes})" if codes else "")),
        _line("Nasib tidak diketahui", str(data["unknown"]), "Order yang jawabannya tidak sampai (mis. jaringan)."),
        _line(
            "Selisih isian rata-rata",
            f"{num(data['slip_mean'], 2, signed=True)} bps (median {num(data['slip_median'], 2, signed=True)} bps, "
            f"terburuk {num(data['slip_worst'], 2, signed=True)} bps; {data['slip_count']} isian)",
            "Positif = isian bursa lebih buruk daripada harga acuan akun paper. 1 bps = 0,01%.",
        ),
        _line(
            "Perkiraan selisih dalam USDT",
            _money(data["slip_cost"], signed=True, digits=4),
            "Selisih isian dikali nilai isiannya. Positif = bursa lebih mahal daripada acuan paper.",
        ),
        _line(
            "Jeda sampai terisi",
            f"rata-rata {num(data['delay_mean'], 0)} ms, median {num(data['delay_median'], 0)} ms",
            "Dari waktu kejadian di engine sampai jawaban bursa.",
        ),
    ]
    rows = [
        {
            "event": str(row["event"]),
            "n": str(row["n"]),
            "slip": num(row["slip_mean"], 2, signed=True),
            "delay": num(row["delay_mean"], 0),
        }
        for row in data["events"]
    ]
    note = (
        "Hasil trade di halaman ini dihitung akun paper. Baris di bawah mengukur seberapa jauh isian bursa simulasi "
        "meleset dari harga acuan paper; selisih itu ikut memuat gerak harga selama jeda pengiriman."
    )
    return lines, note, rows


def _real_about(name: str, fills: Sequence[Mapping[str, Any]], notes: Mapping[str, Any]) -> tuple[list[Row], list[str]]:
    symbols = sorted({str(fill["symbol"]) for fill in fills})
    first = min((fill["time_ms"] for fill in fills), default=None)
    last = max((fill["time_ms"] for fill in fills), default=None)
    about = [
        _line("Berkas", name),
        _line("Jumlah isian", str(len(fills)), "Satu baris berkas = satu isian order."),
        _line("Simbol", ", ".join(symbols) or "-"),
        _line("Rentang isian", f"{wita(first)} s.d. {wita(last)} WITA"),
        _line("Modal awal", "isi di kartu Sumber untuk angka persen"),
    ]
    warnings = []
    if notes["orphans"]:
        warnings.append(
            f"{notes['orphans']} isian penutup tidak punya pembuka di berkas (berkas mulai di tengah posisi) dan "
            "tidak dinilai. Unduh riwayat dari tanggal saat posisi masih kosong."
        )
    for position in notes["open_positions"]:
        warnings.append(
            f"Posisi {position['symbol']} {num(position['qty'], 4, signed=True)} sejak {wita(position['since_ms'])} "
            "WITA belum tertutup di akhir berkas dan tidak dinilai."
        )
    for asset, amount in notes["other_fees"].items():
        warnings.append(
            f"Fee {num(amount, 6)} {asset} dibayar dengan aset lain dan TIDAK dikurangkan dari hasil bersih, karena "
            "nilainya dalam USDT tidak ada di berkas."
        )
    return about, warnings


def _real_execution(trades: Sequence[Mapping[str, Any]]) -> tuple[list[Row], str, list[Row]]:
    data = report.real_execution(trades)
    maker = "tidak ada di berkas" if data["maker_pct"] is None else _pct(data["maker_pct"])
    lines = [
        _line("Nilai transaksi", _money(data["notional"])),
        _line(
            "Tarif fee nyata",
            f"{num(data['fee_bps'], 2)} bps" if data["fee_bps"] is not None else "-",
            "Fee dibagi nilai transaksi. 1 bps = 0,01%. Bandingkan dengan fee yang dipakai saat backtest.",
        ),
        _line(
            "Porsi maker",
            maker,
            "Porsi nilai transaksi yang terisi sebagai order menunggu (maker). Sisanya taker; fee taker lebih mahal.",
        ),
        _line("Isian per trade", num(data["fills_per_trade"], 1), "Banyak isian berarti order terpecah-pecah."),
    ]
    note = (
        "Angka akun asli berasal dari berkas yang diimpor. Slippage tidak bisa dipisahkan karena berkas hanya "
        "memuat harga isian, bukan harga yang diniatkan."
    )
    return lines, note, []


# ---------------------------------------------------------------------- pintu masuk
def sources(runtime_dir: str | Path = DEFAULT_RUNTIME_DIR, real_dir: str | Path = tl.REAL_DIR) -> Row:
    """Nama sesi engine dan nama berkas impor yang tersedia, terbaru di atas."""
    return {
        "sessions": [row["name"] for row in sv.list_sessions(runtime_dir)],
        "imports": tl.list_imports(real_dir),
    }


def filtered(all_trades: Sequence[Mapping[str, Any]], form: Mapping[str, str]) -> list[Row]:
    """Trade yang lolos saringan layar (tanggal masuk, sisi, simbol), urut seperti semula."""
    symbols = {str(trade["symbol"]) for trade in all_trades}
    symbol = form.get("symbol", "")
    return report.select(
        all_trades,
        start=form.get("start", ""),
        end=form.get("end", ""),
        side=form.get("side", "") if form.get("side", "") in ("LONG", "SHORT") else "",
        symbol=symbol if symbol in symbols else "",
    )


def build(
    source: str,
    name: str,
    form: Mapping[str, str],
    *,
    runtime_dir: str | Path = DEFAULT_RUNTIME_DIR,
    real_dir: str | Path = tl.REAL_DIR,
) -> Row:
    """Seluruh isi layar untuk satu sumber dan satu saringan. Tidak pernah melempar: galat menjadi `error`."""
    if not name:
        hint = (
            "Belum ada sesi. Jalankan sesi di halaman Execution terlebih dahulu."
            if source == SOURCE_SESSION
            else "Belum ada berkas. Impor riwayat trade akun asli di kartu Sumber."
        )
        return empty_view(hint)
    real = source == SOURCE_REAL
    try:
        if real:
            fills = tl.load_import(real_dir, name)
            all_trades, notes = tl.build_trades(fills)
            about, warnings = _real_about(name, fills, notes)
            capital = parse_capital(form.get("capital", ""))
        else:
            loaded = tl.load_session(runtime_dir, name)
            all_trades = loaded["trades"]
            about, warnings, capital = _session_about(loaded)
    except (sv.ViewError, tl.ImportFailed) as exc:
        return empty_view(str(exc))
    symbols = sorted({str(trade["symbol"]) for trade in all_trades})
    trades = filtered(all_trades, form)
    stats = report.summarize(trades, capital)
    if len(trades) != len(all_trades):
        warnings.append(f"Saringan aktif: {len(trades)} dari {len(all_trades)} trade dinilai.")
    breakdowns = {
        label: _break_rows(report.r_distribution(trades) if key == "r" else report.breakdown(trades, key))
        for label, key in BREAK_TABS.items()
    }
    execution, execution_note, execution_rows = _real_execution(trades) if real else _session_execution(loaded)
    capped = len(trades) > MAX_TABLE_ROWS
    view = empty_view()
    view.update(
        {
            "ready": True,
            "about": about,
            "warnings": warnings,
            "lines": report.conclusion(stats, real=real),
            "summary": _summary(stats),
            "costs": _costs(stats, real=real),
            "curve": _curve(trades),
            "breakdowns": breakdowns,
            "execution": execution,
            "execution_note": execution_note,
            "execution_rows": execution_rows,
            "trades": _trade_rows(trades),
            "trades_note": f"Menampilkan {MAX_TABLE_ROWS} trade terbaru dari {len(trades)}." if capped else "",
            "symbols": symbols,
            "has_r": stats["r_count"] > 0,
            "capital": "" if capital is None else num(capital),
        }
    )
    return view


def import_file(data: bytes, filename: str, *, real_dir: str | Path = tl.REAL_DIR) -> tuple[str, str]:
    """Baca berkas unggahan dan simpan isiannya. Mengembalikan `(nama simpanan, pesan ringkas)`.

    Raises:
        tl.ImportFailed: Berkas tidak bisa dibaca; tidak ada yang disimpan.
    """
    fills, notes = tl.parse_fills(data, filename)
    trades, built = tl.build_trades(fills)
    name = tl.save_import(real_dir, filename, fills)
    parts = [f"{notes['fills']} isian terbaca menjadi {len(trades)} trade selesai"]
    if notes["skipped"]:
        reasons = "; ".join(f"{text}: {count}" for text, count in notes["skip_reasons"].items())
        parts.append(f"{notes['skipped']} baris dilewati ({reasons})")
    if notes["duplicates"]:
        parts.append(f"{notes['duplicates']} baris kembar dibuang")
    if not notes["has_pnl"]:
        parts.append("kolom laba terealisasi tidak ada, jadi hasil dihitung dari harga masuk rata-rata")
    if not notes["has_fee"]:
        parts.append("kolom fee tidak ada, jadi fee dihitung nol")
    if built["open_positions"]:
        parts.append(f"{len(built['open_positions'])} posisi belum tertutup")
    return name, "Berkas disimpan sebagai '" + name + "': " + "; ".join(parts) + "."
