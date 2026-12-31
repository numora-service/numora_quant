"""Katalog strategi untuk layar (M8): daftar, detail, dan perbandingan.

Modul ini PEMBACA. Ia tidak menjalankan pengujian, tidak membaca candle, dan tidak menghitung ulang apa pun:
semua angka diambil apa adanya dari catatan `TestTracker` (`research/test_tracker.jsonl`), dan daftar strategi
diambil dari `STRATEGY_REGISTRY`. Karena itu membuka halaman Strategy tidak menambah jumlah pengujian.

Aturan pemilihan bukti:

- Hasil yang ditampilkan untuk satu strategi adalah catatan TERAKHIR (urutan tulis) berjenis `backtest` atau
  `walk_forward` yang bertanda `touches_holdout = false`. Tidak ada pemilihan "hasil terbaik"; bila catatan
  terakhir tidak lengkap, isian yang kosong ditulis "-" dan catatan lain tidak dipakai sebagai gantinya.
- Catatan `replay` (candle tersimpan diputar lewat engine live) DIPISAH: tidak dipakai sebagai hasil historis,
  tidak ikut peringkat, dan tidak ikut Bandingkan (keputusan pemilik 30 Des 2026). Ia hanya ikut dihitung dan
  muncul di riwayat catatan.
- Catatan yang menyentuh holdout, atau yang tidak punya tanda itu, tidak pernah dipakai sebagai hasil dan
  angkanya tidak dikirim ke layar. Hitungan pengujiannya tetap dijumlahkan. Tanda saja tidak dipercaya:
  catatan bertanda `false` yang rentang datanya jelas bersinggungan dengan `PROJECT_HOLDOUT` juga ditolak.
- Sesi paper, replay, cek paritas mesin, riset lama, dan penilaian model bukan hasil historis strategi. Mereka hanya
  ikut dihitung dan muncul di riwayat catatan.
- Kosong bukan nol: angka yang tidak tercatat ditulis "-".
- Putusan dan checklist diambil dari catatan (dihitung saat pengujian dijalankan), tidak dihitung ulang di
  sini. p terkoreksi juga memakai jumlah pengujian saat itu, bukan jumlah sekarang.

Peringkat di Daftar memakai skor komposit 0 sampai 100 (`composite_score`), yang hanya menggabungkan angka
yang sudah tersimpan di catatan. Skor mengurutkan, tidak memutuskan: layak atau tidak tetap ditentukan
checklist. Strategi yang rugi setelah biaya mendapat skor 0.
Untuk walk-forward, skor dikali bagian jendela uji yang berdagang (`fold_coverage`): strategi yang hanya
berdagang di 4 dari 21 jendela uji mendapat 4/21 dari skornya, karena angkanya hanya mewakili sebagian kecil
rentang dan drawdown yang kecil bisa berasal dari tidak adanya posisi (keputusan pemilik 30 Des 2026: skor
turun, bukan hanya peringatan).
Strategi dengan kurang dari `MIN_RANK_TRADES` trade tetap diberi nomor peringkat, tetapi dengan peringatan:
dengan trade sesedikit itu urutan lebih banyak ditentukan kebetulan (keputusan pemilik 30 Des 2026: cukup
peringatan).

Waktu ditampilkan dalam WITA (UTC+8). `data_start` dan `data_end` di catatan adalah teks UTC; `data_end`
bersifat eksklusif (candle pada waktu itu tidak ikut).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .._2_strategy.strategies import STRATEGY_REGISTRY
from .._2_strategy.strategies.base import StrategySpec
from .holdout import PROJECT_HOLDOUT
from .tracker import (
    KIND_BACKTEST,
    KIND_HOLDOUT_OPEN,
    KIND_LEGACY,
    KIND_MODEL_EVAL,
    KIND_PAPER,
    KIND_PARITY,
    KIND_REPLAY,
    KIND_WALK_FORWARD,
    TestTracker,
    TrackerError,
)

RESULT_KINDS = (KIND_BACKTEST, KIND_WALK_FORWARD)
KIND_LABEL = {
    KIND_BACKTEST: "Backtest",
    KIND_WALK_FORWARD: "Walk-forward",
    KIND_REPLAY: "Replay",
    KIND_PAPER: "Sesi paper",
    KIND_PARITY: "Cek paritas mesin",
    KIND_LEGACY: "Riset lama",
    KIND_MODEL_EVAL: "Penilaian model",
    KIND_HOLDOUT_OPEN: "Pembukaan holdout",
}
EMPTY = "-"
NO_RESULT = "Belum ada hasil historis"
UNKNOWN = "tidak diketahui"
OTHER_KIND = "Jenis lain"
MAX_COUNT = 10**12  # n_tests di atas ini dianggap catatan rusak
MAX_DEPTH = 3  # kedalaman daftar nilai parameter yang masih ditulis
MIN_OPACITY = 0.45  # teks persentase paling rendah; yang paling tinggi 1.0
MIN_RANK_TRADES = 30  # di bawah ini strategi diberi peringatan dan tidak diberi nomor peringkat
FEW_TRADES = f"Kurang dari {MIN_RANK_TRADES} trade: angka belum bisa dipegang"
IDLE_FOLDS = "Hanya {traded} dari {total} jendela uji berdagang: angka tidak mewakili seluruh rentang"
# Skor komposit: (kunci, bobot, nama di layar). Jumlah bobot 100. Tiap bagian bernilai 0 sampai 1.
SCORE_PARTS = (
    ("sharpe", 30, "Sharpe tahunan"),
    ("calmar", 25, "hasil tahunan dibanding drawdown"),
    ("stability", 20, "periode positif"),
    ("profit_factor", 15, "profit factor"),
    ("significance", 10, "signifikansi"),
)
LOSS_SCORE = "Hasil bersih tidak positif setelah biaya: skor 0"
COVERAGE_SCORE = "dikali {traded}/{total} jendela uji yang berdagang"
SHARPE_FULL = 2.0  # Sharpe tahunan setinggi ini atau lebih mendapat nilai penuh
CALMAR_FULL = 3.0  # hasil tahunan dibagi drawdown terdalam setinggi ini atau lebih mendapat nilai penuh
PROFIT_FACTOR_FULL = 2.0  # profit factor setinggi ini atau lebih mendapat nilai penuh; 1.0 ke bawah = nol
_WITA = timedelta(hours=8)
_TEXT_TIME = "%Y-%m-%d %H:%M"

RISK_LABEL = {
    "risk_per_trade": ("Risiko per trade", "percent"),
    "daily_loss_limit": ("Batas rugi harian", "percent"),
    "max_drawdown": ("Batas drawdown", "percent"),
    "max_leverage": ("Leverage maksimum", "times"),
    "max_symbol_leverage": ("Leverage maksimum per simbol", "times"),
    "max_open_positions": ("Posisi terbuka maksimum", "count"),
    "max_trades_per_session": ("Trade maksimum per session", "count"),
    "max_consecutive_losses": ("Rugi beruntun maksimum", "count"),
    "min_stop_fraction": ("Jarak stop minimum", "percent"),
    "session_start_utc_hour": ("Awal session", "hour"),
}

Row = dict[str, Any]
Text = dict[str, str]


class StrategyViewError(RuntimeError):
    """Catatan pengujian tidak bisa dibaca dengan utuh. Pesannya aman ditampilkan (tanpa alamat folder)."""


# ---------------------------------------------------------------------- format
def number(value: Any) -> float | None:
    """Angka terhingga, atau None. `bool`, teks, NaN, dan tak hingga bukan angka."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        out = float(value)
    except OverflowError:  # bilangan bulat yang terlalu besar untuk float
        return None
    return out if math.isfinite(out) else None


