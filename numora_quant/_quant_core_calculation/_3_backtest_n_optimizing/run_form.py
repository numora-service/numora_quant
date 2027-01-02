"""Isian halaman Backtesting & Optimization: periksa, susun perintah, jalankan, dan baca hasilnya.

Halaman tidak punya mesin sendiri. Isian diubah menjadi argumen `cli.main` (perintah yang sama dengan
`python scripts/run_backtest.py`), jadi angka di layar sama dengan angka di terminal dan setiap pengujian tetap
dicatat ke test tracker. Tidak ada jalan untuk menjalankan tanpa mencatat.

Yang sengaja TIDAK bisa dilakukan dari sini:

- membuka holdout (`--open-holdout`). Rentang yang menyentuh holdout ditolak sebelum satu candle pun dibaca;
- mengarsip ulang catatan lama (`--rearchive`);
- mengirim order. Modul ini hanya membaca candle tersimpan.

`preview` tidak membaca candle dan tidak menulis apa pun; ia hanya memeriksa isian. `run` menjalankan pengujian.
"""

from __future__ import annotations

import math
import shlex
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from .._1_data_n_research.io import coin_store
from .._2_strategy.risk import RiskConfig
from .._2_strategy.strategies import STRATEGY_REGISTRY
from . import cli
from . import strategy_view as stv
from .bars import DAY_MS
from .holdout import PROJECT_HOLDOUT
from .tracker import KIND_BACKTEST, KIND_WALK_FORWARD, TestTracker, TrackerError
from .walkforward import OBJECTIVES, make_folds

Text = dict[str, str]

MODE_BACKTEST = "backtest"
MODE_OPTIMIZE = "optimize"
MODES = (MODE_BACKTEST, MODE_OPTIMIZE)
MARKETS = ("futures", "spot")
FUNDING_MODES = ("historical", "fixed", "none")
FUNDING_LABEL = {
    "historical": "Riwayat Binance (tarif sebenarnya)",
    "fixed": "Tarif tetap per 8 jam",
    "none": "Tidak dihitung",
}
OBJECTIVE_LABEL = {
    "net_return_pct": "Hasil bersih (%)",
    "mean_r": "Rata-rata R per trade",
    "t_stat": "Nilai t return per trade",
    "sharpe_daily": "Sharpe harian",
}
MIN_HYPOTHESIS = 15  # huruf; hipotesis satu kata tidak bisa dipakai untuk menilai hasilnya
MAX_MINUTES = 10_080  # satu minggu
MANY_COMBOS = 200  # di atas ini halaman mengingatkan bahwa pengujian akan lama
MAX_COMBOS = 5_000
BUSY = "Masih ada pengujian lain yang berjalan. Tunggu sampai selesai."

_RUN_LOCK = threading.Lock()


class FormError(ValueError):
    """Isian salah. Pesannya untuk layar."""


@dataclass(frozen=True)
class Plan:
    """Isian yang sudah diperiksa.

    Args:
        mode: `backtest` atau `optimize` (walk-forward).
        argv: Argumen `cli.main`.
        rows: Ringkasan untuk layar: `label` dan `value`.
        warnings: Hal yang perlu diketahui sebelum menekan tombol.
    """

    mode: str
    argv: tuple[str, ...]
    rows: tuple[Text, ...] = ()
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def command(self) -> str:
        """Perintah terminal yang setara, untuk disalin."""
        return "python scripts/run_backtest.py " + shlex.join(self.argv)


# ---------------------------------------------------------------------- pilihan
def strategy_names() -> list[str]:
    return sorted(STRATEGY_REGISTRY)


def strategy_about(name: str) -> Text:
    """Penjelasan dan batasan strategi. Nama tak dikenal = teks kosong."""
    spec = STRATEGY_REGISTRY.get(name)
    if spec is None:
        return {"description": "", "note": ""}
    return {"description": spec.description, "note": spec.note}


def _kind(value: Any) -> str:
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    return "text"


_KIND_HINT = {
    "bool": "true atau false",
    "int": "bilangan bulat",
    "float": "angka, boleh pecahan",
    "text": "teks",
}


