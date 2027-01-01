"""Pembaca folder sesi untuk layar: mengubah file di `runtime/live/<sesi>/` menjadi data siap tampil.

Halaman Execution hanyalah PENAMPIL. Sesi dijalankan proses lain (`scripts/run_live.py`) yang menulis folder
sesinya; modul ini membaca folder itu dan tidak pernah mengubahnya. Tidak ada rumus trading di sini: ekuitas,
untung rugi, biaya, dan keadaan risiko diambil dari angka yang sudah dihitung engine (status risiko dihitung
`RiskEngine.status()` di atas keadaan tersimpan, bukan ditulis ulang).

Yang dihasilkan `load_view`:

- candle chart pada timeframe pilihan (angka menit bebas), termasuk candle yang sedang berjalan,
- garis ekuitas, penanda masuk/keluar/order ditolak, dan garis harga posisi terbuka,
- Volume Profile dan TPO harian (dari candle dasar) dan Footprint per candle chart (dari ringkasan transaksi),
- status sesi (hidup, berhenti, atau diam), koneksi, akun, risiko,
- baris tabel trade, order ditolak, dan jurnal dengan waktu WITA.

Sumber candle chart ada dua (`chart_source`):

- `bars`: timeframe chart sama dengan timeframe sesi atau kelipatannya. Candle diambil dari `bars.jsonl`
  (candle strategi), jadi riwayatnya sepanjang sesi dan ekuitasnya tercatat tiap candle.
- `base`: timeframe lain (lebih kecil dari timeframe sesi, atau bukan kelipatannya). Candle disusun dari
  `base.jsonl` (candle dasar, bawaan 1 menit). Riwayatnya sepanjang isi file itu. Ekuitasnya diambil dari
  catatan per candle dasar; baris lama yang belum punya catatan itu memakai ekuitas candle strategi terakhir
  yang sudah tutup.

Batasan: sesi lama yang belum punya `base.jsonl` hanya bisa ditampilkan pada timeframe sesi dan kelipatannya.
"""

from __future__ import annotations

import json
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from .._2_strategy.risk.engine import RiskEngine
from .._2_strategy.risk.models import REASON_TEXT, RiskConfig
from .live_profile import DEFAULT_VA_PERCENT, ProfileError, clean_base_cached, day_profiles, row_size
from .trade_flow import DEFAULT_RATIO, MAX_CANDLES, MAX_ROWS_PER_CANDLE, FlowError, clean_minute, footprints

MINUTE_MS = 60_000
DAY_MS = 86_400_000
WITA_OFFSET_SECONDS = 8 * 3600
DEFAULT_MAX_BARS = 500
MAX_BARS_LIMIT = 5000
MAX_CHART_MINUTES = 43_200  # 30 hari; di atas ini satu candle chart sudah lebih panjang dari kebanyakan sesi
MAX_JOURNAL_ROWS = 200
STALE_SECONDS = 10.0  # denyut lebih tua dari ini = proses dianggap diam
FLOW_TAIL_BYTES = 24_000_000  # saat pertama dibuka, paling banyak sekian byte terakhir `flow.jsonl` yang dibaca
FLOW_KEEP_MINUTES = 20_000  # ringkasan menit yang disimpan di memori (sekitar dua minggu candle 1 menit)

HEALTH_RUNNING = "running"  # denyut segar
HEALTH_STALE = "stale"  # mestinya jalan tapi denyut berhenti (proses mati atau macet)
HEALTH_STOPPED = "stopped"  # berhenti dengan rapi
HEALTH_UNKNOWN = "unknown"  # folder lama tanpa live.json

_WITA_DELTA = timedelta(seconds=WITA_OFFSET_SECONDS)

Row = dict[str, Any]
_CACHE: dict[str, tuple[tuple[int, int], Any]] = {}


class ViewError(ValueError):
    """Folder sesi tidak bisa ditampilkan (tidak ada, rusak, atau timeframe chart tidak cocok)."""


# ---------------------------------------------------------------------- pembaca file (dengan cache)
def _stamp(path: Path) -> tuple[int, int] | None:
    try:
        info = path.stat()
    except OSError:
        return None
    return (info.st_mtime_ns, info.st_size)