def num(value: Any, digits: int = 2, *, signed: bool = False) -> str:
    """Angka gaya Indonesia: titik pemisah ribuan, koma desimal. Bukan angka menjadi "-"."""
    parsed = number(value)
    if parsed is None:
        return EMPTY
    text = f"{parsed:+,.{digits}f}" if signed else f"{parsed:,.{digits}f}"
    return text.replace(",", "\u00a0").replace(".", ",").replace("\u00a0", ".")


def whole(value: Any) -> str:
    """Bilangan bulat dengan pemisah ribuan. Bukan bilangan bulat menjadi "-"."""
    if isinstance(value, bool) or not isinstance(value, int):
        return EMPTY
    if abs(value) > MAX_COUNT:
        return EMPTY
    return f"{value:,}".replace(",", ".")


def percent(value: Any, digits: int = 2, *, signed: bool = False) -> str:
    """Angka yang SUDAH dalam persen (kolom `*_pct`)."""
    text = num(value, digits, signed=signed)
    return text if text == EMPTY else f"{text}%"


def rate(value: Any, digits: int = 2) -> str:
    """Pecahan (kolom `*_rate`, 0.0005) sebagai persen (0,05%)."""
    parsed = number(value)
    return EMPTY if parsed is None else f"{num(parsed * 100.0, digits)}%"


def _utc_moment(text: Any) -> datetime | None:
    """Teks waktu UTC `YYYY-MM-DD HH:MM` dari catatan sebagai waktu UTC, atau None bila tidak dikenal."""
    if not isinstance(text, str):
        return None
    try:
        return datetime.strptime(text.strip(), _TEXT_TIME).replace(tzinfo=UTC)
    except ValueError:
        pass
    # Bentuk lain yang masih jelas maknanya (tanggal saja, ISO dengan detik atau zona) ikut dikenali. Tanpa ini
    # catatan bertanggal `2026-05-02` lolos dari pemeriksaan holdout hanya karena tidak menulis jam.
    try:
        moment = datetime.fromisoformat(text.strip())
    except ValueError:
        return None
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def wita_text(text: Any) -> str:
    """Teks waktu UTC `YYYY-MM-DD HH:MM` dari catatan menjadi teks WITA. Teks yang tidak dikenal menjadi "-"."""
    moment = _utc_moment(text)
    if moment is None:
        return EMPTY
    try:
        return (moment + _WITA).strftime(_TEXT_TIME)
    except OverflowError:  # tahun 9999 dan sejenisnya
        return EMPTY


def wita_stamp(text: Any) -> str:
    """Waktu ISO dengan zona (`recorded_at`) menjadi teks WITA. Tanpa zona dianggap UTC."""
    if not isinstance(text, str):
        return EMPTY
    try:
        moment = datetime.fromisoformat(text.strip())
    except ValueError:
        return EMPTY
    try:
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        return (moment.astimezone(UTC) + _WITA).strftime(_TEXT_TIME)
    except OverflowError:  # tahun 1 atau 9999 yang bergeser keluar kalender
        return EMPTY


def _plain(value: Any, depth: int = 0) -> str:
    """Satu nilai parameter sebagai teks pendek. Daftar yang bersarang lebih dari `MAX_DEPTH` ditulis "-"."""
    if value is None or depth > MAX_DEPTH:
        return EMPTY
    if isinstance(value, bool):
        return "ya" if value else "tidak"
    if isinstance(value, int):
        return str(value) if abs(value) <= MAX_COUNT else EMPTY
    if isinstance(value, float):
        return EMPTY if not math.isfinite(value) else f"{value:g}".replace(".", ",")
    if isinstance(value, (list, tuple)):
        return " / ".join(_plain(item, depth + 1) for item in value) if value else EMPTY
    if isinstance(value, str):
        return value
    return EMPTY  # objek bersarang (dict dan sejenisnya) bukan nilai parameter


def params_text(params: Any) -> str:
    """Parameter sebagai `nama = nilai; ...`. Daftar nilai (grid walk-forward) ditulis `24 / 48 / 96`."""
    if not isinstance(params, Mapping) or not params:
        return EMPTY
    return "; ".join(f"{key} = {_plain(value)}" for key, value in params.items())


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else EMPTY


def period_text(record: Mapping[str, Any]) -> str:
    """Rentang data dalam WITA; ujung kanan eksklusif."""
    start, end = wita_text(record.get("data_start")), wita_text(record.get("data_end"))
    if start == EMPTY and end == EMPTY:
        return EMPTY
    return f"{start} sampai sebelum {end} WITA"


