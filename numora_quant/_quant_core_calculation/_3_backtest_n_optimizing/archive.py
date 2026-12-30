"""Arsip hasil pengujian: daftar trade dan kurva modal harian per nomor catatan test tracker.

Kenapa perlu: catatan tracker hanya menyimpan angka ringkas. Grafik kurva modal di Strategy Detail, Monte Carlo
(butuh daftar trade), dan portofolio atau PBO (butuh return harian) butuh hasil lengkapnya. Arsip ikut di-commit,
jadi isinya sengaja kecil: kurva modal disimpan per hari UTC, bukan per candle.

Susunan folder `research/runs/<ID>/`:

- `trades.parquet`: semua kolom trade dari mesin backtest (walk-forward menambah kolom `fold`).
- `equity.parquet`: titik awal (waktu mulai, ekuitas awal) lalu ekuitas terakhir tiap hari UTC; kolom `time_ms`
  dan `equity`.
- `meta.json`: ringkasan, versi skema, dan sha256 tiap file parquet untuk mendeteksi file rusak atau diganti.
- `grid_returns.parquet` (hanya walk-forward yang memintanya): return harian SEMUA kombinasi grid di tiap
  jendela uji; kolom `fold`, `time_ms` (awal hari UTC), lalu `c000`, `c001`, dan seterusnya. Parameter tiap
  kolom ada di `meta.json` bagian `grid`. Bahan PBO; bukan hasil strategi dan tidak dipakai memilih parameter.

Arsip ditulis ke folder sementara lalu di-rename, sehingga tidak pernah ada arsip setengah jadi. Isinya selalu
dicocokkan dengan catatannya (`check_against_record`) sebelum disimpan.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .bars import DAY_MS
from .engine import TRADE_COLUMNS
from .holdout import PROJECT_HOLDOUT, HoldoutError, HoldoutPolicy, check_range, format_ms
from .tracker import KIND_BACKTEST, KIND_WALK_FORWARD

SCHEMA_VERSION = 2  # 2: meta menyimpan data_start/data_end; waktu isi diperiksa terhadap rentang dan holdout
DEFAULT_RUNS_ROOT = Path(__file__).resolve().parents[3] / "research" / "runs"
TRADES_FILE = "trades.parquet"
EQUITY_FILE = "equity.parquet"
META_FILE = "meta.json"
GRID_FILE = "grid_returns.parquet"
GRID_KEYS = ("fold", "time_ms")
EQUITY_COLUMNS = ("time_ms", "equity")
ARCHIVE_KINDS = (KIND_BACKTEST, KIND_WALK_FORWARD)
ARCHIVE_FILES = frozenset({TRADES_FILE, EQUITY_FILE, META_FILE, GRID_FILE})
TRADE_TIME_COLUMNS = ("signal_time", "entry_time", "exit_time")
# Catatan tracker menyimpan float JSON penuh (tidak dibulatkan). Toleransi ini hanya menampung selisih
# pembulatan biner antara ekuitas gabungan walk-forward dan titik terakhir kurvanya (beberapa ulp).
REL_TOLERANCE = 1e-9
ABS_TOLERANCE = 1e-6
_ID_PATTERN = re.compile(r"T[0-9]{6}")
_META_KEYS = (
    "id",
    "strategy",
    "kind",
    "n_trades",
    "initial_equity",
    "final_equity",
    "total_cost",
    "net_return_pct",
    "touches_holdout",
    "data_start",
    "data_end",
    "schema_version",
    "sha256",
    "created_at",
)


class ArchiveError(RuntimeError):
    """Arsip tidak sah: nomor salah, file rusak atau tidak cocok, sudah ada, atau menyentuh holdout."""


@dataclass(frozen=True)
class RunArchive:
    """Satu arsip yang sudah diperiksa.

    Attributes:
        meta: Isi `meta.json`.
        trades: Daftar trade.
        equity: Kurva modal harian (`time_ms`, `equity`), diawali titik awal.
        path: Folder arsip.
        grid_returns: Return harian semua kombinasi grid di jendela uji; kosong bila arsip tidak menyimpannya.
    """

    meta: dict[str, Any]
    trades: pd.DataFrame
    equity: pd.DataFrame
    path: Path
    grid_returns: pd.DataFrame | None = None


def validate_id(record_id: Any) -> str:
    """Kembalikan `record_id` bila berbentuk `T` + 6 angka; selain itu `ArchiveError`.

    Pemeriksaan ketat ini yang mencegah nomor seperti `../x` membuat path keluar dari folder arsip.
    """
    if not isinstance(record_id, str) or _ID_PATTERN.fullmatch(record_id) is None:
        raise ArchiveError(f"Nomor catatan tidak sah: {record_id!r}. Bentuknya T diikuti 6 angka, mis. T000016.")
    return record_id


def parse_record_time(text: Any) -> int:
    """Teks `YYYY-MM-DD HH:MM` (UTC, dari `format_ms`) di catatan tracker menjadi milidetik."""
    if not isinstance(text, str):
        raise ArchiveError(f"Waktu di catatan tidak sah: {text!r}")
    try:
        moment = datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
    except ValueError as exc:
        raise ArchiveError(f"Waktu di catatan tidak sah: {text!r}") from exc
    return int(moment.timestamp() * 1000)


def daily_equity(equity: pd.DataFrame, *, initial_equity: float, start_ms: int) -> pd.DataFrame:
    """Ringkas kurva modal per candle menjadi titik awal ditambah ekuitas TERAKHIR tiap hari UTC.

    Hari sebuah titik ditentukan oleh `time_ms // DAY_MS`. Titik awal (`start_ms`, `initial_equity`) selalu ada,
    supaya return hari pertama dihitung dari ekuitas awal. Fungsi ini idempoten: memberi masukan yang sudah
    harian menghasilkan tabel yang sama.
    """
    times = pd.Series(equity["time_ms"], dtype="int64").reset_index(drop=True) if len(equity) else None
    rows = pd.DataFrame({"time_ms": [int(start_ms)], "equity": [float(initial_equity)]})
    if times is None:
        return rows.astype({"time_ms": "int64", "equity": "float64"})
    frame = pd.DataFrame({"time_ms": times, "equity": pd.Series(equity["equity"], dtype=float).to_numpy()})
    frame = frame[frame["time_ms"] != int(start_ms)].sort_values("time_ms", kind="stable")
    last = frame.groupby(frame["time_ms"] // DAY_MS, sort=True).tail(1)
    out = pd.concat([rows, last], ignore_index=True)
    return out.astype({"time_ms": "int64", "equity": "float64"}).reset_index(drop=True)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _start_ms(record: Mapping[str, Any]) -> int:
    """Waktu titik awal kurva: awal data uji (backtest) atau awal jendela uji pertama (walk-forward)."""
    return parse_record_time(record.get("data_start"))


def _metric(record: Mapping[str, Any], name: str) -> Any:
    metrics = record.get("metrics")
    if isinstance(metrics, Mapping) and name in metrics:
        return metrics[name]
    return record.get(name)


def _close(a: Any, b: Any) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, bool) or isinstance(b, bool) or not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        return False  # teks atau bool bukan angka, meski float("5.25") bisa dibaca
    x, y = float(a), float(b)
    if not (math.isfinite(x) and math.isfinite(y)):
        return False
    return math.isclose(x, y, rel_tol=REL_TOLERANCE, abs_tol=ABS_TOLERANCE)


def check_against_record(meta: Mapping[str, Any], record: Mapping[str, Any]) -> list[str]:
    """Bandingkan ringkasan arsip dengan catatan tracker; kembalikan daftar perbedaan (kosong = cocok).

    `n_trades` harus sama persis. Ekuitas akhir, biaya total, dan return bersih boleh berbeda paling banyak
    sebesar toleransi pembulatan (`REL_TOLERANCE`, `ABS_TOLERANCE`), karena catatan menyimpan float penuh.
    Nomor, strategi, jenis, ekuitas awal, rentang data (bila ada di `meta`), dan tanda holdout juga harus sama;
    tanda holdout harus bool di kedua sisi (None, teks, atau 0 dianggap tidak cocok).
    """
    problems: list[str] = []
    for name in ("id", "strategy", "kind"):
        if meta.get(name) != record.get(name):
            problems.append(f"{name}: arsip {meta.get(name)!r}, catatan {record.get(name)!r}")
    flag_meta, flag_record = meta.get("touches_holdout"), record.get("touches_holdout")
    if not isinstance(flag_meta, bool) or not isinstance(flag_record, bool) or flag_meta is not flag_record:
        problems.append(f"touches_holdout: arsip {flag_meta!r}, catatan {flag_record!r}")
    for name in ("data_start", "data_end"):
        if name in meta and meta.get(name) != record.get(name):
            problems.append(f"{name}: arsip {meta.get(name)!r}, catatan {record.get(name)!r}")
    n_meta, n_record = meta.get("n_trades"), _metric(record, "n_trades")
    same_count = (
        not isinstance(n_meta, bool)
        and not isinstance(n_record, bool)
        and isinstance(n_meta, (int, float))
        and isinstance(n_record, (int, float))
        and float(n_meta) == float(n_record)
        and float(n_meta).is_integer()
    )
    if not same_count:
        problems.append(f"n_trades: arsip {n_meta!r}, catatan {n_record!r}")
    for name in ("initial_equity", "final_equity", "total_cost", "net_return_pct"):
        if not _close(meta.get(name), _metric(record, name)):
            problems.append(f"{name}: arsip {meta.get(name)!r}, catatan {_metric(record, name)!r}")
    return problems


def _summarize(record: Mapping[str, Any], trades: pd.DataFrame, daily: pd.DataFrame) -> dict[str, Any]:
    initial = float(daily["equity"].iloc[0])
    final = float(daily["equity"].iloc[-1])
    cost = 0.0
    if len(trades):
        cost = float(trades["fees"].sum()) + float(trades["slippage_cost"].sum()) + float(trades["funding"].sum())
    return {
        "id": record.get("id"),
        "strategy": record.get("strategy"),
        "kind": record.get("kind"),
        "n_trades": len(trades),
        "initial_equity": initial,
        "final_equity": final,
        "total_cost": cost,
        "net_return_pct": (final / initial - 1.0) * 100.0,
        "touches_holdout": record.get("touches_holdout"),
        "data_start": record.get("data_start"),
        "data_end": record.get("data_end"),
    }


def _required_trade_columns(kind: Any) -> list[str]:
    columns = list(TRADE_COLUMNS)
    return ["fold", *columns] if kind == KIND_WALK_FORWARD else columns


def _check_trades(trades: pd.DataFrame, kind: Any) -> None:
    missing = [name for name in _required_trade_columns(kind) if name not in trades.columns]
    if missing:
        raise ArchiveError(f"Kolom trade hilang: {', '.join(missing)}")


def check_times(
    trades: pd.DataFrame,
    equity: pd.DataFrame,
    *,
    data_start: Any,
    data_end: Any,
    touches_holdout: Any,
    allow_holdout: bool = False,
    holdout: HoldoutPolicy = PROJECT_HOLDOUT,
) -> None:
    """Pastikan semua waktu isi arsip sah; selain itu `ArchiveError`.

    Diperiksa: tanda holdout harus bool persis; semua `time_ms` kurva dan semua kolom waktu trade
    (`TRADE_TIME_COLUMNS`) berupa bilangan bulat di dalam `[data_start, data_end)` catatan. Bila tanda holdout
    False, rentang catatan dan rentang isi tidak boleh bersinggungan dengan holdout proyek (diperiksa dengan
    `check_range`, tanpa izin). Bila True, arsip hanya diterima dengan `allow_holdout`. Ini mencegah hasil
    holdout masuk ke arsip yang tampak biasa, mis. karena catatannya salah tanda atau isinya tertukar.
    """
    if not isinstance(touches_holdout, bool):
        raise ArchiveError(f"touches_holdout harus True atau False, dapat {touches_holdout!r}")
    if touches_holdout and not allow_holdout:
        raise ArchiveError("Arsip ini menyentuh holdout; hanya diterima dengan allow_holdout=True")
    start_ms, end_ms = parse_record_time(data_start), parse_record_time(data_end)
    if end_ms <= start_ms:
        raise ArchiveError(f"Rentang catatan tidak sah: {data_start} sampai {data_end}")
    columns: list[tuple[str, pd.Series]] = [("equity.time_ms", equity["time_ms"])]
    columns += [(f"trades.{name}", trades[name]) for name in TRADE_TIME_COLUMNS]
    lo, hi = start_ms, start_ms
    for label, values in columns:
        if values.empty:
            continue
        numbers = pd.to_numeric(values, errors="coerce")
        if numbers.isna().any() or not bool((numbers == numbers.round()).all()):
            raise ArchiveError(f"{label} berisi waktu kosong atau bukan bilangan bulat milidetik")
        first, last = int(numbers.min()), int(numbers.max())
        if first < start_ms or last >= end_ms:
            raise ArchiveError(
                f"{label} di luar rentang catatan {data_start} sampai {data_end} UTC "
                f"(isi: {format_ms(first)} sampai {format_ms(last)})"
            )
        lo, hi = min(lo, first), max(hi, last)
    if not touches_holdout:
        try:
            check_range(start_ms, end_ms, holdout, None)
            check_range(lo, hi + 1, holdout, None)
        except HoldoutError as exc:
            raise ArchiveError(f"Arsip bertanda bukan holdout, tetapi waktunya menyentuh holdout. {exc}") from exc


def _check_target(target: Path, tracker_path: str | Path | None) -> None:
    """Tolak folder tujuan yang bukan arsip sah dan tracker yang berada di dalamnya.

    Menimpa memindahkan seluruh isi folder tujuan, jadi folder yang berisi berkas lain (mis. tracker karena
    `--tracker` menunjuk ke sana) tidak boleh disentuh.
    """
    if tracker_path is not None:
        tracker = Path(tracker_path).resolve()
        if tracker == target.resolve() or target.resolve() in tracker.parents:
            raise ArchiveError(f"File tracker {tracker} berada di dalam folder arsip {target}; pilih folder lain")
    if not target.exists() and not target.is_symlink():
        return
    if target.is_symlink() or not target.is_dir():
        raise ArchiveError(f"{target} ada tetapi bukan folder arsip; tidak disentuh")
    entries = list(target.iterdir())
    foreign = sorted(p.name for p in entries if p.name not in ARCHIVE_FILES or not p.is_file() or p.is_symlink())
    if foreign:
        raise ArchiveError(f"{target} berisi berkas yang bukan bagian arsip ({', '.join(foreign)}); tidak disentuh")


def grid_columns(n_configs: int) -> list[str]:
    """Nama kolom matriks return grid untuk `n_configs` kombinasi (sama dengan `walkforward.grid_column`)."""
    return [f"c{index:03d}" for index in range(n_configs)]


def check_grid(
    grid_returns: pd.DataFrame,
    grid_combos: Any,
    *,
    data_start: Any,
    data_end: Any,
    touches_holdout: Any,
    allow_holdout: bool = False,
    policy: HoldoutPolicy = PROJECT_HOLDOUT,
) -> None:
    """Tolak matriks return grid yang bentuknya salah, isinya tidak terhingga, atau waktunya di luar rentang.

    Diperiksa: kolom persis `fold`, `time_ms`, lalu satu kolom per kombinasi; jumlah kolom sama dengan jumlah
    parameter di `grid_combos`; tidak ada NaN atau tak hingga; tiap `time_ms` awal hari UTC, unik, urut naik,
    dan di dalam rentang data. Untuk arsip yang tidak menyentuh holdout, tidak boleh ada hari di dalam holdout.
    """
    if not isinstance(grid_combos, list) or not grid_combos or not all(isinstance(c, dict) for c in grid_combos):
        raise ArchiveError("Daftar parameter grid tidak sah")
    expected = [*GRID_KEYS, *grid_columns(len(grid_combos))]
    if list(grid_returns.columns) != expected:
        raise ArchiveError(f"Kolom matriks grid harus {', '.join(expected)}")
    if grid_returns.empty:
        return
    values = grid_returns[expected[2:]].to_numpy(dtype=float)
    if not bool(pd.notna(values).all()) or not bool((abs(values) != math.inf).all()):
        raise ArchiveError("Matriks grid berisi NaN atau tak hingga")
    times = pd.Series(grid_returns["time_ms"], dtype="int64")
    if bool((times % DAY_MS != 0).any()) or not times.is_monotonic_increasing or not times.is_unique:
        raise ArchiveError("time_ms matriks grid harus awal hari UTC, unik, dan urut naik")
    start, end = parse_record_time(data_start), parse_record_time(data_end)
    if int(times.iloc[0]) < start // DAY_MS * DAY_MS or int(times.iloc[-1]) >= end:
        raise ArchiveError("Matriks grid berisi hari di luar rentang data catatan")
    if touches_holdout is not True and not allow_holdout:
        try:
            check_range(int(times.iloc[0]), int(times.iloc[-1]) + DAY_MS, policy, None)
        except HoldoutError as exc:
            raise ArchiveError(f"Matriks grid menyentuh holdout: {exc}") from exc


def save_run(
    root: str | Path,
    record: Mapping[str, Any],
    trades: pd.DataFrame,
    equity: pd.DataFrame,
    *,
    overwrite: bool = False,
    allow_holdout: bool = False,
    tracker_path: str | Path | None = None,
    grid_returns: pd.DataFrame | None = None,
    grid_combos: list[dict[str, Any]] | None = None,
) -> Path:
    """Simpan arsip satu catatan dan kembalikan foldernya.

    Args:
        root: Folder akar arsip (biasanya `research/runs`).
        record: Catatan tracker yang sudah ditulis (butuh `id`, `kind`, `strategy`, `data_start`, angka ringkas).
        trades: Daftar trade dari mesin (`BacktestResult.trades`).
        equity: Kurva modal per candle (`BacktestResult.equity`); diringkas menjadi harian di sini.
        overwrite: True = arsip lama dengan nomor yang sama diganti. Bawaan menolak, supaya arsip tidak
            tertimpa tanpa sengaja. Folder yang berisi berkas selain tiga berkas arsip tidak pernah ditimpa.
        allow_holdout: True = catatan yang menyentuh holdout boleh diarsipkan (evaluasi final).
        tracker_path: File tracker; ditolak bila berada di dalam folder arsip tujuan.
        grid_returns: Matriks return grid walk-forward (`WalkForwardResult.grid_returns`); kosong = tidak disimpan.
        grid_combos: Parameter tiap kolom matriks; wajib bila `grid_returns` diisi.

    Isi arsip dicocokkan dengan catatan dan waktunya diperiksa (`check_times`) dulu; bila tidak sah,
    `ArchiveError` dan tidak ada yang ditulis. File ditulis ke folder sementara di `root` lalu di-rename, jadi
    arsip setengah jadi tidak pernah muncul. Bila penggantian gagal di langkah akhir, arsip lama dipulihkan.
    """
    record_id = validate_id(record.get("id"))
    kind = record.get("kind")
    if kind not in ARCHIVE_KINDS:
        raise ArchiveError(f"Hanya catatan {' atau '.join(ARCHIVE_KINDS)} yang diarsipkan, dapat {kind!r}")
    _check_trades(trades, kind)
    missing_eq = [name for name in EQUITY_COLUMNS if name not in equity.columns]
    if missing_eq:
        raise ArchiveError(f"Kolom ekuitas hilang: {', '.join(missing_eq)}")
    initial = record.get("initial_equity")
    if isinstance(initial, bool) or not isinstance(initial, (int, float)):
        raise ArchiveError(f"initial_equity di catatan tidak sah: {initial!r}")
    daily = daily_equity(equity, initial_equity=float(initial), start_ms=_start_ms(record))
    trades_out = trades.reset_index(drop=True)
    check_times(
        trades_out,
        daily,
        data_start=record.get("data_start"),
        data_end=record.get("data_end"),
        touches_holdout=record.get("touches_holdout"),
        allow_holdout=allow_holdout,
    )
    grid_out: pd.DataFrame | None = None
    if grid_returns is not None:
        if kind != KIND_WALK_FORWARD:
            raise ArchiveError("Matriks grid hanya untuk catatan walk_forward")
        grid_out = grid_returns.reset_index(drop=True)
        check_grid(
            grid_out,
            grid_combos,
            data_start=record.get("data_start"),
            data_end=record.get("data_end"),
            touches_holdout=record.get("touches_holdout"),
            allow_holdout=allow_holdout,
        )
    meta = _summarize(record, trades_out, daily)
    problems = check_against_record(meta, record)
    if problems:
        raise ArchiveError(f"Isi arsip {record_id} tidak cocok dengan catatannya: " + "; ".join(problems))

    base = Path(root)
    target = base / record_id
    _check_target(target, tracker_path)
    if target.exists() and not overwrite:
        raise ArchiveError(f"Arsip {record_id} sudah ada di {target}. Pakai overwrite untuk menggantinya.")
    base.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{record_id}.", suffix=".tmp", dir=base))
    try:
        trades_out.to_parquet(staging / TRADES_FILE, index=False)
        daily.to_parquet(staging / EQUITY_FILE, index=False)
        digests = {TRADES_FILE: _sha256(staging / TRADES_FILE), EQUITY_FILE: _sha256(staging / EQUITY_FILE)}
        if grid_out is not None:
            grid_out.to_parquet(staging / GRID_FILE, index=False)
            digests[GRID_FILE] = _sha256(staging / GRID_FILE)
            meta["grid"] = {"n_configs": len(grid_combos or []), "n_days": len(grid_out), "combos": grid_combos}
        meta.update(
            schema_version=SCHEMA_VERSION,
            sha256=digests,
            created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        )
        (staging / META_FILE).write_text(
            json.dumps(meta, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
        if target.exists():
            _swap(staging, target, base, record_id)
        else:
            os.replace(staging, target)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return target


def _swap(staging: Path, target: Path, base: Path, record_id: str) -> None:
    """Ganti `target` dengan `staging`. Bila langkah kedua gagal, arsip lama dikembalikan ke tempatnya."""
    old = Path(tempfile.mkdtemp(prefix=f".{record_id}.", suffix=".old", dir=base))
    try:
        os.replace(target, old / record_id)
        try:
            os.replace(staging, target)
        except BaseException:
            os.replace(old / record_id, target)
            raise
    except BaseException:
        if not (old / record_id).exists():
            shutil.rmtree(old, ignore_errors=True)
        raise
    shutil.rmtree(old, ignore_errors=True)


def has_run(root: str | Path, record_id: str) -> bool:
    """True bila folder arsip untuk `record_id` berisi `meta.json` (isinya belum diperiksa)."""
    return (Path(root) / validate_id(record_id) / META_FILE).is_file()


def list_runs(root: str | Path) -> list[str]:
    """Nomor catatan yang punya arsip, urut naik. Folder sementara dan nama lain diabaikan."""
    base = Path(root)
    if not base.is_dir():
        return []
    names = [p.name for p in base.iterdir() if _ID_PATTERN.fullmatch(p.name) and (p / META_FILE).is_file()]
    return sorted(names)


def _read_meta(path: Path) -> dict[str, Any]:
    try:
        meta = json.loads((path / META_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ArchiveError(f"Arsip tidak ditemukan: {path}") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ArchiveError(f"{path / META_FILE} rusak (bukan JSON yang sah)") from exc
    if not isinstance(meta, dict):
        raise ArchiveError(f"{path / META_FILE} rusak (bukan objek JSON)")
    missing = [key for key in _META_KEYS if key not in meta]
    if missing:
        raise ArchiveError(f"{path / META_FILE} tidak lengkap: {', '.join(missing)} hilang")
    if meta["schema_version"] != SCHEMA_VERSION:
        raise ArchiveError(
            f"Versi skema arsip {meta['schema_version']!r} tidak didukung (yang didukung: {SCHEMA_VERSION})"
        )
    if not isinstance(meta["sha256"], dict):
        raise ArchiveError(f"{path / META_FILE}: sha256 tidak sah")
    return meta


def _read_parquet(path: Path, expected_sha: Any) -> pd.DataFrame:
    if not path.is_file():
        raise ArchiveError(f"File arsip hilang: {path}")
    actual = _sha256(path)
    if actual != expected_sha:
        raise ArchiveError(f"{path} rusak atau sudah diganti: sha256 {actual} tidak sama dengan meta.json")
    try:
        return pd.read_parquet(path)
    except Exception as exc:  # pyarrow melempar banyak jenis galat untuk file rusak
        raise ArchiveError(f"{path} tidak bisa dibaca sebagai parquet: {exc}") from exc


def load_run(root: str | Path, record_id: str, *, allow_holdout: bool = False) -> RunArchive:
    """Baca dan periksa satu arsip.

    Diperiksa: bentuk nomor, kelengkapan dan versi skema `meta.json`, sha256 tiap parquet, kolom, kecocokan
    jumlah trade serta titik akhir kurva dengan `meta.json`, dan waktu isi terhadap rentang data dan holdout
    (`check_times`). Arsip yang menyentuh holdout ditolak
    kecuali `allow_holdout`, supaya hasil holdout tidak ikut terbaca tanpa sengaja. Masalah apa pun menjadi
    `ArchiveError` dengan pesan yang menyebut file-nya.
    """
    path = Path(root) / validate_id(record_id)
    meta = _read_meta(path)
    if meta["id"] != record_id:
        raise ArchiveError(f"{path / META_FILE} berisi nomor {meta['id']!r}, bukan {record_id}")
    if meta["touches_holdout"] is True and not allow_holdout:
        raise ArchiveError(f"Arsip {record_id} menyentuh holdout; dibaca hanya dengan allow_holdout=True")
    trades = _read_parquet(path / TRADES_FILE, meta["sha256"].get(TRADES_FILE))
    equity = _read_parquet(path / EQUITY_FILE, meta["sha256"].get(EQUITY_FILE))
    try:
        _check_trades(trades, meta["kind"])
    except ArchiveError as exc:
        raise ArchiveError(f"{path / TRADES_FILE}: {exc}") from exc
    if list(equity.columns) != list(EQUITY_COLUMNS) or equity.empty:
        raise ArchiveError(f"{path / EQUITY_FILE}: kolom harus {', '.join(EQUITY_COLUMNS)} dan minimal satu baris")
    if len(trades) != meta["n_trades"]:
        raise ArchiveError(f"{path}: {len(trades)} trade di parquet, meta.json menyebut {meta['n_trades']}")
    if not _close(float(equity["equity"].iloc[-1]), meta["final_equity"]):
        raise ArchiveError(f"{path}: ekuitas akhir di parquet tidak sama dengan meta.json")
    try:
        check_times(
            trades,
            equity,
            data_start=meta["data_start"],
            data_end=meta["data_end"],
            touches_holdout=meta["touches_holdout"],
            allow_holdout=allow_holdout,
        )
    except ArchiveError as exc:
        raise ArchiveError(f"{path}: {exc}") from exc
    grid: pd.DataFrame | None = None
    if GRID_FILE in meta["sha256"] or "grid" in meta or (path / GRID_FILE).exists():
        info = meta.get("grid")
        if not isinstance(info, dict):
            raise ArchiveError(f"{path / META_FILE}: bagian grid hilang atau tidak sah")
        grid = _read_parquet(path / GRID_FILE, meta["sha256"].get(GRID_FILE))
        try:
            check_grid(
                grid,
                info.get("combos"),
                data_start=meta["data_start"],
                data_end=meta["data_end"],
                touches_holdout=meta["touches_holdout"],
                allow_holdout=allow_holdout,
            )
        except ArchiveError as exc:
            raise ArchiveError(f"{path / GRID_FILE}: {exc}") from exc
    return RunArchive(meta=meta, trades=trades, equity=equity, path=path, grid_returns=grid)


def daily_returns(archive: RunArchive) -> pd.Series:
    """Return harian (pecahan) dari kurva modal arsip, diberi indeks tanggal UTC.

    Return hari pertama dihitung terhadap titik awal (ekuitas awal). Untuk portofolio dan PBO.
    """
    equity = archive.equity["equity"].to_numpy(dtype=float)
    times = archive.equity["time_ms"].to_numpy(dtype="int64")
    values = equity[1:] / equity[:-1] - 1.0
    index = pd.to_datetime(times[1:], unit="ms", utc=True).normalize()
    return pd.Series(values, index=index, name="return", dtype=float)


def equity_points(archive: RunArchive) -> tuple[list[int], list[float]]:
    """Dua daftar siap grafik: waktu (milidetik UTC) dan ekuitas, termasuk titik awal."""
    return (
        [int(t) for t in archive.equity["time_ms"].tolist()],
        [float(v) for v in archive.equity["equity"].tolist()],
    )