def _cached(path: Path, parse: Callable[[str], Any], default: Any) -> Any:
    """Isi file yang sudah diurai; diurai ulang hanya bila waktu ubah atau ukurannya berganti."""
    stamp = _stamp(path)
    key = str(path)
    if stamp is None:
        _CACHE.pop(key, None)
        return default
    hit = _CACHE.get(key)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    try:
        value = parse(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default if hit is None else hit[1]  # sedang ditulis proses lain: pakai bacaan sebelumnya
    _CACHE[key] = (stamp, value)
    return value


def _parse_lines(text: str) -> list[Row]:
    """JSON Lines; baris yang tidak utuh dilewati (penampil tidak boleh gagal karena satu baris)."""
    rows: list[Row] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _parse_object(text: str) -> Row:
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("bukan objek JSON")
    return value


_GUARD_BYTES = 256  # byte terakhir sebelum posisi baca, dicocokkan lagi sebelum bacaan dilanjutkan
_TAILS_MAX = 8  # paling banyak sekian sesi yang ringkasannya diingat
# alamat -> ((mtime, ukuran, inode), posisi, byte penjaga, baris)
_TAILS: dict[str, tuple[tuple[int, int, int], int, bytes, list[Row]]] = {}


def _flow_rows(path: Path) -> list[Row] | None:
    """Ringkasan menit dari `flow.jsonl`, urut waktu, satu per menit. None bila filenya tidak ada.

    File ini hanya pernah DITAMBAH dan bisa besar (satu baris berisi puluhan harga tiap menit), jadi tidak diurai
    ulang seluruhnya: pembaca mengingat posisi terakhir dan hanya mengurai byte yang baru. Baris terakhir yang
    belum selesai ditulis (belum berakhiran baris baru) ditinggal untuk bacaan berikutnya. Bila file mengecil,
    diganti (inode lain), berubah tanpa bertambah besar, atau byte tepat sebelum posisi terakhir tidak lagi sama
    (ditulis ulang di tempat), bacaan diulang dari awal. Daftar yang dikembalikan adalah objek yang sama selama
    file belum berubah.
    """
    key = str(path)
    try:
        info = path.stat()
    except OSError:
        _TAILS.pop(key, None)
        return None
    stamp = (info.st_mtime_ns, info.st_size, info.st_ino)
    hit = _TAILS.get(key)
    same = hit is not None and hit[0] == stamp
    # File ini hanya pernah ditambah, jadi bacaan lanjutan hanya sah bila file yang sama bertambah besar.
    grown = hit is not None and hit[0][2] == info.st_ino and hit[1] < info.st_size and hit[0][1] < info.st_size
    try:
        with path.open("rb") as handle:
            offset, rows, guard = 0, [], b""
            if (same or grown) and hit is not None:
                # Cap file (waktu ubah, ukuran) bisa sama walau isinya diganti dalam satu detak jam, jadi byte
                # tepat sebelum posisi terakhir selalu dicocokkan lagi.
                handle.seek(max(hit[1] - len(hit[2]), 0))
                if handle.read(len(hit[2])) == hit[2]:
                    if same:
                        _TAILS[key] = _TAILS.pop(key)  # baru saja dipakai: pindah ke ujung antrean pelepasan
                        return hit[3]
                    offset, rows, guard = hit[1], hit[3], hit[2]
            skip = False
            if offset == 0 and info.st_size > FLOW_TAIL_BYTES:
                # Mulai satu byte lebih awal: bila byte itu akhir baris, baris pertama ekor utuh dan tidak dibuang.
                offset, skip = info.st_size - FLOW_TAIL_BYTES - 1, True
            handle.seek(offset)
            chunk = handle.read()
            end = chunk.rfind(b"\n") + 1  # hanya sampai baris utuh terakhir
            if end:
                start = max(offset + end - _GUARD_BYTES, 0)
                handle.seek(start)
                guard = handle.read(offset + end - start)
    except OSError:
        return hit[3] if hit is not None else None
    lines = chunk[:end].split(b"\n")
    fresh: list[Row] = []
    for line in lines[1:] if skip else lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            continue
        cleaned = clean_minute(row) if isinstance(row, dict) else None
        if cleaned is not None:
            fresh.append(cleaned)
    if fresh:
        merged = rows + fresh
        if any(a["open_time"] >= b["open_time"] for a, b in zip(merged, merged[1:], strict=False)):
            unique = {row["open_time"]: row for row in merged}  # baris ganda: yang terakhir ditulis menang
            merged = [unique[time] for time in sorted(unique)]
        rows = merged[-FLOW_KEEP_MINUTES:]
    _TAILS.pop(key, None)
    _TAILS[key] = (stamp, offset + end, guard, rows)
    while len(_TAILS) > _TAILS_MAX:  # sesi yang paling lama tidak dibuka dilepas dari memori
        del _TAILS[next(iter(_TAILS))]
    return rows


def clear_cache() -> None:
    """Kosongkan cache bacaan file (dipakai tes)."""
    _CACHE.clear()
    _TAILS.clear()


# ---------------------------------------------------------------------- format tampilan
def wita(time_ms: int | float | None, *, seconds: bool = False) -> str:
    """Waktu WITA (UTC+8) sebagai teks 'YYYY-MM-DD HH:MM'. None menjadi '-'."""
    if time_ms is None:
        return "-"
    moment = datetime.fromtimestamp(int(time_ms) / 1000, tz=UTC) + _WITA_DELTA
    return moment.strftime("%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d %H:%M")


def num(value: Any, digits: int = 2, *, signed: bool = False) -> str:
    """Angka gaya Indonesia: titik pemisah ribuan, koma desimal. Bukan angka menjadi '-'."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return "-"
    text = f"{value:+,.{digits}f}" if signed else f"{value:,.{digits}f}"
    return text.replace(",", "\u00a0").replace(".", ",").replace("\u00a0", ".")


def _reasons(codes: Any) -> str:
    if not isinstance(codes, (list, tuple)) or not codes:
        return "-"
    return " ".join(REASON_TEXT.get(str(code), str(code)) for code in codes)


# ---------------------------------------------------------------------- daftar sesi
def list_sessions(runtime_dir: str | Path) -> list[Row]:
    """Sesi yang ada di `runtime_dir`, terbaru di atas. Folder tanpa `state.json` dilewati."""
    root = Path(runtime_dir)
    if not root.is_dir():
        return []
    found: list[Row] = []
    for folder in root.iterdir():
        stamp = _stamp(folder / "state.json")
        if not folder.is_dir() or stamp is None:
            continue
        beat = _stamp(folder / "live.json")
        found.append({"name": folder.name, "updated_ns": max(stamp[0], beat[0] if beat else 0)})
    found.sort(key=lambda row: (-row["updated_ns"], row["name"]))
    return found


def session_dir(runtime_dir: str | Path, name: str) -> Path:
    """Folder sesi bernama `name` di dalam `runtime_dir`.

    Nama datang dari browser, jadi hanya nama folder polos yang diterima: tanpa pemisah folder, bukan `.` atau
    `..`, dan foldernya harus sesi sungguhan (punya `state.json`). Dengan begitu layar tidak bisa disuruh
    membaca folder lain atau menulis file `KILL` di luar folder sesi.

    Raises:
        ViewError: Nama tidak sah atau sesinya tidak ada.
    """
    text = str(name)
    if not text or text in (".", "..") or any(mark in text for mark in ("/", "\\", "\x00")):
        raise ViewError("Nama sesi tidak sah.")
    folder = Path(runtime_dir) / text
    if not folder.is_dir() or _stamp(folder / "state.json") is None:
        raise ViewError(f"Sesi '{text}' tidak ditemukan.")
    return folder


# ---------------------------------------------------------------------- candle
def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return None
    return float(value)


def _candle(open_time: int, bars: list[Row]) -> Row:
    takers = [_number(bar.get("taker_buy_base")) for bar in bars]
    return {
        "open_time": open_time,
        "open": float(bars[0]["open"]),
        "high": max(float(bar["high"]) for bar in bars),
        "low": min(float(bar["low"]) for bar in bars),
        "close": float(bars[-1]["close"]),
        "volume": sum(float(bar.get("volume") or 0.0) for bar in bars),
        # Volume beli agresif; None bila salah satu candle di dalamnya tidak punya angka ini.
        "taker_buy_base": None if any(value is None for value in takers) else sum(v for v in takers if v is not None),
        "equity": _number(bars[-1].get("equity")),
    }


def build_candles(
    bars: list[Row], forming: Mapping[str, Any] | None, *, tf_ms: int, chart_ms: int, equity_mark: float | None = None
) -> tuple[list[Row], Row | None, int]:
    """Gabungkan candle sumber (candle sesi, atau candle dasar) ke timeframe chart. `tf_ms` = lama satu candle
    sumber.

    Batas candle chart dihitung dari epoch UTC, sama seperti penggabung di engine. Mengembalikan
    `(candle_tutup, candle_berjalan, jumlah_dibuang)`:

    - Kelompok yang tidak lengkap (candle sumber di dalamnya kurang) dibuang dan dihitung, supaya chart tidak
      menggambar candle yang tampak utuh padahal sebagian datanya tidak ada.
    - Kelompok TERAKHIR yang belum lengkap tidak dibuang: ia digabung dengan `forming` (candle sumber yang
      sedang berjalan dari `live.json`) menjadi candle berjalan.
    """
    if chart_ms < tf_ms or chart_ms % tf_ms:
        raise ViewError("Timeframe chart harus sama dengan lama candle sumbernya atau kelipatannya.")
    need = chart_ms // tf_ms
    groups: dict[int, list[Row]] = {}
    last_open: int | None = None
    for bar in bars:
        open_time = int(bar["open_time"])
        if last_open is not None and open_time <= last_open:
            continue  # ganda atau mundur: lewati
        last_open = open_time
        groups.setdefault(open_time // chart_ms * chart_ms, []).append(bar)

    live: Row | None = None
    if forming is not None and (last_open is None or int(forming["open_time"]) > last_open):
        live = {**forming, "equity": equity_mark}

    closed: list[Row] = []
    dropped = 0
    tail: list[Row] = []
    order = sorted(groups)
    for position, start in enumerate(order):
        members = groups[start]
        if len(members) == need:
            closed.append(_candle(start, members))
        elif position == len(order) - 1:
            tail = members
        else:
            dropped += 1

    running: Row | None = None
    if live is not None:
        start = int(live["open_time"]) // chart_ms * chart_ms
        same = [bar for bar in tail if int(bar["open_time"]) // chart_ms * chart_ms == start]
        if tail and not same:
            dropped += 1
        running = _candle(start, [*same, live])
    elif tail:
        running = _candle(int(tail[0]["open_time"]) // chart_ms * chart_ms, tail)
    return closed, running, dropped


SOURCE_BARS = "bars"  # dari candle strategi (bars.jsonl)
SOURCE_BASE = "base"  # disusun dari candle dasar (base.jsonl)


def chart_source(*, tf_minutes: int, base_minutes: int, chart_minutes: int, has_base: bool) -> str:
    """Dari file mana candle chart disusun untuk timeframe `chart_minutes`.

    Kelipatan timeframe sesi memakai `bars.jsonl` (riwayat terpanjang, ekuitas tercatat per candle). Angka lain
    memakai `base.jsonl`, selama angkanya kelipatan candle dasar dan filenya ada.

    Raises:
        ViewError: Timeframe itu tidak bisa disusun dari file yang ada; pesannya menyebut jalan keluarnya.
    """
    if isinstance(chart_minutes, bool) or not isinstance(chart_minutes, int) or chart_minutes < 1:
        raise ViewError("Timeframe chart minimal 1 menit (angka bulat).")
    if chart_minutes > MAX_CHART_MINUTES:
        raise ViewError(f"Timeframe chart paling besar {MAX_CHART_MINUTES} menit (30 hari).")
    if chart_minutes % tf_minutes == 0:
        return SOURCE_BARS
    if base_minutes < 1 or chart_minutes % base_minutes:
        raise ViewError(
            f"Timeframe chart {chart_minutes} menit bukan kelipatan candle dasar sesi ({base_minutes} menit). "
            "Candle yang lebih kecil dari candle dasar tidak ada."
        )
    if not has_base:
        raise ViewError(
            f"Timeframe chart {chart_minutes} menit bukan kelipatan timeframe sesi ({tf_minutes} menit), jadi harus "
            "disusun dari candle dasar, tetapi sesi ini belum menyimpannya (base.jsonl). Lanjutkan sesinya dengan "
            f"--resume memakai kode terbaru (sesi demo: mulai demo baru), atau pakai kelipatan {tf_minutes} menit."
        )
    return SOURCE_BASE


def pick_chart_minutes(text: str, last: int, *, tf_minutes: int, base_minutes: int, has_base: bool) -> tuple[int, str]:
    """Baca isian timeframe chart (angka menit bebas). Mengembalikan `(menit_yang_dipakai, pesan)`.

    Kosong = timeframe sesi. Isian yang tidak bisa dipakai tidak mengubah chart: yang dipakai tetap `last`
    (nilai sah terakhir), atau timeframe sesi bila `last` sendiri tidak berlaku untuk sesi ini.
    """

    def problem(minutes: int) -> str:
        try:
            chart_source(tf_minutes=tf_minutes, base_minutes=base_minutes, chart_minutes=minutes, has_base=has_base)
        except ViewError as exc:
            return str(exc)
        return ""

    fallback = tf_minutes if problem(last) else last
    text = text.strip()
    if not text:
        return tf_minutes, ""
    if not (text.isascii() and text.isdigit()):
        return fallback, "Timeframe chart harus angka menit bulat, mis. 1, 5, 20, 45."
    # Deretan angka yang sangat panjang tidak diubah ke bilangan (Python menolak di atas 4300 digit).
    digits = text.lstrip("0")
    minutes = int(digits or "0") if len(digits) <= 9 else MAX_CHART_MINUTES + 1
    message = problem(minutes)
    return (fallback, message) if message else (minutes, "")


def _base_candles(
    rows: list[Row],
    forming: Mapping[str, Any] | None,
    *,
    base_ms: int,
    chart_ms: int,
    max_bars: int,
    equity_mark: float | None = None,
) -> tuple[list[Row], Row | None, int]:
    """`build_candles` di atas EKOR candle dasar yang cukup untuk `max_bars` candle chart.

    `base.jsonl` bisa berisi puluhan ribu baris sedangkan layar membaca tiap detik, jadi yang digabung cukup
    ekornya. Ekor dipotong di batas candle chart (kelompok pertama tidak terbelah). Bila ada lubang panjang
    sehingga ekor itu menghasilkan kurang dari `max_bars` candle, ekornya digandakan sampai cukup atau sampai
    seluruh baris terpakai. `rows` harus bersih dan urut (`clean_base`).
    """
    take = (max_bars + 2) * (chart_ms // base_ms)
    while True:
        start = max(len(rows) - take, 0)
        while start > 0 and rows[start - 1]["open_time"] // chart_ms == rows[start]["open_time"] // chart_ms:
            start -= 1  # mundur ke awal kelompoknya
        closed, running, dropped = build_candles(
            rows[start:], forming, tf_ms=base_ms, chart_ms=chart_ms, equity_mark=equity_mark
        )
        if len(closed) >= max_bars or start == 0:
            return closed, running, dropped
        take *= 2


def tail_is_enough(rows: list[Row], sent_last: int | None, sent_dropped: int, dropped: int, tail_bars: int) -> bool:
    """Apakah chart di browser cukup dikirimi `tail_bars + 1` candle terakhir, atau perlu data penuh.

    Browser hanya menambah dan menimpa candle dari kiriman ekor. Kiriman ekor TIDAK cukup bila:

    - candle baru sejak kiriman terakhir lebih banyak dari `tail_bars` (tab tertidur, atau candle yang terlewat
      baru diisi lewat REST), karena sebagian tidak akan pernah sampai;
    - jumlah candle yang dibuang berubah (kelompok yang tadinya tampil kini dibuang, atau lubang terisi);
    - chart menjadi kosong padahal tadinya berisi.

    Args:
        rows: Hasil `chart_rows` sekarang (waktu dalam detik).
        sent_last: Waktu candle terakhir pada kiriman sebelumnya; None bila kiriman itu kosong.
        sent_dropped: `dropped_candles` pada kiriman sebelumnya.
        dropped: `dropped_candles` sekarang.
        tail_bars: Jumlah candle tutup yang ikut dikirim di belakang candle terakhir.
    """
    if dropped != sent_dropped:
        return False
    if not rows:
        return sent_last is None
    if sent_last is None:
        return len(rows) <= tail_bars + 1
    newer = 0
    for candle in reversed(rows):
        if candle["time"] <= sent_last:
            break
        newer += 1
    return newer <= tail_bars


def _equity_steps(bars: list[Row], tf_ms: int) -> tuple[list[int], list[float | None]]:
    """Waktu TUTUP tiap candle strategi dan ekuitas yang tercatat saat itu (urut waktu)."""
    closes: list[int] = []
    values: list[float | None] = []
    for bar in bars:
        close_ms = int(bar["open_time"]) + tf_ms
        if closes and close_ms <= closes[-1]:
            continue  # ganda atau mundur: lewati, sama seperti `build_candles`
        closes.append(close_ms)
        values.append(_number(bar.get("equity")))
    return closes, values


def _equity_at(steps: tuple[list[int], list[float | None]], close_ms: int) -> float | None:
    """Ekuitas candle strategi terakhir yang sudah tutup pada `close_ms`. None bila belum ada."""
    closes, values = steps
    position = bisect_right(closes, close_ms) - 1
    return None if position < 0 else values[position]


# ---------------------------------------------------------------------- status
def _risk_status(saved: Mapping[str, Any], kill_path: Path) -> Row:
    """Ringkasan risiko dari keadaan tersimpan, dihitung `RiskEngine.status()` (rumus tidak ditulis ulang)."""
    try:
        engine = RiskEngine(RiskConfig.from_dict(saved["config"]), kill_file=kill_path)
        engine.load_state_dict(saved)
        return {**engine.status().to_dict(), "config": dict(saved["config"])}
    except (KeyError, TypeError, ValueError):
        return {}


def _health(live: Mapping[str, Any] | None, beat_age: float | None) -> str:
    if live is None or beat_age is None:
        return HEALTH_UNKNOWN
    if not live.get("running", False):
        return HEALTH_STOPPED
    return HEALTH_RUNNING if beat_age <= STALE_SECONDS else HEALTH_STALE


def _start_info(journal: list[Row]) -> Row:
    start = next((row for row in journal if row.get("type") == "start"), {})
    stop = next((row for row in reversed(journal) if row.get("type") == "stop"), None)
    return {
        "started_ms": start.get("time_ms"),
        "tracker_id": start.get("tracker_id", ""),
        "hypothesis": start.get("hypothesis", ""),
        "data_source": start.get("data_source", "binance"),
        "market": start.get("market", ""),
        "mode": start.get("mode", ""),
        "resumes": sum(1 for row in journal if row.get("type") == "resume"),
        "stop_reason": "" if stop is None else str(stop.get("reason", "")),
    }


# ---------------------------------------------------------------------- baris tabel
def _trade_rows(trades: list[Row]) -> list[Row]:
    rows = []
    for number, trade in enumerate(trades, start=1):
        rows.append(
            {
                "no": str(number),
                "entry_time": wita(trade.get("entry_time")),
                "exit_time": wita(trade.get("exit_time")),
                "side": str(trade.get("side", "-")),
                "qty": num(trade.get("qty"), 3),
                "entry_price": num(trade.get("entry_price")),
                "exit_price": num(trade.get("exit_price")),
                "exit_reason": str(trade.get("exit_reason", "-")),
                "bars_held": str(trade.get("bars_held", "-")),
                "costs": num(_costs(trade), 4),
                "net_pnl": num(trade.get("net_pnl"), 4, signed=True),
                "r_multiple": num(trade.get("r_multiple"), 2, signed=True),
            }
        )
    rows.reverse()  # terbaru di atas
    return rows


def _costs(trade: Mapping[str, Any]) -> float:
    return sum(float(trade.get(key) or 0.0) for key in ("fees", "slippage_cost", "funding"))


def _rejections(journal: list[Row]) -> list[Row]:
    """Order ditolak dari jurnal; baris kembar (sesi dilanjutkan lalu menulis ulang) dibuang."""
    seen: set[tuple[Any, ...]] = set()
    out: list[Row] = []
    for row in journal:
        if row.get("type") != "order_rejected":
            continue
        key = (row.get("time_ms"), row.get("side"), tuple(row.get("reasons") or ()))
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out


def _rejection_rows(rejections: list[Row]) -> list[Row]:
    rows = [
        {
            "time": wita(row.get("time_ms")),
            "side": str(row.get("side", "-")),
            "price": num(row.get("price")),
            "stop": num(row.get("stop")),
            "codes": ", ".join(str(code) for code in row.get("reasons") or ()) or "-",
            "reasons": _reasons(row.get("reasons")),
        }
        for row in rejections
    ]
    rows.reverse()
    return rows


def _journal_text(row: Mapping[str, Any]) -> str | None:
    """Satu kalimat Indonesia untuk kejadian jurnal; None untuk kejadian yang tidak perlu ditampilkan."""
    kind = row.get("type")
    if kind == "start":
        source = "candle BUATAN (demo)" if row.get("data_source") == "synthetic" else "data pasar langsung"
        return f"Sesi dimulai dengan {source}. Catatan tracker {row.get('tracker_id', '-')}."
    if kind == "resume":
        return "Sesi dilanjutkan dari keadaan tersimpan."
    if kind == "stop":
        return f"Sesi berhenti: {row.get('reason', '-')}."
    if kind == "stream_connected":
        return "Stream tersambung."
    if kind == "stream_reconnect":
        return f"Stream putus, menyambung ulang ({row.get('reason', '-')})."
    if kind == "stream_backfill":
        return f"Candle yang terlewat diisi dari REST: {row.get('count', '-')} candle."
    if kind == "base_backfill":
        if row.get("error"):
            return f"Candle dasar untuk Volume Profile dan TPO gagal diunduh: {row.get('error')}."
        return f"Candle dasar untuk Volume Profile dan TPO diisi mundur: {row.get('count', '-')} candle."
    if kind == "stream_rotate":
        return "Koneksi diganti sebelum batas umur 24 jam."
    if kind == "flow_connected":
        return "Stream transaksi (Footprint) tersambung."
    if kind == "flow_reconnect":
        return f"Stream transaksi (Footprint) putus, menyambung ulang ({row.get('reason', '-')})."
    if kind == "flow_backfill":
        state = "lengkap" if row.get("complete") else "TIDAK lengkap"
        return f"Transaksi yang terlewat ditambal dari REST: {row.get('count', '-')} transaksi, {state}."
    if kind == "flow_gap":
        return (
            f"Footprint berlubang: transaksi dari {wita(row.get('start_ms'), seconds=True)} sampai "
            f"{wita(row.get('end_ms'), seconds=True)} WITA tidak didapat. Candle di rentang itu ditandai sebagian."
        )
    if kind == "flow_stopped":
        return f"Stream transaksi (Footprint) berhenti: {row.get('error', '-')}. Sesi tetap jalan."
    if kind == "signal":
        side = {1: "LONG", -1: "SHORT"}.get(int(row.get("side") or 0))
        if side is None:
            return None
        return f"Sinyal {side} dari strategi (stop {num(row.get('stop'))}). Diabaikan bila sudah ada posisi."
    if kind == "entry":
        return (
            f"MASUK {row.get('side')} qty {num(row.get('qty'), 3)} di {num(row.get('fill_price'))} "
            f"(stop {num(row.get('stop'))}, biaya {num(row.get('fee'), 4)})."
        )
    if kind == "exit":
        return (
            f"KELUAR {row.get('side')} karena {row.get('exit_reason')} di {num(row.get('exit_price'))}; "
            f"bersih {num(row.get('net_pnl'), 4, signed=True)} (biaya {num(_costs(row), 4)})."
        )
    if kind == "order_rejected":
        return f"ORDER DITOLAK risk engine: {_reasons(row.get('reasons'))}"
    if kind == "kill_switch":
        return f"KILL SWITCH AKTIF: {row.get('reason', '')} {row.get('detail', '')}".strip()
    return None


def _journal_rows(journal: list[Row]) -> list[Row]:
    rows: list[Row] = []
    for row in reversed(journal):
        text = _journal_text(row)
        if text is None:
            continue
        rows.append({"time": wita(row.get("time_ms"), seconds=True), "kind": str(row.get("type")), "text": text})
        if len(rows) >= MAX_JOURNAL_ROWS:
            break
    return rows


# ---------------------------------------------------------------------- penanda dan garis
def _markers(
    trades: list[Row], held: Mapping[str, Any] | None, rejections: list[Row], times: set[int], ms: int
) -> list[Row]:
    """Penanda chart. Waktu dibulatkan ke awal candle chart; penanda di luar rentang chart dibuang."""

    def at(time_ms: Any) -> int | None:
        if not isinstance(time_ms, (int, float)):
            return None
        start = int(time_ms) // ms * ms
        return start if start in times else None

    marks: list[Row] = []

    def entry(time_ms: Any, side: str, price: Any) -> None:
        start = at(time_ms)
        if start is not None:
            marks.append({"time_ms": start, "kind": "entry", "side": side, "text": side, "price": _number(price)})

    for trade in trades:
        side = str(trade.get("side", ""))
        entry(trade.get("entry_time"), side, trade.get("entry_price"))
        start = at(trade.get("exit_time"))
        if start is not None:
            text = f"Keluar {trade.get('exit_reason', '')} {num(trade.get('net_pnl'), 2, signed=True)}"
            marks.append({"time_ms": start, "kind": "exit", "side": side, "text": text})
    if held is not None:
        entry(held.get("entry_time"), "LONG" if held.get("side") == 1 else "SHORT", held.get("entry_price"))
    for row in rejections:
        start = at(row.get("time_ms"))
        if start is not None:
            marks.append({"time_ms": start, "kind": "rejected", "side": str(row.get("side", "")), "text": "Ditolak"})
    marks.sort(key=lambda mark: mark["time_ms"])
    return marks


def _lines(held: Mapping[str, Any] | None) -> list[Row]:
    if held is None:
        return []
    out = [{"kind": "entry", "price": float(held["entry_price"]), "title": "Masuk"}]
    for kind, key, title in (("stop", "stop", "Stop"), ("take_profit", "take_profit", "TP")):
        price = _number(held.get(key))
        if price is not None:
            out.append({"kind": kind, "price": price, "title": title})
    return out


def _position_box(
    held: Mapping[str, Any] | None, price: float | None, unrealized: float | None, times: set[int], ms: int
) -> Row | None:
    """Kotak posisi terbuka di chart: area masuk ke stop, area masuk ke take profit, dan PnL berjalan.

    - `pnl` = untung rugi belum direalisasi akun tiruan (angka yang sama dengan kartu Akun & posisi). Bila
      angka itu belum ada, dihitung dari harga terakhir: (harga - harga masuk) x qty x arah.
    - Persen = `pnl` dibagi nilai posisi saat masuk, yaitu gerak harga searah posisi.
    - Teks stop dan target = untung rugi bila harga keluar tepat di level itu, SEBELUM biaya keluar.
    - `time_ms` = awal candle chart tempat posisi dibuka; None bila candle itu sudah di luar rentang chart
      (kotak digambar dari tepi kiri).

    Posisi tanpa harga masuk atau qty yang sah tidak digambar (None).
    """
    if held is None:
        return None
    entry, qty = _number(held.get("entry_price")), _number(held.get("qty"))
    if entry is None or entry <= 0 or qty is None or qty <= 0:
        return None
    side = 1 if held.get("side") == 1 else -1

    def level(value: Any, title: str) -> tuple[float | None, str]:
        target = _number(value)
        if target is None:
            return None, ""
        change = (target - entry) * side
        return target, f"{title} {num(change * qty, 2, signed=True)} USDT ({_percent(change / entry, signed=True)})"

    stop, stop_text = level(held.get("stop"), "Stop")
    target, target_text = level(held.get("take_profit"), "Target")
    pnl = unrealized
    if pnl is None and price is not None:
        pnl = (price - entry) * qty * side
    text = ""
    if pnl is not None:
        text = f"PnL {num(pnl, 2, signed=True)} USDT ({_percent(pnl / (entry * qty), signed=True)})"
    opened = held.get("entry_time")
    start = int(opened) // ms * ms if isinstance(opened, (int, float)) and not isinstance(opened, bool) else None
    return {
        "side": "LONG" if side == 1 else "SHORT",
        "time_ms": start if start in times else None,
        "entry": entry,
        "stop": stop,
        "take_profit": target,
        "qty": qty,
        "pnl": pnl,
        "pnl_text": text,
        "stop_text": stop_text,
        "target_text": target_text,
    }


# ---------------------------------------------------------------------- volume profile dan TPO
NO_BASE_NOTE = (
    "Sesi ini belum menyimpan candle dasar (base.jsonl), jadi Volume Profile dan TPO belum bisa digambar. "
    "Lanjutkan sesinya dengan --resume memakai kode terbaru; filenya akan diisi otomatis."
)


def _profiles(
    folder: Path, symbol: str, base_ms: int, times: list[int], ticks_per_row: int, va_percent: int
) -> tuple[list[Row], str, str]:
    """Profil harian untuk hari yang punya candle di chart. Mengembalikan `(profil, catatan, pesan_salah)`.

    Tiap profil diberi `from_ms` dan `to_ms`: waktu candle chart pertama dan terakhir di hari itu, supaya layar
    bisa menaruh profil tepat di atas candle harinya.
    """
    base = _cached(folder / "base.jsonl", _parse_lines, None)
    if base is None:
        return [], NO_BASE_NOTE, ""
    if not times:
        return [], "", ""
    try:
        days = day_profiles(
            base,
            symbol=symbol,
            ticks_per_row=ticks_per_row,
            va_percent=va_percent,
            base_ms=base_ms,
            since_ms=times[0],
        )
    except ProfileError as exc:
        return [], "", str(exc)
    out: list[Row] = []
    for day in days:
        low = bisect_left(times, day["day_ms"])
        high = bisect_left(times, day["end_ms"])
        if low >= high:
            continue  # tidak ada candle chart di hari itu
        out.append({**day, "from_ms": times[low], "to_ms": times[high - 1]})
    partial = sum(1 for day in out if day["partial"])
    note = ""
    if partial:
        note = (
            f"{partial} dari {len(out)} hari ditandai 'sebagian': candle dasar hari itu tidak lengkap (sesi mulai di "
            "tengah hari atau sempat mati), jadi profilnya hanya dari candle yang tersimpan."
        )
    return out, note, ""


def minute_rows(view: Mapping[str, Any]) -> list[Row]:
    """Candle dasar sesi yang sudah tutup (`base.jsonl`, dibersihkan), untuk indikator profil di chart live.

    Kosong bila sesi tidak menyimpan candle dasar atau candle dasarnya bukan 1 menit: profil session memakai
    hitungan per menit yang sama dengan tab Research, jadi candle dasar yang lebih besar tidak dipakai.
    """
    if int(view["identity"]["base_minutes"]) != 1:
        return []
    base = _cached(Path(str(view["directory"])) / "base.jsonl", _parse_lines, None)
    return clean_base_cached(base) if base else []


NO_FLOW_NOTE = (
    "Footprint belum ada: sesi ini tidak punya ringkasan transaksi (flow.jsonl). Footprint dihitung dari tiap "
    "transaksi (stream aggTrade), jadi hanya terisi selama proses sesi berjalan dengan kode terbaru dan tanpa "
    "--no-footprint. Jalankan ulang sesinya dengan --resume; candle sebelum itu tetap tanpa footprint."
)


def _footprints(
    folder: Path,
    symbol: str,
    chart_ms: int,
    candles: list[Row],
    running: Row | None,
    live: Mapping[str, Any] | None,
    ticks_per_row: int,
    ratio: float,
) -> tuple[list[Row], str, str]:
    """Footprint per candle chart. Mengembalikan `(footprint, catatan, pesan_salah)`.

    Bahannya `flow.jsonl` (ringkasan transaksi per candle dasar yang sudah tutup) ditambah ringkasan menit yang
    sedang berjalan dari `live.json`. Rumusnya ada di `trade_flow.footprints`.
    """
    stored = _flow_rows(folder / "flow.jsonl")
    status = live.get("flow") if live else None
    alive = bool(live and live.get("running"))
    if stored is None and not (alive and isinstance(status, dict)):
        return [], NO_FLOW_NOTE, ""  # file baru dibuat saat menit pertama tutup; sesi yang sedang jalan lanjut
    minutes = stored or []
    forming = live.get("forming_flow") if live else None
    if isinstance(forming, dict):
        extra = clean_minute(forming)
        if extra is not None and (not minutes or extra["open_time"] > minutes[-1]["open_time"]):
            minutes = [*minutes, extra]
        elif extra is not None and extra["open_time"] == minutes[-1]["open_time"]:
            # Sesi dilanjutkan di menit yang sama: menit berjalan memuat isi baris tersimpan ditambah transaksi
            # baru. Dipakai hanya bila memang lebih baru (nomor transaksi terakhirnya lebih besar).
            old, new = minutes[-1]["last_id"], extra["last_id"]
            if new is not None and (old is None or new > old):
                minutes = [*minutes[:-1], extra]
    shown = list(candles)
    if running is not None:
        shown.append(running)
    skipped: list[int] = []
    try:
        prints = footprints(
            minutes,
            shown,
            chart_ms=chart_ms,
            row_size=row_size(symbol, ticks_per_row),
            ratio=ratio,
            forming_time=None if running is None else running["open_time"],
            skipped=skipped,
        )
    except (FlowError, ProfileError) as exc:
        return [], "", str(exc)
    if skipped and not prints:
        return (
            [],
            "",
            f"Baris footprint terlalu kecil: {len(skipped)} candle menjadi lebih dari {MAX_ROWS_PER_CANDLE} baris "
            "harga, jadi tidak ada yang bisa digambar. Perbesar tick per baris footprint.",
        )
    parts = []
    window = shown[-MAX_CANDLES:]
    if skipped:
        parts.append(
            f"{len(skipped)} candle dilewati karena menjadi lebih dari {MAX_ROWS_PER_CANDLE} baris harga (candle "
            "sangat panjang); perbesar tick per baris footprint bila ingin melihatnya."
        )
    if not prints:
        parts.append("Belum ada candle di chart yang punya transaksi tersimpan.")
    else:
        text = f"Footprint terisi di {len(prints)} dari {len(window)} candle terakhir"
        partial = sum(1 for item in prints if item["partial"])
        if partial:
            text += (
                f"; {partial} ditandai 'sebagian' (transaksinya tidak lengkap: stream baru tersambung di tengah "
                "candle, sempat putus, atau volumenya tidak menutup volume kline)"
            )
        parts.append(text + ".")
    if isinstance(status, dict) and alive:
        if status.get("error"):
            parts.append(f"Stream transaksi berhenti ({status['error']}); candle baru tidak mendapat footprint.")
        elif not status.get("connected"):
            parts.append("Stream transaksi sedang tidak tersambung.")
        unsaved = status.get("unsaved")
        if isinstance(unsaved, int) and not isinstance(unsaved, bool) and unsaved > 0:
            parts.append(f"{unsaved} menit ringkasan transaksi gagal ditulis ke flow.jsonl dan tidak punya footprint.")
    elif alive:
        parts.append("Proses sesi berjalan tanpa stream transaksi, jadi candle baru tidak mendapat footprint.")
    return prints, " ".join(parts), ""


# ---------------------------------------------------------------------- pintu utama
def signature(directory: str | Path) -> str:
    """Teks pendek yang berubah bila ada file sesi yang berubah. Dipakai layar untuk tahu perlu memuat ulang."""
    folder = Path(directory)
    names = (
        "state.json",
        "bars.jsonl",
        "base.jsonl",
        "flow.jsonl",
        "trades.jsonl",
        "journal.jsonl",
        "live.json",
        "KILL",
    )
    return "|".join(str(_stamp(folder / name)) for name in names)


def _session_ohlc(rows: list[Row], forming: Mapping[str, Any] | None) -> Row:
    """Ringkasan OHLC sesi UTC berjalan dari seluruh candle utuh (SEBELUM dipotong `max_bars`).

    `has_session_open` hanya True bila candle tepat pukul 00.00 UTC (= 08.00 WITA) ada di sumber.
    Bila tidak ada (mis. sesi dimulai tengah hari), harga buka tidak ditebak.
    """
    items: list[tuple[int, float, float, float]] = []
    combined: list[Mapping[str, Any]] = list(rows)
    if forming is not None:
        combined.append(forming)
    for row in combined:
        open_time = row.get("open_time")
        if not isinstance(open_time, (int, float)) or isinstance(open_time, bool):
            continue
        o = _number(row.get("open"))
        h = _number(row.get("high"))
        lo = _number(row.get("low"))
        if o is None or h is None or lo is None:
            continue
        items.append((int(open_time), o, h, lo))
    if not items:
        return {
            "session_date": None,
            "has_session_open": False,
            "open_price": None,
            "high_price": None,
            "low_price": None,
            "candle_count": 0,
        }
    items.sort(key=lambda item: item[0])
    latest_ts = items[-1][0]
    day_start = (latest_ts // DAY_MS) * DAY_MS
    day_end = day_start + DAY_MS
    day_items = [item for item in items if day_start <= item[0] < day_end]
    session_date = datetime.fromtimestamp(latest_ts / 1000.0, tz=UTC).strftime("%Y-%m-%d")
    has_open = bool(day_items) and day_items[0][0] == day_start
    if not has_open:
        return {
            "session_date": session_date,
            "has_session_open": False,
            "open_price": None,
            "high_price": None,
            "low_price": None,
            "candle_count": len(day_items),
        }
    return {
        "session_date": session_date,
        "has_session_open": True,
        "open_price": day_items[0][1],
        "high_price": max(item[2] for item in day_items),
        "low_price": min(item[3] for item in day_items),
        "candle_count": len(day_items),
    }


def load_view(
    directory: str | Path,
    *,
    chart_minutes: int | None = None,
    max_bars: int = DEFAULT_MAX_BARS,
    now: float | None = None,
    profile_ticks: int | None = None,
    va_percent: int = DEFAULT_VA_PERCENT,
    footprint_ticks: int | None = None,
    footprint_ratio: float = DEFAULT_RATIO,
) -> Row:
    """Baca satu folder sesi dan susun semua yang dibutuhkan halaman Execution.

    Args:
        directory: Folder sesi (`runtime/live/<nama>`).
        chart_minutes: Timeframe chart dalam menit, angka bebas; kosong = timeframe sesi. Kelipatan timeframe
            sesi disusun dari candle strategi, angka lain dari candle dasar (lihat `chart_source`).
        max_bars: Jumlah candle chart terakhir yang dikirim ke layar.
        now: Jam nyata (detik) untuk menilai apakah denyut masih segar. Kosong = jam sistem.
        profile_ticks: Tick per baris untuk Volume Profile dan TPO harian. Kosong = profil tidak dihitung.
        va_percent: Persen value area profil.
        footprint_ticks: Tick per baris untuk Footprint per candle. Kosong = footprint tidak dihitung.
        footprint_ratio: Perbandingan imbalance diagonal Footprint (bawaan 3 banding 1).

    Raises:
        ViewError: Folder bukan sesi yang sah, atau timeframe chart tidak cocok.
    """
    folder = Path(directory)
    state = _cached(folder / "state.json", _parse_object, None)
    if not isinstance(state, dict) or not isinstance(state.get("engine"), dict):
        raise ViewError(f"{folder} bukan folder sesi (state.json tidak ada atau tidak terbaca).")
    engine = state["engine"]
    try:
        identity = engine["identity"]
        tf_minutes = int(identity["timeframe_minutes"])
        broker = engine["broker"]
        counters = engine.get("counters", {})
        initial = float(identity["initial_equity"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ViewError(f"{folder}: isi state.json tidak dikenali ({exc}).") from exc

    base_minutes = int(identity.get("base_minutes", 1))
    chart_minutes = tf_minutes if chart_minutes is None else chart_minutes  # disahkan `chart_source`
    # Cukup dicek ada tidaknya: isi `base.jsonl` baru dibaca bila chart atau profil memang memakainya.
    has_base = _stamp(folder / "base.jsonl") is not None
    source = chart_source(
        tf_minutes=tf_minutes, base_minutes=base_minutes, chart_minutes=chart_minutes, has_base=has_base
    )
    max_bars = max(10, min(int(max_bars), MAX_BARS_LIMIT))
    tf_ms, chart_ms = tf_minutes * MINUTE_MS, chart_minutes * MINUTE_MS

    bars: list[Row] = _cached(folder / "bars.jsonl", _parse_lines, [])
    trades: list[Row] = _cached(folder / "trades.jsonl", _parse_lines, [])
    journal: list[Row] = _cached(folder / "journal.jsonl", _parse_lines, [])
    live: Row | None = _cached(folder / "live.json", _parse_object, None)

    held = broker.get("position") if isinstance(broker.get("position"), dict) else None
    last_equity = _number(engine.get("last_equity"))
    equity_mark = _number(live.get("equity_mark")) if live else None
    if equity_mark is None:
        equity_mark = last_equity
    price = _number(live.get("price")) if live else None
    if price is None and bars:
        price = float(bars[-1]["close"])

    forming = live.get("forming") if live and isinstance(live.get("forming"), dict) else None
    minute = live.get("forming_base") if live and isinstance(live.get("forming_base"), dict) else None
    cleaned_base: list[Row] | None = None
    chart_note = ""
    if source == SOURCE_BARS:
        closed, running, dropped = build_candles(bars, forming, tf_ms=tf_ms, chart_ms=chart_ms, equity_mark=equity_mark)
        member = "candle sesi"
    else:
        # Timeframe yang bukan kelipatan timeframe sesi: susun dari candle dasar. Ekuitas = catatan candle dasar
        # terakhir di dalamnya; baris lama tanpa catatan itu memakai candle strategi terakhir yang sudah tutup.
        base_rows = _cached(folder / "base.jsonl", _parse_lines, None) or []
        base_ms = base_minutes * MINUTE_MS
        cleaned_base = clean_base_cached(base_rows)
        closed, running, dropped = _base_candles(
            cleaned_base, minute, base_ms=base_ms, chart_ms=chart_ms, max_bars=max_bars, equity_mark=equity_mark
        )
        steps = _equity_steps(bars, tf_ms)
        for candle in closed:
            if candle["equity"] is None:
                candle["equity"] = _equity_at(steps, candle["open_time"] + chart_ms)
        if running is not None and running["equity"] is None and cleaned_base:
            # Candle berjalan tanpa nilai langsung (tidak ada candle dasar berjalan): pakai catatan sampai candle
            # dasar terakhir yang BENAR-BENAR ada, bukan sampai ujung candle chart yang belum tercapai.
            running["equity"] = _equity_at(steps, int(cleaned_base[-1]["open_time"]) + base_ms)
        member = "candle dasar"
        if live and live.get("running") and "forming_base" not in live:
            chart_note = (
                "Proses sesi masih memakai kode lama, jadi candle yang sedang berjalan belum dikirim untuk timeframe "
                "ini: chart baru bertambah tiap candle dasar tutup. Jalankan ulang sesinya dengan --resume (sesi "
                "demo: mulai demo baru)."
            )
    if cleaned_base:
        session_ohlc = _session_ohlc(cleaned_base, minute if minute is not None else forming)
    else:
        session_ohlc = _session_ohlc(bars, forming)
    if dropped:
        text = f"{dropped} candle chart dibuang karena {member} di dalamnya tidak lengkap."
        chart_note = f"{text} {chart_note}".strip()
    closed = closed[-max_bars:]
    times = {candle["open_time"] for candle in closed}
    if running is not None:
        times.add(running["open_time"])

    profiles: list[Row] = []
    profile_note = profile_error = ""
    if profile_ticks is not None:
        profiles, profile_note, profile_error = _profiles(
            folder,
            str(identity.get("symbol", "")),
            base_minutes * MINUTE_MS,
            sorted(times),
            profile_ticks,
            va_percent,
        )

    prints: list[Row] = []
    footprint_note = footprint_error = ""
    if footprint_ticks is not None:
        prints, footprint_note, footprint_error = _footprints(
            folder, str(identity.get("symbol", "")), chart_ms, closed, running, live, footprint_ticks, footprint_ratio
        )

    rejections = _rejections(journal)
    kill_path = folder / "KILL"
    beat = _stamp(folder / "live.json")
    clock = datetime.now(tz=UTC).timestamp() if now is None else float(now)
    beat_age = None if beat is None else max(clock - beat[0] / 1e9, 0.0)
    silence = None
    if live and live.get("last_message_ms") is not None and live.get("written_ms") is not None:
        silence = max((float(live["written_ms"]) - float(live["last_message_ms"])) / 1000.0, 0.0)
    cash = _number(broker.get("cash"))
    info = _start_info(journal)

    return {
        "session": folder.name,
        "directory": str(folder),
        "identity": {
            "strategy": str(identity.get("strategy", "")),
            "symbol": str(identity.get("symbol", "")),
            "timeframe_minutes": tf_minutes,
            "base_minutes": base_minutes,
            "params": dict(identity.get("params") or {}),
            "initial_equity": initial,
            "fee_rate": _number(identity.get("fee_rate")),
            "slippage_rate": _number(identity.get("slippage_rate")),
        },
        "info": info,
        "synthetic": info["data_source"] == "synthetic",
        "chart_minutes": chart_minutes,
        "chart_source": source,
        "has_base": has_base,
        "candles": closed,
        "forming": running,
        "session_ohlc": session_ohlc,
        "dropped_candles": dropped,
        "chart_note": chart_note,
        "profiles": profiles,
        "profile_note": profile_note,
        "profile_error": profile_error,
        "footprints": prints,
        "footprint_note": footprint_note,
        "footprint_error": footprint_error,
        "markers": _markers(trades, held, rejections, times, chart_ms),
        "lines": _lines(held),
        "position_box": _position_box(
            held,
            price,
            None if held is None or equity_mark is None or cash is None else equity_mark - cash,
            times,
            chart_ms,
        ),
        "health": _health(live, beat_age),
        "beat_age_seconds": beat_age,
        "connection": {
            "connected": bool(live and live.get("connected")),
            "silence_seconds": silence,
            "reconnects": int(live.get("reconnects") or 0) if live else 0,
            "backfilled": int(live.get("backfilled") or 0) if live else 0,
        },
        "account": {
            "initial_equity": initial,
            "equity": last_equity,
            "equity_mark": equity_mark,
            "cash": cash,
            "price": price,
            "unrealized": None if held is None or equity_mark is None or cash is None else equity_mark - cash,
            "position": held,
            "last_bar_ms": engine.get("last_base_time"),
        },
        "risk": _risk_status(engine.get("risk") or {}, kill_path),
        "exchange": live.get("exchange") if live and isinstance(live.get("exchange"), dict) else None,
        "kill_file": kill_path.exists(),
        "summary": {
            "live_bars": int(counters.get("live_bars", 0)),
            "warmup_bars": int(counters.get("warmup_bars", 0)),
            "entry_signals": int(counters.get("entry_signals", 0)),
            "n_trades": len(trades),
            "costs": sum(_costs(trade) for trade in trades),
            "net_pnl": sum(float(trade.get("net_pnl") or 0.0) for trade in trades),
            "rejections": len(rejections),
        },
        "trade_rows": _trade_rows(trades),
        "rejection_rows": _rejection_rows(rejections),
        "journal_rows": _journal_rows(journal),
    }


# ---------------------------------------------------------------------- teks siap tampil
HEALTH_TEXT = {
    HEALTH_RUNNING: "Berjalan",
    HEALTH_STALE: "Diam",
    HEALTH_STOPPED: "Berhenti",
    HEALTH_UNKNOWN: "Tidak diketahui",
}


def _percent(fraction: Any, digits: int = 2, *, signed: bool = False) -> str:
    value = _number(fraction)
    return "-" if value is None else f"{num(value * 100.0, digits, signed=signed)}%"


def _seconds(value: float | None) -> str:
    if value is None:
        return "-"
    if value < 90:
        return f"{value:.0f} detik"
    if value < 5400:
        return f"{value / 60:.0f} menit"
    return f"{value / 3600:.1f} jam".replace(".", ",")


def _amount(value: Any) -> str:
    """Jumlah posisi dari teks desimal bursa (mis. '-0.109') ke gaya Indonesia. Bukan angka menjadi '-'."""
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return "-"
    return format(number, "f").replace(".", ",") if number.is_finite() else "-"


def _exact(value: Any) -> Decimal | None:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def exchange_fields(exchange: Any, *, testnet: bool = False, running: bool = True) -> dict[str, str]:
    """Teks siap tampil untuk bagian "Order testnet" di kartu Akun, dari blok `exchange` di `live.json`.

    Args:
        exchange: Blok `exchange` dari `live.json`; kosong bila sesi tidak menulisnya.
        testnet: True bila catatan mulai sesi menyebut mode testnet. Sesi juga dianggap testnet bila blok
            `exchange` ada.
        running: True bila sesi sedang berjalan (denyut segar). Bila tidak, teks keadaan menyebut bahwa itu
            keadaan terakhir, bukan keadaan sekarang.

    Sesi paper biasa: `testnet` kosong dan bagian tersebut tidak ditampilkan.
    """
    empty = {
        "exchange_state": "-",
        "exchange_position": "-",
        "exchange_orders": "-",
        "exchange_slip": "-",
        "exchange_stop": "-",
    }
    if not isinstance(exchange, dict):
        if not testnet:
            return {"testnet": "", **empty}
        return {
            "testnet": "1",
            **empty,
            "exchange_state": (
                "Keadaan order tidak tersedia: sesi ini dijalankan tanpa denyut (--heartbeat-seconds 0). Lihat "
                "orders.jsonl di folder sesi"
            ),
        }
    reason = str(exchange.get("reason") or "tidak tercatat")
    state = "Aktif: masuk dan keluar akun tiruan dikirim ke testnet"
    if exchange.get("state") != "ok":
        state = f"BERHENTI membuka posisi. {reason}"
    elif not running:
        state = "Sesi tidak berjalan: tidak ada order yang dikirim. Keadaan terakhir: tanpa masalah"
    if exchange.get("state") != "ok" and not running:
        state = f"Sesi tidak berjalan. Keadaan terakhir: {state}"
    held, venue = _amount(exchange.get("held")), _amount(exchange.get("exchange"))
    if venue == "-":
        position = f"Catatan sesi {held}; akun testnet belum dicek"
    else:
        match = "cocok" if _exact(exchange.get("held")) == _exact(exchange.get("exchange")) else "TIDAK COCOK"
        position = (
            f"Catatan sesi {held}; akun testnet {venue} ({match}), dicek {wita(_number(exchange.get('checked_ms')))}"
        )
    if exchange.get("check_error"):
        position += ". Pengecekan terakhir gagal: bursa tidak bisa dihubungi"

    def count(key: str) -> int:
        return int(_number(exchange.get(key)) or 0)

    orders = (
        f"{count('sent')} dikirim, {count('filled')} terisi, {count('rejected')} ditolak, {count('unknown')} tidak "
        f"diketahui, {count('skipped')} tidak dikirim"
    )
    guard = exchange.get("stop")
    placed, fired = count("stops_placed"), count("stops_fired")
    if isinstance(guard, dict) and guard.get("status") == "NEW":
        way = "jual" if guard.get("side") == "SELL" else "beli"
        stop = f"Terpasang: {way} seluruh posisi bila harga menyentuh {_amount(guard.get('trigger'))}"
        checked = _number(exchange.get("stop_checked_ms"))
        if exchange.get("stop_check_error"):
            stop = f"TIDAK PASTI: {stop[0].lower()}{stop[1:]} menurut catatan, tetapi pengecekan terakhir gagal"
        elif checked is not None:
            stop += f", dipastikan {wita(checked)}"
    elif isinstance(guard, dict):
        stop = f"TIDAK PASTI: order stop berstatus {guard.get('status') or 'tidak diketahui'}; periksa akun testnet"
    elif "use_stop" not in exchange:
        stop = "Tidak dipakai: sesi ini dibuat sebelum order stop di bursa ada"
    elif not exchange.get("use_stop"):
        stop = "Dimatikan (--no-exchange-stop): posisi testnet tanpa pelindung bila program mati"
    elif _exact(exchange.get("held")) not in (None, _exact("0")):
        stop = "TIDAK ADA padahal posisi masih dipegang; periksa akun testnet"
    else:
        stop = "Tidak ada posisi, jadi tidak ada order stop"
    if "use_stop" in exchange and (placed or fired):
        stop += f". Sesi jalan ini: {placed} dipasang, {fired} terpicu"
    slip, delay = _number(exchange.get("slip_bps_mean")), _number(exchange.get("delay_ms_mean"))
    cost = "-"
    if slip is not None:
        cost = f"{num(slip, 1, signed=True)} bps per order"
        if delay is not None:
            cost += f"; jeda kirim {_seconds(max(delay, 0.0) / 1000.0)}"
    return {
        "testnet": "1",
        "exchange_state": state,
        "exchange_position": position,
        "exchange_orders": orders,
        "exchange_slip": cost,
        "exchange_stop": stop,
    }


def display_fields(view: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    """Teks siap tampil untuk kartu status di halaman Execution, dari hasil `load_view`.

    Mengembalikan tiga kelompok: `head` (sesi dan koneksi), `account` (akun dan posisi), `risk` (aturan
    risiko). Semua nilai berupa teks; angka memakai format Indonesia dan waktu memakai WITA.
    """
    identity, info, account = view["identity"], view["info"], view["account"]
    connection, summary, risk = view["connection"], view["summary"], view["risk"]
    health = view["health"]

    if health == HEALTH_RUNNING:
        detail = f"Denyut terakhir {_seconds(view['beat_age_seconds'])} lalu."
    elif health == HEALTH_STALE:
        detail = (
            f"Denyut terakhir {_seconds(view['beat_age_seconds'])} lalu. Proses run_live kemungkinan mati atau "
            "macet; periksa terminalnya."
        )
    elif health == HEALTH_STOPPED:
        detail = f"Alasan: {info['stop_reason'] or 'tidak tercatat'}."
    else:
        detail = "Folder sesi ini tidak punya live.json (dibuat sebelum chart live ada, atau denyut dimatikan)."

    if health != HEALTH_RUNNING:
        link = "Tidak tersambung (sesi tidak berjalan)"
    elif connection["connected"]:
        link = f"Tersambung; pesan terakhir {_seconds(connection['silence_seconds'])} sebelum denyut"
    else:
        link = "Terputus; sedang menyambung ulang"

    params = ", ".join(f"{key}={value}" for key, value in identity["params"].items()) or "-"
    head = {
        "strategy": identity["strategy"],
        "symbol": identity["symbol"],
        "market": info["market"] or "-",
        "timeframe": f"{identity['timeframe_minutes']} menit (candle dasar {identity['base_minutes']} menit)",
        "params": params,
        "source": "Candle BUATAN (demo), bukan data pasar" if view["synthetic"] else "Data pasar langsung",
        "started": wita(info["started_ms"]),
        "tracker_id": str(info["tracker_id"] or "-"),
        "hypothesis": str(info["hypothesis"] or "-"),
        "health": HEALTH_TEXT[health],
        "health_detail": detail,
        "connection": link,
        "reconnects": f"{connection['reconnects']} kali; {connection['backfilled']} candle diisi dari REST",
        "last_bar": wita(account["last_bar_ms"]),
        "bars": f"{summary['live_bars']} candle sesi, {summary['warmup_bars']} pemanasan",
    }

    held = account["position"]
    initial, mark = account["initial_equity"], account["equity_mark"]
    change = None if mark is None else mark - initial
    position = "Tidak ada"
    if held is not None:
        position = f"{'LONG' if held.get('side') == 1 else 'SHORT'} qty {num(held.get('qty'), 3)}"
    money = {
        "equity": num(mark),
        "equity_change": "-"
        if change is None
        else f"{num(change, 2, signed=True)} ({_percent(change / initial, signed=True)})",
        "initial": num(initial),
        "cash": num(account["cash"]),
        "price": num(account["price"]),
        "position": position,
        "entry": "-" if held is None else f"{num(held.get('entry_price'))} pada {wita(held.get('entry_time'))}",
        "stop": "-" if held is None else num(held.get("stop")),
        "take_profit": "-" if held is None else num(held.get("take_profit")),
        "unrealized": num(account["unrealized"], 2, signed=True),
        "n_trades": str(summary["n_trades"]),
        "costs": num(summary["costs"], 4),
        "net_pnl": num(summary["net_pnl"], 4, signed=True),
        "rejections": str(summary["rejections"]),
        "entry_signals": str(summary["entry_signals"]),
        **exchange_fields(
            view.get("exchange"), testnet=info.get("mode") == "testnet", running=health == HEALTH_RUNNING
        ),
    }

    config = risk.get("config", {})
    blocks = risk.get("blocks") or []
    kill = "Tidak aktif"
    if view["kill_file"]:
        kill = "AKTIF lewat file KILL: order pembuka posisi ditolak"
    elif risk.get("kill_active"):
        kill = f"AKTIF ({risk.get('kill_reason', '')}): {risk.get('kill_detail', '')}".strip()
    session_pct = _percent(risk.get("session_pnl_fraction"), signed=True)
    rules = {
        "can_open": "-" if not risk else ("Boleh" if risk.get("can_open") else "Diblokir"),
        "blocks": _reasons(blocks) if blocks else "Tidak ada",
        "session_pnl": f"{num(risk.get('session_pnl'), 2, signed=True)} ({session_pct})",
        "daily_loss_room": num(risk.get("daily_loss_room")),
        "daily_loss_limit": _percent(config.get("daily_loss_limit")),
        "drawdown": f"{_percent(risk.get('drawdown_fraction'))} dari batas {_percent(config.get('max_drawdown'))}",
        "risk_per_trade": _percent(config.get("risk_per_trade")),
        "max_leverage": f"{num(config.get('max_leverage'), 1)}x",
        "trades_in_session": f"{risk.get('trades_in_session', '-')} dari {config.get('max_trades_per_session', '-')}",
        "consecutive_losses": f"{risk.get('consecutive_losses', '-')} dari {config.get('max_consecutive_losses', '-')}",
        "kill": kill,
    }
    return {"head": head, "account": money, "risk": rules}


def chart_rows(view: Mapping[str, Any]) -> list[Row]:
    """Candle untuk chart (yang tutup lalu yang sedang berjalan), waktu dalam detik UTC."""
    candles = list(view["candles"])
    if view["forming"] is not None:
        candles.append(view["forming"])
    return [
        {
            "time": candle["open_time"] // 1000,
            "open": candle["open"],
            "high": candle["high"],
            "low": candle["low"],
            "close": candle["close"],
            "volume": candle["volume"],
            "delta": _delta(candle),
            "equity": candle["equity"],
        }
        for candle in candles
    ]


def _delta(candle: Mapping[str, Any]) -> float | None:
    """Volume delta satu candle: volume beli agresif dikurangi volume jual agresif.

    Kline Binance memberi volume total dan volume beli agresif (taker buy), sehingga jual agresif = total - beli
    dan delta = 2 x beli - total. None bila sumbernya tidak punya angka beli agresif.
    """
    taker = _number(candle.get("taker_buy_base"))
    return None if taker is None else 2.0 * taker - float(candle["volume"])


_PROFILE_KEYS = (
    "partial",
    "developing",
    "row_size",
    "prices",
    "tpo",
    "vp",
    "vp_bull",
    "vp_bear",
    "tpo_poc",
    "tpo_vah",
    "tpo_val",
    "vp_poc",
    "vp_vah",
    "vp_val",
)


def chart_profiles(view: Mapping[str, Any]) -> list[Row]:
    """Profil harian untuk chart: waktu dalam detik UTC, hanya isi yang dipakai menggambar."""
    return [
        {"from": day["from_ms"] // 1000, "to": day["to_ms"] // 1000, **{key: day[key] for key in _PROFILE_KEYS}}
        for day in view["profiles"]
    ]


def profile_key(view: Mapping[str, Any]) -> str:
    """Teks pendek yang berubah bila profil harian berubah; layar hanya mengirim ulang profil saat ini berganti."""
    days = view["profiles"]
    if not days:
        return ""
    last = days[-1]
    return f"{len(days)}|{days[0]['from_ms']}|{last['to_ms']}|{last['last_ms']}|{last['bars']}|{last['row_size']}"


_FOOTPRINT_KEYS = (
    "row_size",
    "prices",
    "buy",
    "sell",
    "buy_marks",
    "sell_marks",
    "poc",
    "delta",
    "buy_total",
    "sell_total",
    "stacked_buy",
    "stacked_sell",
    "coverage",
    "partial",
)


def chart_footprints(view: Mapping[str, Any]) -> list[Row]:
    """Footprint untuk chart: waktu dalam detik UTC, hanya isi yang dipakai menggambar."""
    return [
        {"time": item["open_time"] // 1000, **{key: item[key] for key in _FOOTPRINT_KEYS}}
        for item in view["footprints"]
    ]


def whole_number(text: str, *, max_digits: int = 9) -> int | None:
    """Isian angka bulat dari browser, atau None bila bukan deretan angka 0-9 yang wajar.

    `str.isdigit` saja tidak cukup: ia menerima angka pangkat ("²") yang ditolak `int`, dan deretan angka yang
    sangat panjang membuat `int` atau hitungan sesudahnya melempar exception.
    """
    text = text.strip()
    if not (text.isascii() and text.isdigit()) or len(text.lstrip("0")) > max_digits:
        return None
    return int(text)


def footprint_marks(view: Mapping[str, Any]) -> dict[int, int]:
    """Sidik isi tiap footprint: waktu candle (detik UTC) -> angka yang berubah bila isi yang digambar berubah
    (volume per baris, tanda imbalance, POC, cakupan, tanda 'sebagian', tinggi baris)."""
    return {
        item["open_time"] // 1000: hash(
            (
                item["row_size"],
                item["prices"][0],
                tuple(item["buy"]),
                tuple(item["sell"]),
                tuple(item["buy_marks"]),
                tuple(item["sell_marks"]),
                item["poc"],
                item["coverage"],
                item["partial"],
            )
        )
        for item in view["footprints"]
    }


def footprint_changes(
    view: Mapping[str, Any], sent: Mapping[int, int], marks: Mapping[int, int]
) -> tuple[list[Row], list[int]]:
    """Selisih footprint terhadap yang sudah dikirim ke chart: `(yang baru atau berubah, waktu yang dihapus)`.

    `sent` adalah `footprint_marks` kiriman sebelumnya, `marks` yang sekarang. Semua perubahan ikut, bukan hanya
    candle terakhir: transaksi yang ditambal bisa mengisi beberapa candle lama sekaligus, cakupan candle lama bisa
    berubah, dan footprint bisa hilang (keluar dari jendela, candle menjadi terlalu banyak baris).
    """
    changed = [row for row in chart_footprints(view) if sent.get(row["time"]) != marks[row["time"]]]
    return changed, sorted(time for time in sent if time not in marks)


def chart_position(view: Mapping[str, Any]) -> Row | None:
    """Kotak posisi terbuka untuk chart, waktu dalam detik UTC. None bila tidak ada posisi."""
    box = view.get("position_box")
    if not box:
        return None
    start = box["time_ms"]
    return {**box, "time": None if start is None else start // 1000}


def chart_markers(view: Mapping[str, Any]) -> list[Row]:
    """Penanda untuk chart, waktu dalam detik UTC."""
    return [{**mark, "time": mark["time_ms"] // 1000} for mark in view["markers"]]


__all__ = [
    "HEALTH_TEXT",
    "chart_footprints",
    "chart_markers",
    "chart_profiles",
    "chart_rows",
    "display_fields",
    "exchange_fields",
    "DEFAULT_MAX_BARS",
    "HEALTH_RUNNING",
    "HEALTH_STALE",
    "HEALTH_STOPPED",
    "HEALTH_UNKNOWN",
    "MAX_BARS_LIMIT",
    "STALE_SECONDS",
    "WITA_OFFSET_SECONDS",
    "ViewError",
    "build_candles",
    "clear_cache",
    "list_sessions",
    "load_view",
    "NO_BASE_NOTE",
    "NO_FLOW_NOTE",
    "footprint_changes",
    "footprint_marks",
    "whole_number",
    "num",
    "profile_key",
    "session_dir",
    "signature",
    "wita",
]