def risk_text(risk: Any) -> str:
    """Aturan risk engine yang dipakai pengujian, satu kalimat."""
    if not isinstance(risk, Mapping) or not risk:
        return EMPTY
    parts: list[str] = []
    for key, (label, style) in RISK_LABEL.items():
        if key not in risk:
            continue
        value = risk[key]
        if value is None:
            # Hanya batas per simbol yang boleh kosong (artinya sama dengan batas total, lihat `RiskConfig`).
            shown = "mengikuti batas total" if key == "max_symbol_leverage" else UNKNOWN
        elif style == "percent":
            shown = rate(value)
        elif style == "times":
            shown = f"{_plain(value)}x"
        elif style == "hour":
            shown = f"{_plain(value)}.00 UTC"
        else:
            shown = _plain(value)
        parts.append(f"{label} {shown}")
    return "; ".join(parts) if parts else EMPTY


def costs_text(record: Mapping[str, Any]) -> str:
    """Asumsi biaya pengujian. Pecahan di catatan ditulis sebagai persen per sisi."""
    fee, slip, funding = record.get("fee_rate"), record.get("slippage_rate"), record.get("funding_rate_8h")
    mode = record.get("funding_mode")
    if mode is None and number(fee) is None and number(slip) is None and number(funding) is None:
        return EMPTY
    held = number(funding)
    if mode == "historical":
        funded = f"funding historis Binance, {whole(record.get('funding_count'))} kejadian"
    elif mode == "none":
        funded = "funding tidak dihitung"
    elif held is None or mode not in (None, "fixed"):
        funded = f"funding {UNKNOWN}"
    elif mode == "fixed":
        funded = f"funding tetap {rate(held, 4)} per 8 jam"
    elif held == 0:
        funded = "funding tidak dihitung"
    else:
        funded = f"funding {rate(held, 4)} per 8 jam"
    return f"fee {rate(fee, 3)} dan slippage {rate(slip, 3)} per sisi; {funded}"


def market_text(record: Mapping[str, Any]) -> str:
    symbol, market = _text(record.get("symbol")), _text(record.get("market"))
    if symbol == EMPTY and market == EMPTY:
        return EMPTY
    return f"{symbol} ({market})"


def timeframe_text(record: Mapping[str, Any]) -> str:
    minutes = record.get("timeframe_minutes")
    if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes <= 0:
        return EMPTY
    return f"{minutes} menit"


def kind_text(kind: Any) -> str:
    """Nama jenis catatan. Jenis yang tidak dikenal TIDAK disalin ke layar (isinya bisa apa saja)."""
    if not isinstance(kind, str) or not kind.strip():
        return EMPTY
    return KIND_LABEL.get(kind, OTHER_KIND)


def _flag(value: Any) -> str:
    return EMPTY if not isinstance(value, bool) else ("ya" if value else "tidak")


# ---------------------------------------------------------------------- membaca
def read_records(path: str | Path | None = None) -> list[Row]:
    """Semua catatan tracker dalam satu kali baca, sudah diperiksa.

    Raises:
        StrategyViewError: File rusak, atau ada catatan dengan `n_tests` yang bukan bilangan bulat tidak
            negatif. Hitungan parsial tidak pernah dikembalikan, karena itu berarti pengujian terhitung
            kurang.
    """
    tracker = TestTracker(path)
    try:
        records = tracker.records()
    except TrackerError as exc:
        message = str(exc).replace(str(tracker.path), tracker.path.name)
        raise StrategyViewError(f"Catatan pengujian tidak bisa dibaca: {message}") from exc
    except (OSError, ValueError, RecursionError) as exc:
        # ValueError mencakup berkas yang bukan UTF-8 dan angka JSON yang terlalu panjang.
        raise StrategyViewError(f"Catatan pengujian tidak bisa dibaca ({type(exc).__name__}).") from exc
    check_records(records)
    return records


def check_records(records: Iterable[Mapping[str, Any]]) -> None:
    """Tolak catatan yang hitungannya tidak sah."""
    for position, record in enumerate(records, start=1):
        count = record.get("n_tests") if isinstance(record, Mapping) else None  # bukan catatan = tidak sah
        if isinstance(count, bool) or not isinstance(count, int) or not 0 <= count <= MAX_COUNT:
            raise StrategyViewError(
                f"Catatan pengujian ke-{position} punya n_tests yang bukan bilangan bulat tidak negatif yang wajar; "
                "jumlah pengujian tidak bisa dipercaya."
            )


def _span_in_holdout(start_text: Any, end_text: Any) -> bool:
    """True bila rentang `[start, end)` JELAS bersinggungan dengan holdout proyek. Satu ujung saja juga dicek."""
    start, end = _utc_moment(start_text), _utc_moment(end_text)
    start_ms = None if start is None else int(start.timestamp() * 1000)
    end_ms = None if end is None else int(end.timestamp() * 1000)
    if start_ms is not None and end_ms is not None:
        return PROJECT_HOLDOUT.overlaps(start_ms, end_ms)
    if start_ms is not None:
        return PROJECT_HOLDOUT.start_ms <= start_ms < PROJECT_HOLDOUT.end_ms
    if end_ms is not None:
        return PROJECT_HOLDOUT.start_ms < end_ms <= PROJECT_HOLDOUT.end_ms
    return False


def _in_holdout(record: Mapping[str, Any]) -> bool:
    """True bila tanggal di catatan JELAS bersinggungan dengan holdout proyek, apa pun tandanya.

    Yang diperiksa: rentang data catatan dan, untuk walk-forward, rentang latih dan uji tiap lipatan. Tanggal
    yang hilang atau rusak tidak dianggap menyentuh (catatan boleh tidak lengkap); yang menentukan saat itu
    adalah tanda `touches_holdout`.
    """
    if _span_in_holdout(record.get("data_start"), record.get("data_end")):
        return True
    folds = record.get("folds")
    for fold in folds if isinstance(folds, list) else []:
        if not isinstance(fold, Mapping):
            continue
        train, start, end = fold.get("train_start"), fold.get("test_start"), fold.get("test_end")
        if _span_in_holdout(train, end) or _span_in_holdout(start, end) or _span_in_holdout(train, start):
            return True
    return False


def _is_result(record: Mapping[str, Any]) -> bool:
    """Satu-satunya penentu apakah angka sebuah catatan boleh sampai ke layar."""
    return record.get("kind") in RESULT_KINDS and record.get("touches_holdout") is False and not _in_holdout(record)