def _show(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def param_rows(name: str) -> list[Text]:
    """Parameter strategi dengan nilai bawaannya. `value` dan `grid` kosong = belum diisi pemilik."""
    spec = STRATEGY_REGISTRY.get(name)
    if spec is None:
        return []
    rows: list[Text] = []
    for key, default in spec.defaults.items():
        kind = _kind(default)
        rows.append({"name": str(key), "default": _show(default), "kind": kind, "hint": _KIND_HINT[kind]})
    return rows


def _last_safe_day() -> str:
    """Hari terakhir sebelum holdout, sebagai tanggal akhir bawaan."""
    day = datetime.fromtimestamp(PROJECT_HOLDOUT.start_ms / 1000, tz=UTC) - timedelta(days=1)
    return day.strftime("%Y-%m-%d")


def _stored_filters(records: Sequence[Mapping[str, Any]], symbol: str) -> Mapping[str, Any]:
    """Aturan ukuran order dari catatan pengujian terakhir yang menyimpannya. Angkanya tidak ditulis di kode."""
    for record in reversed(records):
        filters = record.get("filters")
        if isinstance(filters, Mapping) and filters.get("symbol") == symbol:
            return filters
    return {}


def _percent(fraction: float) -> str:
    return _show(round(fraction * 100, 6))


def default_form(records: Sequence[Mapping[str, Any]] = (), strategy: str = "") -> Text:
    """Isian awal. Aturan risiko dan biaya = bawaan `RiskConfig`; aturan bursa = catatan terakhir yang punya."""
    names = strategy_names()
    risk = RiskConfig()
    symbol = coin_store.active()
    filters, source = _stored_filters(records, symbol), "catatan pengujian terakhir"
    if not filters:
        filters, source = coin_store.filters(symbol), "aturan bursa dari pemilih coin"
    return {
        "strategy": strategy if strategy in names else (names[0] if names else ""),
        "hypothesis": "",
        "family": "",
        "symbol": symbol,
        "market": "futures",
        "tf": "60",
        "start": "2020-01-01",
        "end": _last_safe_day(),
        "equity": "10000",
        "max_hold_bars": "",
        "funding": "historical",
        "funding_pct": "",
        "risk_pct": _percent(risk.risk_per_trade),
        "daily_loss_pct": _percent(risk.daily_loss_limit),
        "max_dd_pct": _percent(risk.max_drawdown),
        "max_leverage": _show(risk.max_leverage),
        "fee_pct": _percent(risk.fee_rate),
        "slippage_pct": _percent(risk.slippage_rate),
        "tick": str(filters.get("tick_size") or ""),
        "step": str(filters.get("step_size") or ""),
        "min_qty": str(filters.get("min_qty") or ""),
        "min_notional": str(filters.get("min_notional") or ""),
        "filters_source": source if filters else "",
        "train_days": "365",
        "test_days": "90",
        "step_days": "",
        "anchored": "0",
        "objective": "net_return_pct",
        "min_train_trades": "30",
        "grid_returns": "1",
    }


# ---------------------------------------------------------------------- pemeriksaan
def _clean(form: Mapping[str, Any], key: str) -> str:
    return str(form.get(key, "") or "").strip()


def _whole(text: str, label: str, low: int, high: int) -> int:
    if not (text.isascii() and text.isdecimal() and len(text) <= 9) or not low <= int(text) <= high:
        raise FormError(f"{label} harus bilangan bulat dari {stv.whole(low)} sampai {stv.whole(high)}.")
    return int(text)


def _number(text: str, label: str, *, positive: bool = True) -> float:
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        raise FormError(f"{label} harus angka.") from None
    if not math.isfinite(value) or (positive and value <= 0) or value < 0:
        raise FormError(f"{label} harus angka {'di atas nol' if positive else 'nol atau lebih'}.")
    return value


def _decimal(text: str, label: str) -> str:
    try:
        value = Decimal(text.replace(",", "."))
    except InvalidOperation:
        raise FormError(f"{label} harus angka.") from None
    if not value.is_finite() or value <= 0:
        raise FormError(f"{label} harus angka di atas nol.")
    return format(value.normalize(), "f")


def _day(text: str, label: str) -> datetime:
    try:
        return datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError:
        raise FormError(f"{label} harus berbentuk TAHUN-BULAN-TANGGAL, mis. 2024-01-31.") from None


def _value(text: str, kind: str, label: str) -> str:
    """Satu nilai parameter, ditulis ulang supaya `cli.parse_value` membacanya dengan jenis yang benar."""
    text = text.strip()
    if kind == "bool":
        if text.lower() not in ("true", "false"):
            raise FormError(f"{label} harus true atau false.")
        return text.lower()
    if kind == "int":
        try:
            return str(int(text))
        except ValueError:
            raise FormError(f"{label} harus bilangan bulat.") from None
    if kind == "float":
        return _show(_number(text, label, positive=False))
    if not text or "," in text or "=" in text:
        raise FormError(f"{label} tidak boleh kosong atau memuat koma dan tanda sama dengan.")
    return text


def _params(name: str, params: Mapping[str, Any], grid: Mapping[str, Any], mode: str) -> tuple[Text, dict[str, list]]:
    """Nilai tetap dan nilai grid per parameter. Kosong = bawaan strategi (tidak dikirim)."""
    fixed: Text = {}
    tried: dict[str, list[str]] = {}
    for row in param_rows(name):
        key, kind = row["name"], row["kind"]
        text = str(params.get(key, "") or "").strip()
        values = str(grid.get(key, "") or "").strip() if mode == MODE_OPTIMIZE else ""
        if values:
            parts = [_value(part, kind, f"Nilai grid {key}") for part in values.split(",") if part.strip()]
            unique = list(dict.fromkeys(parts))
            if not unique:
                raise FormError(f"Nilai grid {key} kosong.")
            tried[key] = unique
        elif text:
            fixed[key] = _value(text, kind, f"Parameter {key}")
    unknown = sorted((set(params) | set(grid)) - {row["name"] for row in param_rows(name)})
    filled = [key for key in unknown if str(params.get(key, "") or grid.get(key, "") or "").strip()]
    if filled:
        raise FormError(f"Strategi {name} tidak punya parameter: {', '.join(filled)}.")
    return fixed, tried


def _combos(tried: Mapping[str, Sequence[str]]) -> int:
    return math.prod(len(values) for values in tried.values()) if tried else 0


def build_plan(
    form: Mapping[str, Any],
    params: Mapping[str, Any] | None = None,
    grid: Mapping[str, Any] | None = None,
    mode: str = MODE_BACKTEST,
) -> Plan:
    """Periksa isian dan susun argumen. Tidak membaca candle, tidak menulis apa pun.

    Raises:
        FormError: Ada isian yang salah; pesannya menyebut isian mana.
    """
    if mode not in MODES:
        raise FormError(f"Mode tidak dikenal: {mode!r}.")
    name = _clean(form, "strategy")
    if name not in STRATEGY_REGISTRY:
        raise FormError("Pilih strategi dulu.")
    hypothesis = " ".join(_clean(form, "hypothesis").split())
    if len(hypothesis) < MIN_HYPOTHESIS:
        raise FormError(
            "Hipotesis belum diisi. Tulis apa yang diharapkan dan kriteria lulusnya SEBELUM menguji "
            f"(minimal {MIN_HYPOTHESIS} huruf), mis. 'Breakout 60 menit menutup biaya; lulus bila checklist LAYAK'."
        )
    symbol = _clean(form, "symbol").upper()
    if not symbol.isalnum():
        raise FormError("Simbol harus huruf dan angka saja, mis. BTCUSDT.")
    market = _clean(form, "market")
    if market not in MARKETS:
        raise FormError("Pasar harus futures atau spot.")
    minutes = _whole(_clean(form, "tf"), "Timeframe (menit)", 1, MAX_MINUTES)
    start, end = _day(_clean(form, "start"), "Tanggal awal"), _day(_clean(form, "end"), "Tanggal akhir")
    if end < start:
        raise FormError("Tanggal akhir lebih awal dari tanggal awal.")
    start_ms, end_ms = int(start.timestamp() * 1000), int(end.timestamp() * 1000) + DAY_MS
    if PROJECT_HOLDOUT.overlaps(start_ms, end_ms):
        raise FormError(
            f"Rentang ini menyentuh holdout ({PROJECT_HOLDOUT.label}). Holdout hanya dibuka sekali di evaluasi "
            f"final dan tidak bisa dibuka dari halaman ini. Tanggal akhir paling jauh: {_last_safe_day()}."
        )
    equity = _number(_clean(form, "equity"), "Ekuitas awal")
    fixed, tried = _params(name, params or {}, grid or {}, mode)

    argv = ["--strategy", name, "--hypothesis", hypothesis]
    family = " ".join(_clean(form, "family").split())
    if family:
        argv += ["--family", family]
    argv += ["--symbol", symbol, "--market", market, "--tf", str(minutes)]
    argv += ["--start", start.strftime("%Y-%m-%d"), "--end", end.strftime("%Y-%m-%d"), "--equity", _show(equity)]
    for key, value in fixed.items():
        argv += ["--param", f"{key}={value}"]
    hold = _clean(form, "max_hold_bars")
    if hold:
        argv += ["--max-hold-bars", str(_whole(hold, "Batas lama posisi (candle)", 1, 1_000_000))]

    funding = _clean(form, "funding") or "none"
    if funding not in FUNDING_MODES:
        raise FormError("Pilihan funding tidak dikenal.")
    if funding == "historical" and market != "futures":
        raise FormError("Funding riwayat hanya ada untuk futures. Untuk spot pilih 'Tidak dihitung'.")
    argv += ["--funding", funding]
    if funding == "fixed":
        rate = _number(_clean(form, "funding_pct"), "Tarif funding tetap (%)")
        argv += ["--funding-pct", _show(rate)]

    risk_fields = (
        ("risk_pct", "--risk-pct", "Risiko per trade (%)"),
        ("daily_loss_pct", "--daily-loss-pct", "Batas rugi harian (%)"),
        ("max_dd_pct", "--max-dd-pct", "Batas drawdown (%)"),
        ("max_leverage", "--max-leverage", "Leverage paling tinggi"),
        ("fee_pct", "--fee-pct", "Biaya per sisi (%)"),
        ("slippage_pct", "--slippage-pct", "Slippage per sisi (%)"),
    )
    for key, flag, label in risk_fields:
        text = _clean(form, key)
        if text:
            # Biaya dan slippage boleh nol untuk eksperimen, tetapi checklist akan menggagalkannya.
            amount = _number(text, label, positive=key not in ("fee_pct", "slippage_pct"))
            argv += [flag, _show(amount)]

    rule_fields = (
        ("step", "--step", "Kelipatan jumlah"),
        ("min_qty", "--min-qty", "Jumlah paling kecil"),
        ("min_notional", "--min-notional", "Nilai order paling kecil"),
        ("tick", "--tick", "Kelipatan harga"),
    )
    missing = [label for key, _, label in rule_fields if not _clean(form, key)]
    if missing:
        raise FormError(
            f"Aturan ukuran order bursa belum lengkap: {', '.join(missing)}. Angkanya tidak ditulis tetap di kode "
            "karena bisa berubah; ambil dari `python scripts/risk_check.py` lalu isi di sub-tab Bursa."
        )
    for key, flag, label in rule_fields:
        argv += [flag, _decimal(_clean(form, key), label)]

    rows: list[Text] = [
        {"label": "Jenis", "value": "Walk-forward (optimasi)" if mode == MODE_OPTIMIZE else "Backtest"},
        {"label": "Strategi", "value": name},
        {"label": "Data", "value": f"{symbol} {market}, {minutes} menit"},
        {
            "label": "Rentang (UTC)",
            "value": f"{start:%Y-%m-%d} sampai {end:%Y-%m-%d} ({stv.whole((end - start).days + 1)} hari)",
        },
        {"label": "Funding", "value": FUNDING_LABEL[funding]},
    ]
    warnings: list[str] = []
    if mode == MODE_OPTIMIZE:
        combos = _combos(tried)
        if combos < 2:
            raise FormError(
                "Optimasi butuh minimal satu parameter dengan dua nilai atau lebih. Isi kolom 'Nilai yang dicoba', "
                "mis. 20,55."
            )
        if combos > MAX_COMBOS:
            raise FormError(
                f"{stv.whole(combos)} kombinasi terlalu banyak (batas {stv.whole(MAX_COMBOS)}). Kurangi nilai grid."
            )
        train = _whole(_clean(form, "train_days"), "Jendela latih (hari)", 1, 36_500)
        test = _whole(_clean(form, "test_days"), "Jendela uji (hari)", 1, 36_500)
        step_text = _clean(form, "step_days")
        step = _whole(step_text, "Geser antar lipatan (hari)", 1, 36_500) if step_text else None
        if step is not None and step < test:
            raise FormError(
                "Geser antar lipatan tidak boleh lebih pendek dari jendela uji (jendela uji tumpang tindih)."
            )
        objective = _clean(form, "objective") or "net_return_pct"
        if objective not in OBJECTIVES:
            raise FormError("Sasaran pemilihan parameter tidak dikenal.")
        min_trades = _whole(_clean(form, "min_train_trades"), "Trade latih paling sedikit", 0, 1_000_000)
        anchored = _clean(form, "anchored") == "1"
        folds = make_folds(start_ms, end_ms, train_days=train, test_days=test, step_days=step, anchored=anchored)
        if not folds:
            raise FormError(
                f"Rentang {stv.whole((end - start).days + 1)} hari terlalu pendek untuk jendela latih "
                f"{stv.whole(train)} hari ditambah jendela uji {stv.whole(test)} hari. Perpanjang rentang atau "
                "perpendek jendelanya."
            )
        argv += ["--walk-forward"]
        for key, values in tried.items():
            argv += ["--grid", f"{key}={','.join(values)}"]
        argv += ["--train-days", str(train), "--test-days", str(test)]
        if step is not None:
            argv += ["--step-days", str(step)]
        if anchored:
            argv += ["--anchored"]
        argv += ["--objective", objective, "--min-train-trades", str(min_trades)]
        with_pbo = _clean(form, "grid_returns") != "0"
        if not with_pbo:
            argv += ["--no-grid-returns"]
        runs = len(folds) * combos * (2 if with_pbo else 1)
        rows += [
            {"label": "Kombinasi parameter", "value": f"{stv.whole(combos)}"},
            {
                "label": "Lipatan (perkiraan)",
                "value": f"{stv.whole(len(folds))} (latih {stv.whole(train)} hari, uji {stv.whole(test)} hari)",
            },
            {"label": "Backtest yang dijalankan", "value": f"sekitar {stv.whole(runs)}"},
            {"label": "Parameter dipilih menurut", "value": OBJECTIVE_LABEL[objective]},
            {"label": "PBO", "value": "dihitung" if with_pbo else "tidak dihitung"},
        ]
        if combos > MANY_COMBOS:
            warnings.append(f"{stv.whole(combos)} kombinasi: pengujian bisa berjalan lama.")
        if len(folds) < 3:
            warnings.append(
                f"Hanya {len(folds)} lipatan. Checklist meminta hasil stabil di beberapa periode; rentang yang "
                "lebih panjang memberi lebih banyak lipatan."
            )
        if not with_pbo:
            warnings.append("PBO dimatikan: peluang overfit dari pemilihan parameter tidak dilaporkan.")
    else:
        rows.append({"label": "Parameter", "value": ", ".join(f"{k}={v}" for k, v in fixed.items()) or "bawaan"})
        warnings.append(
            "Backtest biasa menguji SATU susunan parameter di seluruh rentang. Mengulanginya dengan parameter lain "
            "sampai hasilnya bagus = mencari-cari; setiap ulangan dihitung dan memperberat koreksi. Untuk mencari "
            "parameter pakai tab Optimize."
        )
    rows.append({"label": "Hipotesis", "value": hypothesis})
    rows.append({"label": "Keluarga", "value": family or f"{name} (nama strategi)"})
    if funding == "none" and market == "futures":
        warnings.append("Funding tidak dihitung: untuk futures, biaya menahan posisi jadi terlalu murah.")
    return Plan(mode=mode, argv=tuple(argv), rows=tuple(rows), warnings=tuple(warnings))


def preview(
    form: Mapping[str, Any],
    params: Mapping[str, Any] | None = None,
    grid: Mapping[str, Any] | None = None,
    mode: str = MODE_BACKTEST,
) -> dict[str, Any]:
    """`build_plan` untuk layar: tidak pernah melempar; `error` kosong berarti isian sah."""
    try:
        plan = build_plan(form, params, grid, mode)
    except (FormError, ValueError) as exc:
        return {"ok": False, "error": str(exc), "rows": [], "warnings": [], "command": ""}
    return {"ok": True, "error": "", "rows": list(plan.rows), "warnings": list(plan.warnings), "command": plan.command}


# ---------------------------------------------------------------------- jalankan
def _ids(path: Path | str | None) -> set[str]:
    return {str(record.get("id")) for record in TestTracker(path).records()}


def run(
    form: Mapping[str, Any],
    params: Mapping[str, Any] | None = None,
    grid: Mapping[str, Any] | None = None,
    mode: str = MODE_BACKTEST,
    *,
    tracker_path: Path | str | None = None,
    runs_dir: Path | str | None = None,
    data_dir: Path | str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Jalankan satu pengujian lewat `cli.main` dan kembalikan catatan barunya.

    Hasil:
        `ok`: True bila pengujian selesai DAN dicatat (apa pun putusannya). `code`: kode `cli.main` (0 selesai,
        1 arsip gagal ditulis tetapi catatan tersimpan, 2 tidak bisa dijalankan). `text`: laporan lengkap.
        `record`: catatan baru, atau None bila tidak ada yang dicatat. `error`: sebab gagal untuk layar.

    Hanya satu pengujian berjalan pada satu waktu; panggilan kedua ditolak tanpa menunggu.
    """
    empty: dict[str, Any] = {"ok": False, "code": 2, "text": "", "record": None, "error": "", "command": ""}
    try:
        plan = build_plan(form, params, grid, mode)
    except (FormError, ValueError) as exc:
        return {**empty, "error": str(exc)}
    argv = list(plan.argv)
    for flag, value in (("--tracker", tracker_path), ("--runs-dir", runs_dir), ("--data-dir", data_dir)):
        if value is not None:
            argv += [flag, str(value)]
    if not _RUN_LOCK.acquire(blocking=False):
        return {**empty, "error": BUSY, "command": plan.command}
    lines: list[str] = []
    try:
        try:
            before = _ids(tracker_path)
        except (TrackerError, OSError, ValueError) as exc:
            return {**empty, "error": f"Catatan pengujian tidak bisa dibaca: {exc}", "command": plan.command}
        try:
            code = cli.main(argv, out=lines.append, now=now)
        except SystemExit as exc:  # argparse menolak argumen
            code = 2
            lines.append(f"Tidak bisa dijalankan: argumen ditolak ({exc.code}).")
        record: dict[str, Any] | None = None
        try:
            new = [r for r in TestTracker(tracker_path).records() if str(r.get("id")) not in before]
        except (TrackerError, OSError, ValueError):
            new = []
        for candidate in reversed(new):
            if candidate.get("kind") in (KIND_BACKTEST, KIND_WALK_FORWARD):
                record = candidate
                break
    finally:
        _RUN_LOCK.release()
    text = "\n".join(lines)
    error = ""
    if record is None:
        error = next((line for line in lines if line.startswith("Tidak bisa dijalankan")), "") or (
            "Pengujian tidak selesai dan tidak ada yang dicatat."
        )
    elif code == 1:
        error = next((line for line in lines if line.startswith("Arsip GAGAL")), "Arsip gagal ditulis.")
    return {
        "ok": record is not None,
        "code": code,
        "text": text,
        "record": record,
        "error": error,
        "command": plan.command,
    }


# ---------------------------------------------------------------------- tampilan
def tracker_summary(records: Sequence[Mapping[str, Any]]) -> Text:
    """Jumlah catatan dan hitungan pengujian saat ini, supaya terlihat apa yang bertambah oleh satu klik."""
    total = sum(n for n in (r.get("n_tests") for r in records) if isinstance(n, int) and not isinstance(n, bool))
    runs = sum(1 for r in records if r.get("kind") in (KIND_BACKTEST, KIND_WALK_FORWARD))
    return {
        "records": stv.whole(len(records)),
        "tests": stv.whole(total),
        "runs": stv.whole(runs),
        "holdout": PROJECT_HOLDOUT.label,
        "last_day": _last_safe_day(),
    }


def find_record(records: Sequence[Mapping[str, Any]], record_id: str) -> Mapping[str, Any] | None:
    for record in records:
        if record.get("id") == record_id and record.get("kind") in (KIND_BACKTEST, KIND_WALK_FORWARD):
            return record
    return None


def form_from_record(record: Mapping[str, Any], base: Mapping[str, str]) -> tuple[Text, Text, Text]:
    """Isian yang mengulang susunan sebuah catatan: (form, parameter, grid). Hipotesis sengaja dikosongkan.

    Dipakai tombol "Pakai isian ini". Hipotesis tidak disalin karena pengujian baru butuh harapan baru yang
    ditulis sebelum hasilnya terlihat.
    """
    form = dict(base)
    name = str(record.get("strategy") or "")
    if name in STRATEGY_REGISTRY:
        form["strategy"] = name
    form["hypothesis"] = ""
    form["family"] = str(record.get("family") or "")
    for key, source in (("symbol", "symbol"), ("market", "market"), ("start", "load_start"), ("end", "load_end")):
        if record.get(source):
            form[key] = str(record[source])
    if isinstance(record.get("timeframe_minutes"), int):
        form["tf"] = str(record["timeframe_minutes"])
    if isinstance(record.get("initial_equity"), int | float):
        form["equity"] = _show(float(record["initial_equity"]))
    hold = record.get("max_hold_bars")
    form["max_hold_bars"] = str(hold) if isinstance(hold, int) and not isinstance(hold, bool) else ""
    mode = record.get("funding_mode")
    rate = record.get("funding_rate_8h")
    if mode in FUNDING_MODES:
        form["funding"] = str(mode)
    elif isinstance(rate, int | float) and rate:
        form["funding"] = "fixed"
    else:
        form["funding"] = "none"
    form["funding_pct"] = _percent(float(rate)) if form["funding"] == "fixed" and isinstance(rate, int | float) else ""
    risk = record.get("risk")
    if isinstance(risk, Mapping):
        for key, source in (
            ("risk_pct", "risk_per_trade"),
            ("daily_loss_pct", "daily_loss_limit"),
            ("max_dd_pct", "max_drawdown"),
            ("fee_pct", "fee_rate"),
            ("slippage_pct", "slippage_rate"),
        ):
            if isinstance(risk.get(source), int | float):
                form[key] = _percent(float(risk[source]))
        if isinstance(risk.get("max_leverage"), int | float):
            form["max_leverage"] = _show(float(risk["max_leverage"]))
    filters = record.get("filters")
    if isinstance(filters, Mapping):
        for key, source in (("tick", "tick_size"), ("step", "step_size"), ("min_qty", "min_qty")):
            if filters.get(source):
                form[key] = str(filters[source])
        if filters.get("min_notional"):
            form["min_notional"] = str(filters["min_notional"])
        form["filters_source"] = f"catatan {record.get('id')}"
    for key in ("train_days", "test_days", "min_train_trades"):
        if isinstance(record.get(key), int) and not isinstance(record.get(key), bool):
            form[key] = str(record[key])
    step = record.get("step_days")
    form["step_days"] = str(step) if isinstance(step, int) and not isinstance(step, bool) else ""
    if isinstance(record.get("anchored"), bool):
        form["anchored"] = "1" if record["anchored"] else "0"
    if record.get("objective") in OBJECTIVES:
        form["objective"] = str(record["objective"])

    known = {row["name"] for row in param_rows(form["strategy"])}
    values: Text = {}
    tried: Text = {}
    stored = record.get("params")
    if isinstance(stored, Mapping):
        for key, value in stored.items():
            if key not in known:
                continue
            if isinstance(value, list | tuple):
                if len(value) > 1 and record.get("kind") == KIND_WALK_FORWARD:
                    tried[str(key)] = ",".join(_show(item) for item in value)
                elif len(value) == 1:
                    values[str(key)] = _show(value[0])
            else:
                values[str(key)] = _show(value)
    return form, values, tried


def started_text(now: datetime | None = None) -> str:
    moment = (now or datetime.now(UTC)).astimezone(UTC) + timedelta(hours=8)
    return moment.strftime("%H:%M:%S") + " WITA"


__all__ = [
    "BUSY",
    "FUNDING_LABEL",
    "FUNDING_MODES",
    "MARKETS",
    "MODES",
    "MODE_BACKTEST",
    "MODE_OPTIMIZE",
    "OBJECTIVE_LABEL",
    "FormError",
    "Plan",
    "build_plan",
    "default_form",
    "find_record",
    "form_from_record",
    "param_rows",
    "preview",
    "run",
    "started_text",
    "strategy_about",
    "strategy_names",
    "tracker_summary",
]
