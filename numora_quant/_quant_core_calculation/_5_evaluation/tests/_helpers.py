"""Data buatan untuk tes Trade Evaluation: sesi engine sementara dan berkas riwayat trade."""

import io
import json
import zipfile
from pathlib import Path

HOUR = 3_600_000
DAY = 24 * HOUR
T0 = 1_793_577_600_000  # 2026-11-02 00:00 UTC = Senin 08.00 WITA

WEB_CSV = """Date(UTC),Symbol,Side,Price,Quantity,Amount,Fee,Realized Profit
2026-11-02 01:00:00,BTCUSDT,BUY,80000,0.010,800,0.32 USDT,0
2026-11-02 03:00:00,BTCUSDT,BUY,80500,0.010,805,0.322 USDT,0
2026-11-02 05:00:00,BTCUSDT,SELL,81000,0.030,2430,0.972 USDT,15
2026-11-03 02:00:00,BTCUSDT,BUY,80000,0.010,800,0.0004 BNB,10
2026-11-04 02:00:00,ETHUSDT,SELL,3000,1,3000,1.2 USDT,0
"""


def trade(k, net, *, side="LONG", r=None, hours=1.0, reason="STOP", fees=1.0, slip=0.5, funding=0.0, equity=10_000.0):
    """Satu baris `trades.jsonl`: masuk `k` jam sesudah T0."""
    entry = T0 + int(k * HOUR)
    return {
        "signal_time": entry,
        "entry_time": entry,
        "exit_time": entry + int(hours * HOUR),
        "side": side,
        "qty": 0.01,
        "entry_ref": 80_000.0,
        "entry_price": 80_000.0,
        "exit_ref": 80_100.0,
        "exit_price": 80_100.0,
        "stop": 79_000.0,
        "take_profit": None,
        "exit_reason": reason,
        "bars_held": 4,
        "gross_pnl": net + fees + slip + funding,
        "slippage_cost": slip,
        "fees": fees,
        "funding": funding,
        "net_pnl": net,
        "equity_before": equity,
        "return_pct": 100.0 * net / equity,
        "risk_amount": 10.0,
        "r_multiple": r,
        "bound_by": "RISK",
    }


def write_lines(path: Path, rows) -> None:
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def make_session(root: Path, name: str, trades, *, orders=None, mode="paper", data_source="binance") -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    identity = {
        "strategy": "contoh",
        "symbol": "BTCUSDT",
        "timeframe_minutes": 15,
        "initial_equity": 10_000.0,
        "fee_rate": 0.0005,
        "slippage_rate": 0.0002,
    }
    (folder / "state.json").write_text(json.dumps({"store_version": 1, "engine": {"identity": identity}}))
    start = {"type": "start", "time_ms": T0, "tracker_id": "T000009", "hypothesis": "contoh", "mode": mode}
    write_lines(folder / "journal.jsonl", [{**start, "data_source": data_source, "market": "futures"}])
    write_lines(folder / "trades.jsonl", trades)
    if orders is not None:
        write_lines(folder / "orders.jsonl", orders)
    return folder


def bars(start: int, count: int, step: int, price: float = 80_000.0) -> list[dict]:
    """Candle naik turun kecil di sekitar `price`; cukup untuk memeriksa jumlah, waktu, dan penggabungan."""
    rows = []
    for i in range(count):
        base = price + (i % 7) * 10.0
        rows.append(
            {
                "open_time": start + i * step,
                "open": base,
                "high": base + 30.0,
                "low": base - 30.0,
                "close": base + 5.0,
                "volume": 2.0,
                "taker_buy_base": 1.5,
                "equity": None,
            }
        )
    return rows


def xlsx(rows) -> bytes:
    """Berkas .xlsx paling sederhana: teks lewat sharedStrings, angka sebagai nilai biasa."""
    strings: list[str] = []
    lines = []
    for r, row in enumerate(rows, start=1):
        cells = []
        for c, value in enumerate(row):
            ref = f"{chr(65 + c)}{r}"
            if isinstance(value, str):
                if value not in strings:
                    strings.append(value)
                cells.append(f'<c r="{ref}" t="s"><v>{strings.index(value)}</v></c>')
            else:
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
        lines.append(f'<row r="{r}">{"".join(cells)}</row>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    sheet = f"<worksheet {ns}><sheetData>{''.join(lines)}</sheetData></worksheet>"
    shared = f"<sst {ns}>{''.join(f'<si><t>{text}</t></si>' for text in strings)}</sst>"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as book:
        book.writestr("xl/worksheets/sheet1.xml", sheet)
        book.writestr("xl/sharedStrings.xml", shared)
    return buffer.getvalue()