def build_catalog(
    specs: Mapping[str, StrategySpec] | None = None, records: Iterable[Mapping[str, Any]] | None = None
) -> Row:
    """Susun katalog: satu entri per strategi terdaftar, urut nama.

    Args:
        specs: Daftar strategi. None = `STRATEGY_REGISTRY` (daftar kosong berarti memang tidak ada strategi).
        records: Catatan tracker (urut tulis). None = baca `research/test_tracker.jsonl` (daftar kosong berarti
            tracker kosong).

    Returns:
        `{"total_tests", "n_records", "families", "entries"}`. Tiap entri memuat `name`, `description`, `note`,
        `defaults`, `n_tests` (semua catatan atas nama strategi itu), `n_results` (catatan hasil historis yang
        boleh ditampilkan), `n_hidden` (catatan hasil yang menyentuh holdout atau tanpa tanda), `record`
        (catatan hasil terakhir atau None), dan `history` (semua catatannya, tanpa angka hasil).
    """
    registry = STRATEGY_REGISTRY if specs is None else specs
    if records is None:
        rows = read_records()
    else:
        given = list(records)
        check_records(given)  # juga menolak isi yang bukan catatan, sebelum disalin
        rows = [dict(record) for record in given]
    families: dict[str, int] = {}
    for record in rows:
        family = _text(record.get("family"))
        families[family] = families.get(family, 0) + int(record["n_tests"])
    entries: list[Row] = []
    for name in sorted(registry):
        spec = registry[name]
        own = [record for record in rows if record.get("strategy") == name]
        results = [record for record in own if _is_result(record)]
        hidden = [record for record in own if record.get("kind") in RESULT_KINDS and not _is_result(record)]
        entries.append(
            {
                "name": name,
                "description": spec.description,
                "note": spec.note,
                "defaults": dict(spec.defaults),
                "n_tests": sum(int(record["n_tests"]) for record in own),
                "n_results": len(results),
                "n_hidden": len(hidden),
                "record": results[-1] if results else None,
                "history": [_history_row(record) for record in own],
            }
        )
    return {
        "total_tests": sum(int(record["n_tests"]) for record in rows),
        "n_records": len(rows),
        "families": [{"family": family, "tests": count} for family, count in sorted(families.items())],
        "entries": entries,
    }


def _history_row(record: Mapping[str, Any]) -> Text:
    """Satu baris riwayat. Hanya identitas catatan; angka hasil tidak ikut."""
    kind = record.get("kind")
    if kind in RESULT_KINDS:
        if _is_result(record):
            use = "Hasil historis"
        else:
            use = "Tidak ditampilkan (menyentuh holdout atau tanpa tanda holdout)"
    elif kind == KIND_REPLAY:
        use = "Replay engine live; dipisah dari hasil historis"
    elif kind == KIND_PAPER:
        use = "Catatan mulai sesi; hasilnya ada di halaman Execution"
    elif kind == KIND_PARITY:
        use = "Pemeriksaan mesin, bukan pengujian strategi"
    else:
        use = "Bukan hasil historis strategi"
    return {
        "id": _text(record.get("id")),
        "recorded": wita_stamp(record.get("recorded_at")),
        "kind": kind_text(kind),
        "family": _text(record.get("family")),
        "n_tests": whole(record.get("n_tests")),
        "use": use,
    }


def names(catalog: Mapping[str, Any]) -> list[str]:
    return [str(entry["name"]) for entry in catalog.get("entries", [])]


def _entry(catalog: Mapping[str, Any], name: str) -> Row | None:
    for entry in catalog.get("entries", []):
        if entry["name"] == name:
            return dict(entry)
    return None


def _metric(record: Mapping[str, Any] | None, key: str) -> Any:
    if record is None:
        return None
    metrics = record.get("metrics")
    return metrics.get(key) if isinstance(metrics, Mapping) else None


def opacities(values: list[float | None]) -> list[str]:
    """Kecerahan teks persentase: nilai tertinggi 1.0, terendah `MIN_OPACITY`, kosong 1.0.

    Hanya satu warna yang dipakai, supaya angka tidak terbaca sebagai "merah = minus".
    """
    known = [value for value in values if value is not None]
    low, high = (min(known), max(known)) if known else (0.0, 0.0)
    out: list[str] = []
    for value in values:
        if value is None or high == low:
            out.append("1")
        else:
            out.append(f"{MIN_OPACITY + (1.0 - MIN_OPACITY) * (value - low) / (high - low):.2f}")
    return out


# ---------------------------------------------------------------------- skor komposit
def _unit(value: float) -> float:
    return min(1.0, max(0.0, value))


def score_parts(record: Mapping[str, Any] | None) -> dict[str, float] | None:
    """Bagian-bagian skor komposit (masing-masing 0 sampai 1), atau `None` bila ada bahan yang tidak tercatat.

    Tidak ada skor sebagian: satu bahan kosong membuat seluruh skor kosong, supaya strategi yang catatannya
    tidak lengkap tidak tampak lebih baik atau lebih buruk dari yang sebenarnya.

    - `sharpe`: Sharpe tahunan dibagi `SHARPE_FULL`.
    - `calmar`: hasil bersih disetahunkan dibagi drawdown terdalam, lalu dibagi `CALMAR_FULL`.
    - `stability`: bagian periode kalender yang hasilnya positif.
    - `profit_factor`: (profit factor - 1) dibagi (`PROFIT_FACTOR_FULL` - 1).
    - `significance`: 1 dikurangi p terkoreksi keluarga.

    Semua dipotong ke 0 sampai 1, jadi strategi yang rugi mendapat nol di bagian itu, bukan nilai negatif.

    Catatan yang bukan hasil uji, yang menyentuh holdout, atau yang tanpa tanda holdout tidak pernah diberi
    skor, juga bila fungsi ini dipanggil langsung. p terkoreksi di luar 0 sampai 1 berarti catatannya rusak.
    """
    if record is None or not _is_result(record):
        return None
    sharpe = number(_metric(record, "sharpe_annual"))
    net = number(_metric(record, "net_return_pct"))
    drawdown = number(_metric(record, "max_drawdown_pct"))
    days = number(_metric(record, "n_days"))
    factor = number(_metric(record, "profit_factor"))
    p_adjusted = number(_metric(record, "p_adjusted"))
    stability = record.get("stability")
    periods = number(stability.get("n_periods")) if isinstance(stability, Mapping) else None
    positive = number(stability.get("n_positive")) if isinstance(stability, Mapping) else None
    if sharpe is None or net is None or drawdown is None or days is None:
        return None
    if factor is None or p_adjusted is None or periods is None or positive is None:
        return None
    if days <= 0 or periods <= 0 or drawdown < 0 or net <= -100.0 or not 0 <= positive <= periods:
        return None
    if not 0.0 <= p_adjusted <= 1.0:
        return None
    try:
        yearly = ((1.0 + net / 100.0) ** (365.0 / days) - 1.0) * 100.0
    except OverflowError:
        return None
    if drawdown > 0:
        calmar = yearly / drawdown
    else:
        calmar = CALMAR_FULL if yearly > 0 else 0.0
    return {
        "sharpe": _unit(sharpe / SHARPE_FULL),
        "calmar": _unit(calmar / CALMAR_FULL),
        "stability": _unit(positive / periods),
        "profit_factor": _unit((factor - 1.0) / (PROFIT_FACTOR_FULL - 1.0)),
        "significance": _unit(1.0 - p_adjusted),
    }


