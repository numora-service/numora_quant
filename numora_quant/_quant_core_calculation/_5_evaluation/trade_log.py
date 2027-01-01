"""Catatan trade dari dua sumber, dibawa ke SATU bentuk supaya dinilai dengan hitungan yang sama.

Sumber 1, sesi engine (`runtime/live/<nama>/`): paper, replay, demo, dan testnet / Binance Demo Trading. Trade
sudah utuh di `trades.jsonl`; catatan order bursa (bila sesi dicerminkan) ada di `orders.jsonl`.

Sumber 2, akun asli: berkas riwayat trade Binance Futures yang diunduh sendiri lalu diimpor. Aplikasi TIDAK
memakai API key asli, jadi tidak ada yang ditarik dari akun. Berkas memuat ISIAN (satu baris per isian order),
bukan trade utuh. Isian disusun menjadi trade: satu trade = posisi dari kosong sampai kosong lagi per simbol.

Bentuk satu trade (kunci sama dengan `trades.jsonl` engine bila ada padanannya):
`symbol, side, qty, entry_time, exit_time, entry_price, exit_price, exit_reason, gross_pnl, fees,
slippage_cost, funding, net_pnl, r_multiple, return_pct, fills, notional, maker_notional`.
Yang tidak diketahui sumbernya diisi None, tidak dikarang (mis. R dan funding untuk akun asli).
"""

import csv
import io
import json
import math
import re
import zipfile
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from numora_quant._quant_core_calculation._4_execution_n_paper_trade import session_view as sv
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.exchange_mirror import ORDERS_FILE
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.journal import DEFAULT_RUNTIME_DIR

Row = dict[str, Any]

REAL_DIR = DEFAULT_RUNTIME_DIR.parent / "real"
IMPORT_SUFFIX = ".jsonl"
MAX_IMPORT_BYTES = 20 * 1024 * 1024
QUOTE_ASSETS = ("USDT", "USDC", "FDUSD", "BUSD")