def composite_score(record: Mapping[str, Any] | None) -> float | None:
    """Skor komposit 0 sampai 100: jumlah bagian dikali bobotnya (`SCORE_PARTS`). `None` bila tidak lengkap.

    Strategi yang hasil bersihnya nol atau minus setelah biaya mendapat skor 0, berapa pun nilai bagiannya.
    Tanpa aturan ini strategi yang rugi masih bisa mengumpulkan angka dari beberapa periode yang kebetulan
    positif, lalu berada di atas strategi yang ruginya lebih kecil.

    Untuk walk-forward, jumlah itu dikali bagian jendela uji yang berdagang (`fold_coverage`). Strategi yang
    diam di sebagian besar jendela tidak boleh menang peringkat hanya karena jarang memegang posisi.
    """
    parts = score_parts(record)
    if parts is None:
        return None
    net = number(_metric(record, "net_return_pct"))
    if net is None or net <= 0:
        return 0.0
    base = float(sum(weight * parts[key] for key, weight, _ in SCORE_PARTS))
    coverage = fold_coverage(record)
    return base if coverage is None else base * coverage


def score_text(record: Mapping[str, Any] | None) -> str:
    """Rincian skor untuk layar: nilai tiap bagian dan batas atasnya."""
    parts = score_parts(record)
    if parts is None:
        return EMPTY
    if composite_score(record) == 0.0 and (number(_metric(record, "net_return_pct")) or 0.0) <= 0:
        return LOSS_SCORE
    text = "; ".join(f"{label} {num(weight * parts[key], 1)} dari {weight}" for key, weight, label in SCORE_PARTS)
    counts = _fold_counts(record)
    if counts is not None and counts[0] < counts[1]:
        text += "; " + COVERAGE_SCORE.format(traded=counts[0], total=counts[1])
    return text


def pbo_text(record: Mapping[str, Any] | None) -> str:
    """PBO yang tersimpan di catatan walk-forward, untuk Detail. "-" bila catatan tidak menyimpannya.

    Catatan sebelum 30 Des 2026 sore tidak menyimpan return semua kombinasi grid, jadi PBO-nya kosong, bukan nol.
    """
    stored = record.get("pbo") if record is not None else None
    if not isinstance(stored, Mapping):
        return EMPTY
    value = number(stored.get("value"))
    if value is None:
        reason = stored.get("reason")
        return f"Tidak bisa dihitung: {reason}" if isinstance(reason, str) and reason else EMPTY
    if not 0.0 <= value <= 1.0:
        return EMPTY
    return (
        f"{num(value, 2)} dari {whole(stored.get('n_splits'))} pembagian "
        f"({whole(stored.get('n_configs'))} kombinasi, {whole(stored.get('n_days_used'))} hari uji)"
    )


def _trade_count(record: Mapping[str, Any] | None) -> int | None:
    """Jumlah trade yang sah untuk layar: bilangan bulat yang juga tampil di kolom Trade. Selain itu `None`."""
    value = record.get("n_trades") if record is not None else None
    return value if whole(value) != EMPTY else None


def few_trades(record: Mapping[str, Any] | None) -> bool:
    """True bila jumlah trade tercatat dan kurang dari `MIN_RANK_TRADES`."""
    trades = _trade_count(record)
    return trades is not None and trades < MIN_RANK_TRADES


def _fold_counts(record: Mapping[str, Any] | None) -> tuple[int, int] | None:
    """(jendela uji yang berdagang, jumlah jendela uji), atau `None` bila bukan walk-forward atau tidak terbaca."""
    folds = record.get("folds") if record is not None else None
    if not isinstance(folds, list) or not folds:
        return None
    counts: list[int] = []
    for fold in folds:
        count = fold.get("test_trades") if isinstance(fold, Mapping) else None
        if isinstance(count, bool) or not isinstance(count, int):
            return None
        counts.append(count)
    return sum(1 for count in counts if count > 0), len(counts)


def fold_coverage(record: Mapping[str, Any] | None) -> float | None:
    """Bagian jendela uji yang berdagang (0 sampai 1). `None` bila bukan walk-forward atau lipatannya tidak terbaca.

    Dipakai sebagai pengali skor komposit. Catatan tanpa daftar lipatan (backtest tunggal) tidak dikali apa pun.
    """
    counts = _fold_counts(record)
    return None if counts is None else counts[0] / counts[1]


def idle_folds(record: Mapping[str, Any] | None) -> tuple[int, int] | None:
    """(jendela uji yang berdagang, jumlah jendela uji) bila lebih dari separuh jendela tidak berdagang.

    Walk-forward bisa melewati jendela uji bila jendela latihnya tidak punya cukup trade. Hasil gabungannya lalu
    hanya mewakili sebagian kecil rentang, dan drawdown yang kecil bisa berasal dari tidak adanya posisi.
    `None` bila catatan bukan walk-forward, daftar lipatannya tidak terbaca, atau separuh lebih berdagang.
    """
    counts = _fold_counts(record)
    return counts if counts is not None and counts[0] * 2 < counts[1] else None


def record_warning(record: Mapping[str, Any] | None) -> str:
    """Peringatan untuk baris Daftar dan Detail.

    Kurang dari `MIN_RANK_TRADES` trade hanya peringatan (peringkat dan skor tidak diubah). Jendela uji yang
    kosong selain diperingatkan di sini juga sudah menurunkan skor lewat `composite_score`.
    """
    notes = [FEW_TRADES] if few_trades(record) else []
    idle = idle_folds(record)
    if idle is not None:
        notes.append(IDLE_FOLDS.format(traded=idle[0], total=idle[1]))
    return "; ".join(notes)


def _ranked(entries: list[Any]) -> list[tuple[Any, float | None, int | None]]:
    """Urutan Daftar: berperingkat dulu (skor tertinggi di atas, seri urut nama), sisanya urut nama.

    Nomor peringkat untuk tiap strategi yang punya skor dan jumlah trade yang sah. Kurang dari
    `MIN_RANK_TRADES` trade tidak menghapus nomornya; peringatannya ditampilkan di samping (`few_trades`).
    """
    scored: list[tuple[Any, float]] = []
    rest: list[tuple[Any, float | None]] = []
    for entry in entries:
        record = entry["record"]
        score = composite_score(record)
        trades = _trade_count(record)
        if score is not None and trades is not None:
            scored.append((entry, score))
        else:
            rest.append((entry, score))
    scored.sort(key=lambda pair: (-pair[1], str(pair[0]["name"])))
    rest.sort(key=lambda pair: str(pair[0]["name"]))
    out: list[tuple[Any, float | None, int | None]] = [
        (entry, score, place) for place, (entry, score) in enumerate(scored, start=1)
    ]
    out.extend((entry, score, None) for entry, score in rest)
    return out


# ---------------------------------------------------------------------- daftar
def summary_fields(catalog: Mapping[str, Any]) -> Text:
    """Angka ringkas di atas daftar."""
    entries = catalog.get("entries", [])
    with_result = sum(1 for entry in entries if entry["record"] is not None)
    families = catalog.get("families", [])
    return {
        "strategies": whole(len(entries)),
        "with_result": whole(with_result),
        "total_tests": whole(catalog.get("total_tests")),
        "n_records": whole(catalog.get("n_records")),
        "families": "; ".join(f"{row['family']} {whole(row['tests'])}" for row in families) if families else EMPTY,
    }


def list_rows(catalog: Mapping[str, Any]) -> list[Text]:
    """Baris tabel Daftar: satu baris per strategi terdaftar, urut peringkat skor komposit.

    Strategi tanpa nomor peringkat (belum ada hasil, catatan tidak lengkap, atau kurang dari
    `MIN_RANK_TRADES` trade) berada di bawah, urut nama.
    """
    ranked = _ranked(list(catalog.get("entries", [])))
    shades = opacities([number(_metric(entry["record"], "net_return_pct")) for entry, _, _ in ranked])
    rows: list[Text] = []
    for (entry, score, place), shade in zip(ranked, shades, strict=True):
        record = entry["record"]
        if record is None:
            evidence = verdict = NO_RESULT
            trades = cost = net = drawdown = period = EMPTY
        else:
            evidence = f"{_text(record.get('id'))} · {kind_text(record.get('kind'))}"
            verdict = _text(record.get("verdict"))
            trades = whole(record.get("n_trades"))
            cost = num(record.get("total_cost"))
            net = percent(_metric(record, "net_return_pct"), signed=True)
            drawdown = percent(_metric(record, "max_drawdown_pct"))
            period = period_text(record)
        rows.append(
            {
                "rank": whole(place),
                "name": str(entry["name"]),
                "score": num(score, 1),
                "warning": record_warning(record),
                "verdict": verdict,
                "n_tests": whole(entry["n_tests"]),
                "evidence": evidence,
                "trades": trades,
                "cost": cost,
                "net": net,
                "net_opacity": shade,
                "drawdown": drawdown,
                "period": period,
            }
        )
    return rows


# ---------------------------------------------------------------------- detail
def _result_fields(record: Mapping[str, Any] | None) -> Text:
    """Isi bagian hasil. Tanpa catatan: semua "-" dan putusan `NO_RESULT`."""
    if record is None:
        keys = (
            "id kind recorded family hypothesis params params_label symbol timeframe period equity costs risk "
            "trades total_cost net net_pnl gross_pnl drawdown win_rate profit_factor mean_r sharpe kill_switch "
            "p_value family_tests p_adjusted all_tests p_adjusted_all stability walk score score_parts pbo"
        ).split()
        out = dict.fromkeys(keys, EMPTY)
        out["verdict"] = NO_RESULT
        out["params_label"] = "Parameter"
        out["warning"] = ""
        return out
    walk = record.get("kind") == KIND_WALK_FORWARD
    stability = record.get("stability")
    stable = EMPTY
    if isinstance(stability, Mapping) and isinstance(stability.get("n_periods"), int):
        stable = f"{whole(stability.get('n_positive'))} dari {whole(stability.get('n_periods'))} periode positif"
    walked = EMPTY
    if walk:
        walked = (
            f"{whole(record.get('n_configs'))} konfigurasi, {whole(record.get('n_folds'))} lipatan, "
            f"{whole(record.get('n_train_runs'))} pelatihan; sasaran {_text(record.get('objective'))}; "
            f"minimal {whole(record.get('min_train_trades'))} trade pelatihan"
        )
    return {
        "id": _text(record.get("id")),
        "kind": kind_text(record.get("kind")),
        "recorded": wita_stamp(record.get("recorded_at")),
        "family": _text(record.get("family")),
        "hypothesis": _text(record.get("hypothesis")),
        "params": params_text(record.get("params")),
        "params_label": "Grid yang dicoba" if walk else "Parameter saat diuji",
        "symbol": market_text(record),
        "timeframe": timeframe_text(record),
        "period": period_text(record),
        "equity": num(record.get("initial_equity")),
        "costs": costs_text(record),
        "risk": risk_text(record.get("risk")),
        "trades": whole(record.get("n_trades")),
        "total_cost": num(record.get("total_cost")),
        "net": percent(_metric(record, "net_return_pct"), signed=True),
        "net_pnl": num(_metric(record, "net_pnl"), signed=True),
        "gross_pnl": num(_metric(record, "gross_pnl"), signed=True),
        "drawdown": percent(_metric(record, "max_drawdown_pct")),
        "win_rate": percent(_metric(record, "win_rate_pct")),
        "profit_factor": num(_metric(record, "profit_factor")),
        "mean_r": num(_metric(record, "mean_r"), signed=True),
        "sharpe": num(_metric(record, "sharpe_annual"), signed=True),
        "kill_switch": _flag(_metric(record, "kill_switch")),
        "p_value": num(record.get("p_value"), 4),
        "family_tests": whole(_metric(record, "family_tests")),
        "p_adjusted": num(_metric(record, "p_adjusted"), 4),
        "all_tests": whole(_metric(record, "all_tests")),
        "p_adjusted_all": num(_metric(record, "p_adjusted_all"), 4),
        "stability": stable,
        "walk": walked,
        "score": num(composite_score(record), 1),
        "score_parts": score_text(record),
        "pbo": pbo_text(record),
        "warning": record_warning(record),
        "verdict": _text(record.get("verdict")),
    }