# Nama kolom yang dikenali, sesudah huruf dikecilkan dan tanda baca dibuang. Baris pertama tiap kelompok adalah
# nama resmi `GET /fapi/v1/userTrades`; sisanya nama yang umum dipakai berkas ekspor (belum terverifikasi resmi).
ALIASES: dict[str, tuple[str, ...]] = {
    "time": ("time", "dateutc", "timeutc", "date", "datetime", "tradetime", "createtime", "timestamp"),
    "symbol": ("symbol", "pair", "contract", "market"),
    "side": ("side", "direction"),
    "price": ("price", "avgprice", "fillprice", "tradeprice"),
    "qty": ("qty", "quantity", "executedqty", "executed", "filled", "size"),
    "quote": ("quoteqty", "amount", "total", "notional", "quotequantity"),
    "fee": ("commission", "fee", "fees", "tradingfee"),
    "fee_asset": ("commissionasset", "feecoin", "feeasset", "feecurrency"),
    "pnl": ("realizedpnl", "realizedprofit", "realisedpnl", "realisedprofit", "closedpnl", "closingpnl", "pnl"),
    "maker": ("maker", "ismaker", "role", "liquidity"),
    "position_side": ("positionside",),
    "id": ("id", "tradeid", "tradeno"),
    "order_id": ("orderid", "orderno"),
}
REQUIRED = ("time", "symbol", "side", "price", "qty")
_NUMBER = re.compile(r"[-+]?(?:\d[\d,]*\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_SHORT_YEAR = re.compile(r"^(\d{2})-(\d{2})-(\d{2})(\D|$)")
_EXCEL_EPOCH = datetime(1899, 12, 30, tzinfo=UTC)
_XLSX_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


class ImportFailed(ValueError):
    """Berkas riwayat trade tidak bisa dibaca; pesannya untuk ditampilkan apa adanya."""


# ---------------------------------------------------------------------- sumber 1: sesi engine
def _float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def session_trade(row: Mapping[str, Any], symbol: str) -> Row | None:
    """Satu baris `trades.jsonl` dalam bentuk bersama. None bila baris tidak punya waktu atau hasil bersih."""
    entry, leave, net = _float(row.get("entry_time")), _float(row.get("exit_time")), _float(row.get("net_pnl"))
    if entry is None or leave is None or net is None:
        return None
    qty = _float(row.get("qty")) or 0.0
    entry_price, exit_price = _float(row.get("entry_price")), _float(row.get("exit_price"))
    notional = qty * ((entry_price or 0.0) + (exit_price or 0.0))
    return {
        "symbol": symbol,
        "side": str(row.get("side", "-")),
        "qty": qty,
        "entry_time": int(entry),
        "exit_time": int(leave),
        "entry_price": entry_price,
        "exit_price": exit_price,
        "exit_reason": str(row.get("exit_reason") or "-"),
        "stop": _float(row.get("stop")),
        "take_profit": _float(row.get("take_profit")),
        "gross_pnl": _float(row.get("gross_pnl")),
        "fees": _float(row.get("fees")) or 0.0,
        "slippage_cost": _float(row.get("slippage_cost")) or 0.0,
        "funding": _float(row.get("funding")) or 0.0,
        "net_pnl": net,
        "r_multiple": _float(row.get("r_multiple")),
        "return_pct": _float(row.get("return_pct")),
        "fills": None,
        "notional": notional,
        "maker_notional": None,
    }


def load_session(runtime_dir: str | Path, name: str) -> Row:
    """Trade, identitas, dan catatan order bursa satu sesi engine.

    Raises:
        sv.ViewError: Nama sesi tidak sah atau sesinya tidak ada.
    """
    folder = sv.session_dir(runtime_dir, name)
    journal = sv._cached(folder / "journal.jsonl", sv._parse_lines, [])
    state = sv._cached(folder / "state.json", sv._parse_object, {})
    engine = state.get("engine") if isinstance(state, dict) else None
    identity = engine.get("identity") if isinstance(engine, dict) else None
    identity = identity if isinstance(identity, dict) else {}
    symbol = str(identity.get("symbol") or "-")
    raw = sv._cached(folder / "trades.jsonl", sv._parse_lines, [])
    trades = [trade for trade in (session_trade(row, symbol) for row in raw) if trade is not None]
    orders_path = folder / ORDERS_FILE
    return {
        "name": folder.name,
        "info": sv._start_info(journal),
        "identity": dict(identity),
        "trades": trades,
        "skipped": len(raw) - len(trades),
        "orders": sv._cached(orders_path, sv._parse_lines, []),
        "mirrored": orders_path.exists(),
    }


# ---------------------------------------------------------------------- sumber 2: membaca berkas
def _key(header: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(header).lower())


def _number(text: Any) -> tuple[float | None, str]:
    """Angka di awal teks dan huruf sesudahnya (mis. '0.0123 USDT' -> 0.0123, 'USDT'). Koma = pemisah ribuan."""
    if isinstance(text, bool) or text is None:
        return None, ""
    if isinstance(text, (int, float)):
        return (float(text), "") if math.isfinite(text) else (None, "")
    raw = str(text).strip()
    found = _NUMBER.match(raw)
    if found is None:
        return None, ""
    try:
        value = float(found.group(0).replace(",", ""))
    except ValueError:
        return None, ""
    return (value if math.isfinite(value) else None), raw[found.end() :].strip().upper()


def _time_ms(text: Any) -> int | None:
    """Waktu isian dalam milidetik UTC. Teks tanpa zona dianggap UTC (kolom ekspor bernama `Date(UTC)`)."""
    value, rest = _number(text)
    raw = str(text).strip()
    if value is not None and not rest and _NUMBER.fullmatch(raw):
        if value >= 1e11:
            return int(value)  # milidetik
        if value >= 1e9:
            return int(value * 1000)  # detik
        if 20_000 <= value <= 80_000:  # nomor hari Excel (1954 sampai 2119)
            return int((_EXCEL_EPOCH + timedelta(days=value)).timestamp() * 1000)
        return None
    raw = _SHORT_YEAR.sub(r"20\1-\2-\3\4", raw.replace("/", "-"))
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return int(moment.timestamp() * 1000)


def _flag(text: Any) -> bool | None:
    word = str(text).strip().lower()
    if word in ("true", "1", "yes", "maker", "m"):
        return True
    if word in ("false", "0", "no", "taker", "t"):
        return False
    return None


def _xlsx_rows(data: bytes) -> list[list[str]]:
    """Baris lembar pertama berkas .xlsx, dibaca dengan pustaka bawaan Python (tanpa dependensi tambahan)."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as book:
            names = book.namelist()
            shared: list[str] = []
            if "xl/sharedStrings.xml" in names:
                root = ElementTree.fromstring(book.read("xl/sharedStrings.xml"))
                shared = ["".join(t.text or "" for t in item.iter(f"{_XLSX_NS}t")) for item in root]
            sheets = sorted(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            if not sheets:
                raise ImportFailed("Berkas .xlsx tidak punya lembar kerja.")
            sheet = ElementTree.fromstring(book.read(sheets[0]))
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError) as exc:
        raise ImportFailed("Berkas .xlsx tidak bisa dibuka. Simpan ulang sebagai CSV lalu impor lagi.") from exc
    rows: list[list[str]] = []
    for line in sheet.iter(f"{_XLSX_NS}row"):
        cells: list[str] = []
        for cell in line.iter(f"{_XLSX_NS}c"):
            letters = re.sub(r"\d", "", cell.get("r", ""))
            column = len(cells)
            if letters:
                column = 0
                for letter in letters:
                    column = column * 26 + ord(letter.upper()) - 64
                column -= 1
            kind = cell.get("t", "")
            if kind == "inlineStr":
                text = "".join(t.text or "" for t in cell.iter(f"{_XLSX_NS}t"))
            else:
                node = cell.find(f"{_XLSX_NS}v")
                text = "" if node is None or node.text is None else node.text
                if kind == "s" and text.isdigit() and int(text) < len(shared):
                    text = shared[int(text)]
            while len(cells) < column:
                cells.append("")
            cells.append(text)
        rows.append(cells)
    return rows


def _table(rows: list[list[str]]) -> list[Row]:
    """Baris pertama yang memuat kolom wajib dipakai sebagai judul; baris di atasnya (catatan ekspor) dilewati."""
    for index, line in enumerate(rows[:20]):
        keys = [_key(cell) for cell in line]
        if sum(1 for name in REQUIRED if any(alias in keys for alias in ALIASES[name])) >= len(REQUIRED) - 1:
            body = [cells for cells in rows[index + 1 :] if any(str(cell).strip() for cell in cells)]
            return [dict(zip(line, cells, strict=False)) for cells in body]
    return [dict(zip(rows[0], body, strict=False)) for body in rows[1:]] if rows else []


def _raw_rows(data: bytes, filename: str) -> list[Row]:
    if data[:2] == b"PK" or filename.lower().endswith(".xlsx"):
        return _table(_xlsx_rows(data))
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    stripped = text.lstrip()
    if stripped[:1] in ("[", "{"):
        try:
            value = json.loads(stripped)
        except json.JSONDecodeError:
            rows = [json.loads(line) for line in stripped.splitlines() if line.strip().startswith("{")]
            return [row for row in rows if isinstance(row, dict)]
        if isinstance(value, dict):
            inner = next((v for v in value.values() if isinstance(v, list)), None)
            value = inner if inner is not None else [value]
        return [row for row in value if isinstance(row, dict)]
    head = text[:4096]
    delimiter = max((",", ";", "\t"), key=head.count)
    return _table([list(line) for line in csv.reader(io.StringIO(text), delimiter=delimiter)])


def parse_fills(data: bytes, filename: str = "") -> tuple[list[Row], Row]:
    """Baca berkas riwayat trade (CSV, XLSX, atau JSON jawaban `userTrades`) menjadi daftar isian.

    Mengembalikan `(isian, catatan)`. Isian terurut waktu dan tanpa kembaran. Catatan memuat jumlah baris yang
    dilewati beserta contoh alasannya, supaya tidak ada baris yang hilang diam-diam.

    Raises:
        ImportFailed: Berkas terlalu besar, kosong, rusak, atau kolom wajibnya tidak ada.
    """
    if len(data) > MAX_IMPORT_BYTES:
        raise ImportFailed(f"Berkas lebih besar dari {MAX_IMPORT_BYTES // (1024 * 1024)} MB.")
    try:
        rows = _raw_rows(data, filename)
    except (json.JSONDecodeError, csv.Error) as exc:
        raise ImportFailed(f"Berkas tidak bisa dibaca: {exc}") from exc
    if not rows:
        raise ImportFailed("Berkas tidak memuat baris data.")
    headers = {_key(header): header for header in rows[0]}
    column = {name: next((headers[a] for a in aliases if a in headers), None) for name, aliases in ALIASES.items()}
    missing = [name for name in REQUIRED if column[name] is None]
    if missing:
        found = ", ".join(str(header) for header in rows[0]) or "-"
        raise ImportFailed(
            f"Kolom wajib tidak ditemukan: {', '.join(missing)}. Kolom di berkas: {found}. Yang dibutuhkan: waktu, "
            "simbol, sisi (BUY/SELL), harga, dan jumlah per isian."
        )
    fills: list[Row] = []
    seen: set[tuple[Any, ...]] = set()
    reasons: dict[str, int] = {}
    duplicates = 0

    def skip(reason: str) -> None:
        reasons[reason] = reasons.get(reason, 0) + 1

    def cell(row: Mapping[str, Any], name: str) -> Any:
        header = column[name]
        return None if header is None else row.get(header)

    for row in rows:
        time_ms = _time_ms(cell(row, "time"))
        symbol = str(cell(row, "symbol") or "").strip().upper()
        side = str(cell(row, "side") or "").strip().upper()
        price, _ = _number(cell(row, "price"))
        qty, _ = _number(cell(row, "qty"))
        if time_ms is None:
            skip("waktu tidak terbaca")
            continue
        if not symbol:
            skip("simbol kosong")
            continue
        if side not in ("BUY", "SELL"):
            skip("sisi bukan BUY/SELL")
            continue
        if price is None or price <= 0 or qty is None or qty <= 0:
            skip("harga atau jumlah tidak sah")
            continue
        fee, suffix = _number(cell(row, "fee"))
        asset = str(cell(row, "fee_asset") or "").strip().upper() or suffix
        pnl, _ = _number(cell(row, "pnl"))
        quote, _ = _number(cell(row, "quote"))
        position_side = str(cell(row, "position_side") or "BOTH").strip().upper() or "BOTH"
        trade_id = str(cell(row, "id") or "").strip()
        mark = (symbol, trade_id) if trade_id else (symbol, time_ms, side, price, qty, fee, pnl)
        if mark in seen:
            duplicates += 1
            continue
        seen.add(mark)
        fills.append(
            {
                "time_ms": time_ms,
                "symbol": symbol,
                "side": side,
                "price": price,
                "qty": qty,
                "quote": quote if quote is not None and quote > 0 else price * qty,
                "fee": abs(fee) if fee is not None else 0.0,
                "fee_asset": asset,
                "pnl": pnl,
                "maker": None if column["maker"] is None else _flag(cell(row, "maker")),
                "position_side": position_side if position_side in ("LONG", "SHORT") else "BOTH",
                "id": trade_id,
                "order_id": str(cell(row, "order_id") or "").strip(),
            }
        )
    if not fills:
        detail = "; ".join(f"{text} ({count})" for text, count in reasons.items()) or "tidak ada baris"
        raise ImportFailed(f"Tidak ada isian yang terbaca dari {len(rows)} baris: {detail}.")
    order = sorted(range(len(fills)), key=lambda i: (fills[i]["time_ms"], _id_rank(fills[i]["id"]), i))
    notes = {
        "rows": len(rows),
        "fills": len(fills),
        "skipped": sum(reasons.values()),
        "skip_reasons": reasons,
        "duplicates": duplicates,
        "has_pnl": column["pnl"] is not None,
        "has_fee": column["fee"] is not None,
        "has_maker": column["maker"] is not None,
    }
    return [fills[i] for i in order], notes


def _id_rank(text: str) -> int:
    return int(text) if text.isdigit() else 0


# ---------------------------------------------------------------------- sumber 2: isian -> trade
def _quote_of(symbol: str) -> str:
    return next((asset for asset in QUOTE_ASSETS if symbol.endswith(asset)), "")


def _dec(value: float) -> Decimal:
    try:
        return Decimal(repr(float(value)))
    except InvalidOperation:  # pragma: no cover - angka sudah disaring saat dibaca
        return Decimal(0)


class _Episode:
    """Satu posisi dari kosong sampai kosong lagi."""

    def __init__(self, symbol: str, direction: int) -> None:
        self.symbol, self.direction = symbol, direction
        self.entry_qty = self.entry_value = self.exit_qty = self.exit_value = 0.0
        self.gross = self.fees = self.notional = self.maker_notional = 0.0
        self.entry_time: int | None = None
        self.exit_time: int | None = None
        self.fills = 0
        self.maker_known = True

    def add(self, fill: Mapping[str, Any], qty: float, share: float, *, closing: bool, fee: float) -> None:
        price = float(fill["price"])
        self.fills += 1
        self.fees += fee * share
        self.notional += qty * price
        if fill["maker"] is None:
            self.maker_known = False
        elif fill["maker"]:
            self.maker_notional += qty * price
        if closing:
            pnl = fill["pnl"]
            if pnl is None:  # berkas tanpa kolom laba: dihitung dari harga masuk rata-rata
                pnl = (price - self.entry_value / self.entry_qty) * qty * self.direction if self.entry_qty else 0.0
            self.gross += float(pnl)
            self.exit_qty += qty
            self.exit_value += qty * price
            self.exit_time = int(fill["time_ms"])
        else:
            self.entry_qty += qty
            self.entry_value += qty * price
            if self.entry_time is None:
                self.entry_time = int(fill["time_ms"])

    def trade(self) -> Row:
        return {
            "symbol": self.symbol,
            "side": "LONG" if self.direction > 0 else "SHORT",
            "qty": self.entry_qty,
            "entry_time": self.entry_time,
            "exit_time": self.exit_time,
            "entry_price": self.entry_value / self.entry_qty if self.entry_qty else None,
            "exit_price": self.exit_value / self.exit_qty if self.exit_qty else None,
            "exit_reason": "-",
            "stop": None,  # berkas riwayat trade tidak memuat stop loss dan take profit
            "take_profit": None,
            "gross_pnl": self.gross,
            "fees": self.fees,
            "slippage_cost": 0.0,
            "funding": None,
            "net_pnl": self.gross - self.fees,
            "r_multiple": None,
            "return_pct": None,
            "fills": self.fills,
            "notional": self.notional,
            "maker_notional": self.maker_notional if self.maker_known else None,
        }


def build_trades(fills: Iterable[Mapping[str, Any]]) -> tuple[list[Row], Row]:
    """Susun isian menjadi trade utuh. Mengembalikan `(trade, catatan)`.

    Aturan, dihitung terpisah per simbol (dan per `positionSide` pada mode hedge):

    - Trade dibuka oleh isian pertama saat posisi kosong, dan selesai saat posisi kembali tepat nol.
    - Isian yang membalik posisi dipecah: bagian penutup masuk trade lama, sisanya membuka trade baru. Fee dibagi
      menurut jumlah; laba terealisasi seluruhnya milik bagian penutup.
    - Harga masuk dan keluar = rata-rata tertimbang jumlah. Hasil kotor = jumlah laba terealisasi dari berkas
      (dihitung dari harga bila kolomnya tidak ada). Hasil bersih = hasil kotor dikurangi fee.
    - Fee yang dibayar dengan aset lain (mis. BNB) TIDAK dikurangkan karena nilainya dalam USDT tidak ada di
      berkas; jumlahnya dilaporkan di catatan.
    - Isian penutup saat posisi tercatat kosong (berkas mulai di tengah posisi) dilewati dan dihitung.
    - Posisi yang belum tertutup di akhir berkas tidak dinilai dan dilaporkan di catatan.
    - Funding tidak ada di berkas riwayat trade, jadi hasil bersih akun asli belum dipotong funding.
    """
    books: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for fill in fills:
        books.setdefault((str(fill["symbol"]), str(fill["position_side"])), []).append(fill)
    trades: list[Row] = []
    other_fees: dict[str, float] = {}
    open_positions: list[Row] = []
    orphans = 0
    for (symbol, _side), book in books.items():
        quote = _quote_of(symbol)
        held = Decimal(0)
        episode: _Episode | None = None
        for fill in sorted(book, key=lambda f: (f["time_ms"], _id_rank(str(f["id"])))):
            asset = str(fill["fee_asset"])
            fee = float(fill["fee"])
            if asset and asset != quote and fee:
                other_fees[asset] = other_fees.get(asset, 0.0) + fee
                fee = 0.0
            amount = _dec(fill["qty"])
            signed = amount if fill["side"] == "BUY" else -amount
            if held == 0:
                if fill["pnl"] is not None and fill["pnl"] != 0:
                    orphans += 1
                    continue
                episode = _Episode(symbol, 1 if signed > 0 else -1)
                episode.add(fill, float(amount), 1.0, closing=False, fee=fee)
                held = signed
                continue
            assert episode is not None
            if (signed > 0) == (held > 0):
                episode.add(fill, float(amount), 1.0, closing=False, fee=fee)
                held += signed
                continue
            closed = min(amount, abs(held))
            share = float(closed / amount)
            episode.add(fill, float(closed), share, closing=True, fee=fee)
            held += closed if signed > 0 else -closed
            if held == 0:
                trades.append(episode.trade())
                episode = None
            rest = amount - closed
            if rest > 0:
                episode = _Episode(symbol, 1 if signed > 0 else -1)
                opener = {**fill, "pnl": None}
                episode.add(opener, float(rest), 1.0 - share, closing=False, fee=fee)
                held = rest if signed > 0 else -rest
        if episode is not None and held != 0:
            open_positions.append({"symbol": symbol, "qty": float(held), "since_ms": episode.entry_time})
    trades.sort(key=lambda trade: (trade["exit_time"], trade["entry_time"]))
    notes = {"orphans": orphans, "open_positions": open_positions, "other_fees": other_fees}
    return trades, notes


# ---------------------------------------------------------------------- sumber 2: simpanan impor
def _safe_name(name: str) -> str:
    text = str(name)
    if not text or text in (".", "..") or any(mark in text for mark in ("/", "\\", "\x00")):
        raise ImportFailed("Nama berkas impor tidak sah.")
    return text


def import_name(filename: str) -> str:
    """Nama simpanan dari nama berkas unggahan: hanya huruf, angka, garis bawah, dan tanda hubung."""
    stem = Path(str(filename).replace("\\", "/")).name.rsplit(".", 1)[0]
    clean = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_")[:60]
    return clean or "riwayat_trade"


def save_import(real_dir: str | Path, filename: str, fills: list[Row]) -> str:
    """Simpan isian yang sudah dibaca sebagai JSON Lines di `real_dir`. Nama yang sama ditimpa."""
    name = import_name(filename)
    root = Path(real_dir)
    root.mkdir(parents=True, exist_ok=True)
    body = "".join(json.dumps(fill, allow_nan=False) + "\n" for fill in fills)
    target = root / f"{name}{IMPORT_SUFFIX}"
    temporary = target.with_suffix(".tmp")
    temporary.write_text(body, encoding="utf-8")
    temporary.replace(target)
    return name


def list_imports(real_dir: str | Path) -> list[str]:
    """Nama berkas impor yang tersimpan, terbaru di atas."""
    root = Path(real_dir)
    if not root.is_dir():
        return []
    found = [path for path in root.iterdir() if path.is_file() and path.suffix == IMPORT_SUFFIX]
    found.sort(key=lambda path: (-path.stat().st_mtime_ns, path.name))
    return [path.stem for path in found]


def load_import(real_dir: str | Path, name: str) -> list[Row]:
    """Isian satu berkas impor.

    Raises:
        ImportFailed: Nama tidak sah atau berkasnya tidak ada.
    """
    path = Path(real_dir) / f"{_safe_name(name)}{IMPORT_SUFFIX}"
    if not path.is_file():
        raise ImportFailed(f"Berkas impor '{name}' tidak ditemukan.")
    rows = sv._parse_lines(path.read_text(encoding="utf-8"))
    return [row for row in rows if all(key in row for key in ("time_ms", "symbol", "side", "price", "qty"))]


def delete_import(real_dir: str | Path, name: str) -> None:
    """Hapus satu berkas impor. Tidak ada yang terjadi bila berkasnya sudah tidak ada."""
    (Path(real_dir) / f"{_safe_name(name)}{IMPORT_SUFFIX}").unlink(missing_ok=True)