def checklist_rows(record: Mapping[str, Any] | None) -> list[Text]:
    """Butir checklist yang TERSIMPAN di catatan. Tidak ada status yang ditentukan di sini."""
    checklist = record.get("checklist") if record is not None else None
    items = checklist.get("items") if isinstance(checklist, Mapping) else None
    if not isinstance(items, list):
        return []
    rows: list[Text] = []
    for item in items:
        if isinstance(item, Mapping):
            rows.append(
                {
                    "name": _text(item.get("name")),
                    "status": _text(item.get("status")),
                    "detail": _text(item.get("detail")),
                }
            )
    return rows


def fold_rows(record: Mapping[str, Any] | None) -> list[Text]:
    """Baris per lipatan walk-forward: parameter terpilih di data latih dan hasilnya di data uji."""
    folds = record.get("folds") if record is not None else None
    if not isinstance(folds, list):
        return []
    known = [fold for fold in folds if isinstance(fold, Mapping)]
    shades = opacities([number(fold.get("test_net_return_pct")) for fold in known])
    rows: list[Text] = []
    for fold, shade in zip(known, shades, strict=True):
        number_ = fold.get("fold")
        start, end = wita_text(fold.get("test_start")), wita_text(fold.get("test_end"))
        rows.append(
            {
                "fold": EMPTY if isinstance(number_, bool) or not isinstance(number_, int) else str(number_ + 1),
                "test": EMPTY if start == EMPTY and end == EMPTY else f"{start} sampai sebelum {end}",
                "params": params_text(fold.get("params")),
                "train_score": num(fold.get("train_score")),
                "trades": whole(fold.get("test_trades")),
                "net": percent(fold.get("test_net_return_pct"), signed=True),
                "net_opacity": shade,
                "drawdown": percent(fold.get("test_max_drawdown_pct")),
                "kill_switch": _flag(fold.get("test_kill_switch")),
            }
        )
    return rows


def record_view(record: Mapping[str, Any] | None) -> Row:
    """Isi hasil SATU catatan, untuk halaman Backtesting & Optimization.

    Sama dengan bagian hasil di sub-tab Detail, tetapi untuk catatan yang ditunjuk, bukan catatan wakil strategi.
    Catatan yang menyentuh holdout (atau tanpa tanda holdout) tidak ditampilkan: `has_result` False.
    """
    shown = record if record is not None and _is_result(record) else None
    return {
        "has_result": shown is not None,
        "result": _result_fields(shown),
        "checklist": checklist_rows(shown),
        "folds": fold_rows(shown),
    }


def run_rows(records: Iterable[Mapping[str, Any]], limit: int = 30) -> list[Text]:
    """Riwayat backtest dan walk-forward, terbaru di atas. Hasil catatan holdout tidak ikut ditulis."""
    rows: list[Text] = []
    for record in records:
        if record.get("kind") not in RESULT_KINDS:
            continue
        shown = _is_result(record)
        rows.append(
            {
                "id": _text(record.get("id")),
                "recorded": wita_stamp(record.get("recorded_at")),
                "kind": kind_text(record.get("kind")),
                "strategy": _text(record.get("strategy")),
                "timeframe": timeframe_text(record),
                "trades": whole(record.get("n_trades")) if shown else EMPTY,
                "net": percent(_metric(record, "net_return_pct"), signed=True) if shown else EMPTY,
                "total_cost": num(record.get("total_cost")) if shown else EMPTY,
                "verdict": _text(record.get("verdict")) if shown else "Tidak ditampilkan (holdout)",
                "shown": "1" if shown else "0",
            }
        )
    rows.reverse()
    return rows[: max(0, limit)]


def detail(catalog: Mapping[str, Any], name: str) -> Row:
    """Isi sub-tab Detail untuk satu strategi. Nama yang tidak terdaftar menghasilkan `found = False`."""
    entry = _entry(catalog, name)
    if entry is None:
        return {
            "found": False,
            "has_result": False,
            "about": {},
            "result": _result_fields(None),
            "checklist": [],
            "folds": [],
            "history": [],
        }
    record = entry["record"]
    hidden = int(entry["n_hidden"])
    others = len(entry["history"]) - int(entry["n_results"]) - hidden
    counts = (
        f"{whole(entry['n_tests'])} pengujian tercatat atas nama strategi ini; {whole(entry['n_results'])} "
        f"catatan hasil historis, {whole(others)} catatan lain (bukan hasil historis)"
    )
    if hidden:
        counts += f", {whole(hidden)} catatan tidak ditampilkan (menyentuh holdout atau tanpa tanda holdout)"
    return {
        "found": True,
        "has_result": record is not None,
        "about": {
            "name": str(entry["name"]),
            "description": _text(entry["description"]),
            "note": _text(entry["note"]),
            "defaults": params_text(entry["defaults"]),
            "counts": counts,
        },
        "result": _result_fields(record),
        "checklist": checklist_rows(record),
        "folds": fold_rows(record),
        "history": list(entry["history"]),
    }


# ---------------------------------------------------------------------- bandingkan
_COMPARE = (
    ("Putusan checklist", "verdict"),
    ("Bukti", "evidence"),
    ("Metode", "kind"),
    ("Rentang data", "period"),
    ("Simbol dan pasar", "symbol"),
    ("Timeframe", "timeframe"),
    ("Modal awal (USDT)", "equity"),
    ("Asumsi biaya", "costs"),
    ("Aturan risiko", "risk"),
    ("Jumlah trade", "trades"),
    ("Total biaya (USDT)", "total_cost"),
    ("Hasil bersih", "net"),
    ("Drawdown terdalam", "drawdown"),
    ("Trade untung", "win_rate"),
    ("Profit factor", "profit_factor"),
    ("Rata-rata R per trade", "mean_r"),
    ("Kill switch terpicu", "kill_switch"),
    ("p sebelum koreksi", "p_value"),
    ("Pengujian sekeluarga saat diuji", "family_tests"),
    ("p terkoreksi", "p_adjusted"),
)


# Kondisi uji: bila berbeda atau tidak diketahui, angka kedua strategi tidak sebanding.
# Tiap pembaca mengembalikan nilai yang sudah diperiksa dengan aturan yang sama dengan teks di layar; isian
# yang di layar tampil "-" dihitung tidak diketahui, bukan "sama".
def _known(text: str) -> str | None:
    return None if text == EMPTY else text


def _risk_condition(record: Mapping[str, Any]) -> Any:
    risk = record.get("risk")
    if not isinstance(risk, Mapping) or risk_text(risk) == EMPTY:
        return None
    known: dict[str, float | None] = {}
    for key in RISK_LABEL:
        if key not in risk:
            continue
        value = number(risk[key])
        # Isian yang di layar tertulis "tidak diketahui" membuat seluruh aturan tidak bisa dibandingkan. Hanya
        # batas per simbol yang boleh kosong.
        if value is None and not (key == "max_symbol_leverage" and risk[key] is None):
            return None
        known[key] = value
    return known


def _funding_condition(record: Mapping[str, Any]) -> Any:
    """Tarif lama tetap sebanding, tetapi riwayat harus merujuk deret kejadian yang sama."""
    mode = record.get("funding_mode")
    if mode == "historical":
        return mode, record.get("funding_events_sha256") or None
    if mode == "none":
        return 0.0
    return number(record.get("funding_rate_8h")) if mode in (None, "fixed") else None


_CONDITIONS = (
    ("metode pengujian", lambda record: record.get("kind") if record.get("kind") in RESULT_KINDS else None),
    (
        "rentang data",
        lambda record: (_known(wita_text(record.get("data_start"))), _known(wita_text(record.get("data_end")))),
    ),
    ("simbol atau pasar", lambda record: (_known(_text(record.get("symbol"))), _known(_text(record.get("market"))))),
    ("timeframe", lambda record: _known(timeframe_text(record))),
    ("modal awal", lambda record: number(record.get("initial_equity"))),
    ("aturan risiko", _risk_condition),
    (
        "tarif biaya",
        lambda record: (
            number(record.get("fee_rate")),
            number(record.get("slippage_rate")),
            _funding_condition(record),
        ),
    ),
)


def _missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, tuple):
        return any(_missing(item) for item in value)
    return isinstance(value, Mapping) and not value


def compare(catalog: Mapping[str, Any], left: str, right: str) -> Row:
    """Dua strategi berdampingan pada baris yang sama. Tidak ada selisih, peringkat, atau pemenang.

    Returns:
        `{"ok", "error", "left", "right", "rows", "warnings"}`. `warnings` memuat kondisi uji yang berbeda atau
        tidak diketahui; selama daftar itu tidak kosong, angka kedua kolom tidak boleh dibaca sebagai adu
        kinerja.
    """
    first, second = _entry(catalog, left), _entry(catalog, right)
    if first is None or second is None:
        return {
            "ok": False,
            "error": "Pilih dua strategi yang terdaftar.",
            "left": left,
            "right": right,
            "rows": [],
            "warnings": [],
        }
    if left == right:
        return {
            "ok": False,
            "error": "Pilih dua strategi yang berbeda.",
            "left": left,
            "right": right,
            "rows": [],
            "warnings": [],
        }
    records = (first["record"], second["record"])
    fields = [_result_fields(record) for record in records]
    for record, field in zip(records, fields, strict=True):
        field["evidence"] = NO_RESULT if record is None else f"{field['id']} · {field['kind']}"
    nets = opacities([number(_metric(record, "net_return_pct")) for record in records])
    rows: list[Text] = []
    for label, key in _COMPARE:
        shade = nets if key == "net" else ["1", "1"]
        rows.append(
            {
                "label": label,
                "left": fields[0][key],
                "right": fields[1][key],
                "left_opacity": shade[0],
                "right_opacity": shade[1],
            }
        )
    warnings: list[str] = []
    for record, entry in zip(records, (first, second), strict=True):
        if record is None:
            warnings.append(f"{entry['name']}: belum ada hasil historis, jadi tidak ada yang bisa dibandingkan.")
    if records[0] is not None and records[1] is not None:
        for label, read in _CONDITIONS:
            one, two = read(records[0]), read(records[1])
            if _missing(one) or _missing(two):
                warnings.append(f"Kondisi uji tidak lengkap: {label} {UNKNOWN} pada salah satu catatan.")
            elif one != two:
                warnings.append(f"Kondisi uji berbeda: {label}.")
    return {"ok": True, "error": "", "left": left, "right": right, "rows": rows, "warnings": warnings}


__all__ = [
    "EMPTY",
    "KIND_LABEL",
    "MIN_OPACITY",
    "NO_RESULT",
    "RESULT_KINDS",
    "StrategyViewError",
    "build_catalog",
    "check_records",
    "checklist_rows",
    "compare",
    "detail",
    "fold_rows",
    "list_rows",
    "names",
    "opacities",
    "read_records",
    "summary_fields",
]
