"""Monte Carlo risiko jalur: seberapa buruk urutan trade yang SAMA bisa terjadi bila urutannya lain.

Kegunaan
    Hasil backtest hanya satu urutan trade. Modul ini mengambil return tiap trade, lalu menyusun ulang trade
    itu secara acak ribuan kali (jalur). Dari semua jalur kita membaca: drawdown yang wajar, rugi beruntun yang
    wajar, peluang drawdown mencapai batas kill switch, dan peluang modal berakhir rugi. Ini ukuran RISIKO
    JALUR, bukan bukti strategi untung: mengacak trade lama tidak menciptakan keunggulan, rata-rata return per
    trade tetap sama di semua metode.

Cara membaca
    - Persentil 5 sampai 95: 90 persen jalur simulasi jatuh di antara persentil 5 dan 95. Persentil 50 = jalur
      tengah. Untuk drawdown, lihat persentil 95 sebagai "drawdown buruk yang masih wajar".
    - Peluang drawdown >= batas: perkiraan seberapa sering kill switch akan aktif bila trade yang sama datang
      dalam urutan lain.
    - Letak backtest sebenarnya: persentil 90 untuk drawdown berarti urutan asli lebih buruk dari 90 persen
      jalur (kurang beruntung); persentil 10 berarti urutan asli termasuk mujur.
    - Hasil akhir dan drawdown dalam persen terhadap modal awal jalur. Kurva modal majemuk: tiap trade
      mengubah modal sebesar return trade itu dikali modal saat itu.
    - Sebaran hasil akhir (`distribution`): hasil akhir semua jalur dikelompokkan ke batang selebar sama. Batas
      antara area hijau dan merah tepat di 0%: hijau = jalur berakhir untung, merah = berakhir rugi atau impas.
      Panjang batang = bagian jalur yang berakhir di rentang itu. Luas area hijau berbanding merah = peluang
      berakhir untung berbanding rugi BILA trade yang sama datang dalam urutan lain, bukan peluang untung ke depan.

Metode
    - `iid`: tiap trade diambil acak dengan pengembalian. Membuang ketergantungan antar trade.
    - `block`: diambil blok trade berurutan (melingkar: sesudah trade terakhir kembali ke trade pertama),
      supaya rentetan rugi yang berdekatan tetap ada. Panjang blok bawaan = pembulatan n^(1/3) (n = jumlah
      trade), aturan umum bootstrap blok: tumbuh bersama data tetapi jauh lebih pendek dari deret.

Batasan
    - Mengandaikan trade masa depan mirip trade lama (sebaran return sama).
    - `iid` membuang ketergantungan antar trade; `block` hanya mempertahankannya sepanjang satu blok.
    - Tidak memodelkan perubahan rezim pasar.
    - Kill switch, batas rugi harian, dan aturan RiskEngine lain TIDAK diterapkan ulang di dalam jalur: jalur
      terus berjalan sesudah melewati batas. Peluang yang dilaporkan adalah peluang batas tercapai.
    - Drawdown dihitung di tiap akhir trade, bukan per candle. Drawdown backtest (per candle, termasuk rugi
      terbuka) biasanya sedikit lebih dalam; bandingkan dengan `actual_path`, bukan dengan angka backtest.

Semua hitungan deterministik untuk seed yang sama. Fungsi teks (`summary_rows`, `probability_rows`,
`distribution_rows`) dipisah dari hitungan dan memakai format angka Indonesia dari `strategy_view`.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
import pandas as pd

from .strategy_view import EMPTY, num, percent, whole

Method = Literal["iid", "block"]

MAX_CELLS = 20_000_000  # n_paths x horizon maksimum (sekitar 160 MB untuk kurva float64)
QUANTILES: tuple[int, ...] = (5, 25, 50, 75, 95)
METRICS: tuple[str, ...] = ("final_return_pct", "max_drawdown_pct", "longest_losing_streak")
METRIC_LABELS: dict[str, str] = {
    "final_return_pct": "Hasil akhir",
    "max_drawdown_pct": "Drawdown terdalam",
    "longest_losing_streak": "Rugi beruntun terpanjang (trade)",
}


@dataclass(frozen=True)
class MonteCarloResult:
    """Hasil simulasi. Kurva `equity` berbentuk (n_paths, horizon + 1), kolom 0 = modal awal = 1.

    `final_return_pct` dan `max_drawdown_pct` dalam persen per jalur, `longest_losing_streak` jumlah trade.
    """

    equity: np.ndarray
    final_return_pct: np.ndarray
    max_drawdown_pct: np.ndarray
    longest_losing_streak: np.ndarray
    method: str
    block: int
    seed: int
    n_trades: int
    horizon: int

    @property
    def n_paths(self) -> int:
        """Jumlah jalur simulasi."""
        return int(self.equity.shape[0])


def trade_returns(trades: pd.DataFrame | Sequence[Mapping[str, Any]], initial_equity: float) -> np.ndarray:
    """Return tiap trade sebagai pecahan ekuitas sebelum trade itu (0.01 = +1%), urut waktu keluar.

    Dipakai `net_pnl / equity_before` dari tabel trade mesin backtest (biaya, slippage, funding sudah
    dipotong). Di walk-forward kedua kolom itu sama-sama sudah diskalakan per lipatan, jadi rasionya tetap
    return asli. Bila `equity_before` tidak ada, ekuitas disusun ulang dari `initial_equity` ditambah
    `net_pnl` kumulatif menurut urutan keluar.
    """
    if not (isinstance(initial_equity, (int, float)) and math.isfinite(initial_equity) and initial_equity > 0):
        raise ValueError(f"initial_equity harus angka lebih dari 0, dapat {initial_equity!r}")
    frame = trades if isinstance(trades, pd.DataFrame) else pd.DataFrame(list(trades))
    if frame.empty:
        return np.array([], dtype=float)
    if "net_pnl" not in frame.columns:
        raise ValueError("Tabel trade tidak punya kolom net_pnl.")
    if "exit_time" in frame.columns:
        frame = frame.sort_values("exit_time", kind="stable")
    net = frame["net_pnl"].to_numpy(dtype=float)
    if "equity_before" in frame.columns:
        before = frame["equity_before"].to_numpy(dtype=float)
    else:
        before = float(initial_equity) + np.concatenate([[0.0], np.cumsum(net)[:-1]])
    if not (np.all(np.isfinite(net)) and np.all(np.isfinite(before))):
        raise ValueError("net_pnl atau equity_before berisi NaN atau tak hingga.")
    if np.any(before <= 0):
        raise ValueError("Ekuitas sebelum trade harus lebih dari 0.")
    return np.asarray(net / before, dtype=float)


def _clean_returns(returns: Iterable[float] | np.ndarray) -> np.ndarray:
    """Periksa deret return: tidak kosong, terhingga, dan tiap return > -100%."""
    r = np.asarray(list(returns) if not isinstance(returns, np.ndarray) else returns, dtype=float).ravel()
    if r.size == 0:
        raise ValueError("Daftar return trade kosong; tidak ada yang bisa disimulasikan.")
    if not np.all(np.isfinite(r)):
        raise ValueError("Return trade berisi NaN atau tak hingga.")
    if np.any(r <= -1.0):
        raise ValueError("Ada return trade <= -100% (modal habis); simulasi majemuk tidak bermakna.")
    return r


def default_block(n_trades: int) -> int:
    """Panjang blok bawaan: pembulatan n^(1/3), minimal 1, maksimal n."""
    return int(min(max(1, round(n_trades ** (1.0 / 3.0))), max(n_trades, 1)))


RANK_RTOL = 1e-9  # toleransi relatif nilai kembar di `actual_rank`
RANK_ATOL = 1e-12  # toleransi mutlak (satuan persen atau trade) untuk nilai sekitar 0
CHUNK_CELLS = 1_000_000  # sel (jalur x trade) per potongan hitung; membatasi larik sementara sekitar 60 MB


class _PathState:
    """Keadaan berjalan per jalur di antara potongan: puncak modal, drawdown terdalam, rugi beruntun."""

    def __init__(self, n_paths: int) -> None:
        self.peak = np.ones(n_paths, dtype=float)
        self.max_dd = np.zeros(n_paths, dtype=float)
        self.streak = np.zeros(n_paths, dtype=np.int64)
        self.best = np.zeros(n_paths, dtype=np.int64)


def _process(steps: np.ndarray, equity: np.ndarray, state: _PathState, rows: slice, t0: int) -> None:
    """Olah satu potongan: `steps` = return jalur `rows` untuk trade t0..t0+k-1 (bentuk jalur x k).

    Kurva diisi di `equity[rows, t0 + 1 : t0 + k + 1]` dengan perkalian berurutan yang dimulai dari
    `equity[rows, t0]`, jadi angkanya persis sama dengan satu cumprod penuh. Drawdown dihitung seperti
    `metrics.max_drawdown`: (puncak - modal) / puncak, puncak termasuk modal awal.
    """
    k = steps.shape[1]
    block = equity[rows, t0 : t0 + k + 1]
    block[:, 1:] = 1.0 + steps
    np.cumprod(block, axis=1, out=block)
    curve = block[:, 1:]
    peak = np.maximum(np.maximum.accumulate(curve, axis=1), state.peak[rows, None])
    dd = np.max((peak - curve) / peak, axis=1)
    state.peak[rows] = peak[:, -1]
    np.maximum(state.max_dd[rows], dd, out=dd)
    state.max_dd[rows] = dd
    # Rugi beruntun: jumlah rugi kumulatif dikurangi nilainya pada trade tidak rugi terakhir; rentetan yang
    # belum putus sejak potongan sebelumnya ditambah sisa rentetan potongan itu.
    loss = steps < 0
    count = np.cumsum(loss, axis=1, dtype=np.int64)
    reset = np.maximum.accumulate(np.where(loss, 0, count), axis=1)
    run = count - reset
    unbroken = np.cumsum(~loss, axis=1) == 0
    run += unbroken * state.streak[rows, None]
    state.streak[rows] = run[:, -1]
    state.best[rows] = np.maximum(state.best[rows], run.max(axis=1))


def _simulate_paths(
    r: np.ndarray, n_paths: int, horizon: int, block: int, rng: np.random.Generator
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Tarik indeks dan hitung kurva serta statistik per potongan berukuran kira-kira `CHUNK_CELLS` sel.

    Awal blok ditarik dalam urutan aliran acak yang sama seperti satu tarikan penuh berbentuk
    (jumlah blok, n_paths): blok demi blok, jalur demi jalur. Memotong tarikan tidak mengubah angka, jadi
    hasil untuk seed yang sama tidak bergantung pada ukuran potongan. `iid` = blok sepanjang 1.
    """
    n = int(r.size)
    equity = np.empty((n_paths, horizon + 1), dtype=float)
    equity[:, 0] = 1.0
    state = _PathState(n_paths)
    n_blocks = -(-horizon // block)
    offsets = np.arange(block)
    if n_paths * block <= CHUNK_CELLS:
        group = max(1, CHUNK_CELLS // (n_paths * block))  # baris blok per potongan, semua jalur
        for b0 in range(0, n_blocks, group):
            g = min(group, n_blocks - b0)
            starts = rng.integers(0, n, size=(g, n_paths)).T
            t0 = b0 * block
            k = min(g * block, horizon - t0)
            index = ((starts[:, :, None] + offsets) % n).reshape(n_paths, g * block)[:, :k]
            _process(r[index], equity, state, slice(0, n_paths), t0)
    else:
        piece = max(1, CHUNK_CELLS // block)  # jalur per potongan, satu baris blok
        for b in range(n_blocks):
            t0 = b * block
            k = min(block, horizon - t0)
            for p0 in range(0, n_paths, piece):
                p1 = min(p0 + piece, n_paths)
                first = rng.integers(0, n, size=p1 - p0)
                index = (first[:, None] + offsets[:k]) % n
                _process(r[index], equity, state, slice(p0, p1), t0)
    final = (equity[:, -1] - 1.0) * 100.0
    return equity, final, state.max_dd * 100.0, state.best


def simulate(
    returns: Iterable[float] | np.ndarray,
    *,
    n_paths: int = 10_000,
    seed: int = 0,
    method: Method = "iid",
    block: int | None = None,
    horizon: int | None = None,
) -> MonteCarloResult:
    """Simulasikan `n_paths` kurva modal majemuk dari return trade (pecahan, mis. hasil `trade_returns`).

    `horizon` = jumlah trade per jalur (bawaan: sama dengan jumlah trade asli). `block` hanya untuk
    `method="block"` (bawaan `default_block`); blok = panjang deret dan horizon = n memberi rotasi deret asli.
    Acakan dibuat urut menurut nomor trade, jadi trade ke-k suatu jalur tidak berubah bila horizon diperpanjang.
    """
    r = _clean_returns(returns)
    n = int(r.size)
    if isinstance(n_paths, bool) or not isinstance(n_paths, int) or n_paths < 1:
        raise ValueError("n_paths harus bilangan bulat >= 1.")
    h = n if horizon is None else horizon
    if isinstance(h, bool) or not isinstance(h, int) or h < 1:
        raise ValueError("horizon harus bilangan bulat >= 1.")
    if n_paths * h > MAX_CELLS:
        raise ValueError(
            f"n_paths x horizon = {n_paths * h:,} melebihi batas {MAX_CELLS:,}. Kurangi jumlah jalur atau horizon."
        )
    if method not in ("iid", "block"):
        raise ValueError("method harus 'iid' atau 'block'.")
    if method == "iid":
        used_block = 1
    else:
        used_block = default_block(n) if block is None else block
        if isinstance(used_block, bool) or not isinstance(used_block, int) or not 1 <= used_block <= n:
            raise ValueError(f"block harus bilangan bulat antara 1 dan jumlah trade ({n}).")
    rng = np.random.default_rng(seed)
    equity, final, max_dd, streak = _simulate_paths(r, n_paths, h, used_block, rng)
    return MonteCarloResult(
        equity=equity,
        final_return_pct=final,
        max_drawdown_pct=max_dd,
        longest_losing_streak=streak,
        method=method,
        block=used_block,
        seed=int(seed),
        n_trades=n,
        horizon=h,
    )


def actual_path(returns: Iterable[float] | np.ndarray) -> dict[str, float]:
    """Angka jalur asli (urutan trade sebenarnya) dengan hitungan yang sama seperti jalur simulasi.

    Hasilnya bisa langsung dipakai sebagai `actual` di `summary`.
    """
    r = _clean_returns(returns)
    equity = np.empty((1, r.size + 1), dtype=float)
    equity[:, 0] = 1.0
    state = _PathState(1)
    _process(r[None, :], equity, state, slice(0, 1), 0)
    final = (equity[:, -1] - 1.0) * 100.0
    max_dd, streak = state.max_dd * 100.0, state.best
    return {
        "final_return_pct": float(final[0]),
        "max_drawdown_pct": float(max_dd[0]),
        "longest_losing_streak": float(streak[0]),
    }


def _percentile_rank(values: np.ndarray, x: float) -> float:
    """Persentil letak x di antara jalur (0-100); nilai kembar dihitung setengah.

    Kembar memakai toleransi relatif 1e-9 (plus 1e-12 mutlak untuk nilai sekitar 0), karena hasil yang sama
    secara matematis (mis. semua rotasi trade punya hasil akhir sama) bisa beda di digit terakhir akibat
    urutan perkalian. Nilai kembar tidak ikut dihitung sebagai "lebih kecil".
    """
    equal_mask = np.isclose(values, x, rtol=RANK_RTOL, atol=RANK_ATOL)
    less = np.count_nonzero((values < x) & ~equal_mask)
    equal = np.count_nonzero(equal_mask)
    return float((less + 0.5 * equal) / values.size * 100.0)


def summary(
    result: MonteCarloResult,
    *,
    dd_limit_pct: float | None,
    loss_streak_limit: int | None,
    actual: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Ringkasan siap pakai (tipe sederhana: float, int, dict, list).

    Kunci: `percentiles` {metrik: {"5": .., ..., "95": ..}}, `prob_loss_pct` (hasil akhir <= 0),
    `prob_dd_limit_pct` (drawdown terdalam >= `dd_limit_pct`, sama seperti kill switch yang aktif di batas),
    `prob_streak_limit_pct` (rugi beruntun >= `loss_streak_limit`), `actual_rank` {metrik: persentil} bila
    `actual` diberikan (kunci sama dengan `actual_path`; kunci yang tidak ada dilewati). Semua peluang dalam persen.
    Batas None berarti tidak tercatat: peluang terkait tidak dihitung dan hasilnya None.
    """
    if dd_limit_pct is not None and not (math.isfinite(dd_limit_pct) and dd_limit_pct > 0):
        raise ValueError("dd_limit_pct harus angka lebih dari 0 (persen).")
    if loss_streak_limit is not None and (
        isinstance(loss_streak_limit, bool) or not isinstance(loss_streak_limit, int) or loss_streak_limit < 1
    ):
        raise ValueError("loss_streak_limit harus bilangan bulat >= 1.")
    series = {
        "final_return_pct": result.final_return_pct,
        "max_drawdown_pct": result.max_drawdown_pct,
        "longest_losing_streak": result.longest_losing_streak.astype(float),
    }
    percentiles = {
        name: {str(q): float(v) for q, v in zip(QUANTILES, np.percentile(values, QUANTILES), strict=True)}
        for name, values in series.items()
    }
    out: dict[str, Any] = {
        "n_paths": result.n_paths,
        "n_trades": result.n_trades,
        "horizon": result.horizon,
        "method": result.method,
        "block": result.block,
        "seed": result.seed,
        "dd_limit_pct": None if dd_limit_pct is None else float(dd_limit_pct),
        "loss_streak_limit": loss_streak_limit,
        "percentiles": percentiles,
        "mean_final_return_pct": float(np.mean(result.final_return_pct)),
        "prob_loss_pct": float(np.mean(result.final_return_pct <= 0.0) * 100.0),
        "prob_dd_limit_pct": None
        if dd_limit_pct is None
        else float(np.mean(result.max_drawdown_pct >= dd_limit_pct - 1e-9) * 100.0),
        "prob_streak_limit_pct": None
        if loss_streak_limit is None
        else float(np.mean(result.longest_losing_streak >= loss_streak_limit) * 100.0),
        "actual": None,
        "actual_rank": None,
    }
    if actual is not None:
        used = {k: float(v) for k, v in actual.items() if k in series and math.isfinite(float(v))}
        out["actual"] = used
        out["actual_rank"] = {k: _percentile_rank(series[k], v) for k, v in used.items()}
    return out


def _picks(columns: int, max_points: int) -> np.ndarray:
    """Nomor trade yang digambar: semuanya bila sedikit, kalau tidak `max_points` titik merata (awal dan akhir ikut)."""
    if columns <= max_points:
        return np.arange(columns)
    return np.unique(np.round(np.linspace(0, columns - 1, max_points)).astype(np.int64))


def fan(
    result: MonteCarloResult, quantiles: Sequence[float] = QUANTILES, max_points: int = 200
) -> dict[str, list[float]]:
    """Pita persentil kurva modal per nomor trade, diringkas paling banyak `max_points` titik untuk chart.

    Keluaran: {"trade": [nomor trade, 0 = awal], "p5": [hasil % terhadap modal awal], ...}. Titik pertama dan
    terakhir selalu ikut. Persentil dihitung terpisah di tiap titik, jadi garis p50 bukan satu jalur nyata.
    """
    if isinstance(max_points, bool) or not isinstance(max_points, int) or max_points < 2:
        raise ValueError("max_points harus bilangan bulat >= 2.")
    qs = [float(q) for q in quantiles]
    if not qs or any(not 0.0 <= q <= 100.0 for q in qs):
        raise ValueError("quantiles harus berisi angka 0 sampai 100.")
    picks = _picks(result.horizon + 1, max_points)
    bands = np.percentile(result.equity[:, picks], qs, axis=0)
    out: dict[str, list[float]] = {"trade": [float(p) for p in picks]}
    for q, row in zip(qs, bands, strict=True):
        label = f"p{int(q)}" if q.is_integer() else f"p{q:g}"
        out[label] = [float(v) for v in (row - 1.0) * 100.0]
    return out


DIST_BINS = 24  # perkiraan jumlah batang; lebar batang lalu dibulatkan ke angka yang enak dibaca
DIST_CLIP_PCT = 0.5  # bagian jalur di tiap ujung yang boleh lebih ekstrem dari rentang gambar
SAMPLE_PATHS = 150  # jalur contoh yang digambar; semua jalur tetap dipakai untuk angka
SKEW_SHARE = 0.1  # rata-rata dianggap "tertarik" bila selisihnya dari nilai tengah > 10% lebar separuh tengah


def _nice_step(raw: float) -> float:
    """Lebar batang: 1, 2, 2,5 atau 5 kali pangkat sepuluh, yang pertama tidak lebih kecil dari `raw`."""
    if not (math.isfinite(raw) and raw > 0):
        return 1.0
    power = 10.0 ** math.floor(math.log10(raw))
    for multiple in (1.0, 2.0, 2.5, 5.0):
        if raw <= multiple * power * (1.0 + 1e-9):
            return multiple * power
    return 10.0 * power


def _area(values: np.ndarray) -> dict[str, float] | None:
    """Ringkasan satu area (hijau atau merah): nilai tengah, rata-rata, dan batas separuh tengahnya."""
    if values.size == 0:
        return None
    p25, p50, p75 = (float(v) for v in np.percentile(values, [25, 50, 75]))
    return {"median": p50, "mean": float(np.mean(values)), "p25": p25, "p75": p75}


def distribution(result: MonteCarloResult, bins: int = DIST_BINS) -> dict[str, Any]:
    """Sebaran hasil akhir semua jalur (persen terhadap modal awal), siap digambar sebagai batang mendatar.

    Kegunaan: melihat ke mana jalur berakhir, bukan hanya lima persentilnya. Area hijau = jalur berakhir untung
    (hasil akhir > 0), area merah = berakhir rugi atau impas (<= 0), sama dengan `prob_loss_pct` di `summary`.

    Cara hitung
    - Rentang gambar = persentil 0,5 sampai 99,5 hasil akhir, supaya segelintir jalur ekstrem tidak membuat
      semua batang lain gepeng. Jalur di luar rentang TIDAK dibuang: ia dihitung di batang paling ujung pada
      areanya, dan bagiannya dilaporkan (`clipped_low_pct`, `clipped_high_pct`).
    - Lebar batang dibulatkan (`_nice_step`) dan batas batang adalah kelipatannya, jadi 0% selalu menjadi batas
      batang. Tiap batang murni hijau atau murni merah.
    - Batang memuat nilai yang lebih besar dari batas bawahnya sampai dengan batas atasnya; hasil akhir tepat 0%
      masuk batang merah.

    Keluaran (tipe sederhana): `edges` (batas batang, n+1 angka), `count`, `share_pct`, `positive` (per batang),
    `step`, `n_paths`, `gain_paths`, `loss_paths`, `gain_pct`, `loss_pct`, `gain` dan `loss` (ringkasan area
    atau None bila areanya kosong), `mean`, `median`, `p25`, `p75`, `peak` (batang terpanjang), dan dua angka
    `clipped_*_pct`.
    """
    if isinstance(bins, bool) or not isinstance(bins, int) or bins < 1:
        raise ValueError("bins harus bilangan bulat >= 1.")
    values = np.asarray(result.final_return_pct, dtype=float)
    total = int(values.size)
    gain_mask = values > 0.0
    gains, losses = values[gain_mask], values[~gain_mask]
    low, high = (float(v) for v in np.percentile(values, [DIST_CLIP_PCT, 100.0 - DIST_CLIP_PCT]))
    # Rentang selalu menjangkau 0% bila kedua area berisi, supaya batas hijau dan merah ikut tergambar.
    if losses.size:
        low = min(low, float(losses.max()))
    if gains.size:
        high = max(high, float(gains.min()))
    span = high - low
    step = _nice_step(span / bins if span > 0 else max(abs(low) * 0.1, 0.01))
    first, last = math.floor(low / step), math.ceil(high / step)
    if losses.size:
        first = min(first, -1)
    if gains.size:
        last = max(last, 1)
    if last <= first:
        last = first + 1
    edges = step * np.arange(first, last + 1, dtype=float)
    n_bins = int(edges.size - 1)
    index = np.searchsorted(edges, values, side="left") - 1  # batang (batas bawah, batas atas]
    zero = -first  # jumlah batang merah bila 0% ada di dalam rentang
    if losses.size and gains.size:
        index = np.where(gain_mask, np.clip(index, zero, n_bins - 1), np.clip(index, 0, zero - 1))
    else:
        index = np.clip(index, 0, n_bins - 1)
    count = np.bincount(index, minlength=n_bins)
    share = count / total * 100.0
    positive = [bool(edge >= 0.0) for edge in edges[:-1]] if gains.size else [False] * n_bins
    top = int(np.argmax(count))
    p25, p50, p75 = (float(v) for v in np.percentile(values, [25, 50, 75]))
    return {
        "edges": [float(v) for v in edges],
        "count": [int(v) for v in count],
        "share_pct": [float(v) for v in share],
        "positive": positive,
        "step": float(step),
        "n_paths": total,
        "gain_paths": int(gains.size),
        "loss_paths": int(losses.size),
        "gain_pct": float(gains.size / total * 100.0),
        "loss_pct": float(losses.size / total * 100.0),
        "gain": _area(gains),
        "loss": _area(losses),
        "mean": float(np.mean(values)),
        "median": p50,
        "p25": p25,
        "p75": p75,
        "peak": {
            "low": float(edges[top]),
            "high": float(edges[top + 1]),
            "share_pct": float(share[top]),
            "positive": positive[top],
        },
        "clipped_low_pct": float(np.mean(values < edges[0]) * 100.0),
        "clipped_high_pct": float(np.mean(values > edges[-1]) * 100.0),
    }


def sample_paths(result: MonteCarloResult, n: int = SAMPLE_PATHS, max_points: int = 200) -> dict[str, Any]:
    """Beberapa jalur contoh untuk digambar di belakang pita persentil (hasil % terhadap modal awal).

    Jalur diurutkan menurut hasil akhirnya lalu diambil merata dari yang terendah sampai tertinggi. Dengan begitu
    perbandingan jalur contoh yang berakhir untung dan rugi mengikuti perbandingan semua jalur, tidak bergantung
    pada kebetulan. Nomor trade yang dipakai sama dengan `fan` untuk `max_points` yang sama.

    Keluaran: `trade` (nomor trade), `paths` (daftar jalur, dibulatkan 2 desimal), `positive` (per jalur: berakhir
    untung atau tidak).
    """
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError("n harus bilangan bulat >= 1.")
    if isinstance(max_points, bool) or not isinstance(max_points, int) or max_points < 2:
        raise ValueError("max_points harus bilangan bulat >= 2.")
    picks = _picks(result.horizon + 1, max_points)
    order = np.argsort(result.final_return_pct, kind="stable")
    take = min(n, result.n_paths)
    spots = np.unique(np.round(np.linspace(0, result.n_paths - 1, take)).astype(np.int64))
    rows = order[spots]
    curves = np.round((result.equity[np.ix_(rows, picks)] - 1.0) * 100.0, 2)
    return {
        "trade": [float(p) for p in picks],
        "paths": [[float(v) for v in row] for row in curves],
        "positive": [bool(v > 0.0) for v in result.final_return_pct[rows]],
    }


# ---------------------------------------------------------------------------
# Teks siap tampil (format Indonesia). Tidak menghitung apa pun.
# ---------------------------------------------------------------------------


def _metric_text(name: str, value: Any) -> str:
    if name == "longest_losing_streak":
        return EMPTY if value is None else whole(round(float(value)))
    signed = name == "final_return_pct"
    return percent(value, 2, signed=signed)


def summary_rows(s: Mapping[str, Any]) -> list[dict[str, str]]:
    """Baris tabel persentil: kolom `ukuran`, `p5`..`p95`, dan `asli` (angka urutan sebenarnya bila ada)."""
    actual = s.get("actual") or {}
    rank = s.get("actual_rank") or {}
    rows: list[dict[str, str]] = []
    for name in METRICS:
        values = s["percentiles"][name]
        row = {"ukuran": METRIC_LABELS[name]}
        for q in QUANTILES:
            row[f"p{q}"] = _metric_text(name, values[str(q)])
        if name in actual:
            row["asli"] = f"{_metric_text(name, actual[name])} (persentil {num(rank.get(name), 0)})"
        else:
            row["asli"] = EMPTY
        rows.append(row)
    return rows


def probability_rows(s: Mapping[str, Any]) -> list[dict[str, str]]:
    """Baris peluang: kolom `peristiwa` dan `peluang` (persen jalur)."""
    return [
        {"peristiwa": "Hasil akhir rugi atau impas (<= 0%)", "peluang": percent(s["prob_loss_pct"], 1)},
        {
            "peristiwa": "Drawdown (batas tidak tercatat)"
            if s["dd_limit_pct"] is None
            else f"Drawdown mencapai {percent(s['dd_limit_pct'], 1)} (batas kill switch)",
            "peluang": percent(s["prob_dd_limit_pct"], 1),
        },
        {
            "peristiwa": "Rugi beruntun (batas tidak tercatat)"
            if s["loss_streak_limit"] is None
            else f"Rugi beruntun mencapai {whole(int(s['loss_streak_limit']))} trade",
            "peluang": percent(s["prob_streak_limit_pct"], 1),
        },
    ]


def settings_text(s: Mapping[str, Any]) -> str:
    """Satu kalimat pengaturan simulasi untuk ditampilkan di atas tabel."""
    method = "acak per trade (iid)" if s["method"] == "iid" else f"blok {whole(int(s['block']))} trade berurutan"
    return (
        f"{whole(int(s['n_paths']))} jalur, {whole(int(s['horizon']))} trade per jalur, dari "
        f"{whole(int(s['n_trades']))} trade asli, metode {method}, seed {whole(int(s['seed']))}."
    )


AREA_GAIN, AREA_LOSS, AREA_ALL = "hijau", "merah", ""


def _area_text(share: float, paths: int, total: int, area: Mapping[str, float] | None, ending: str, name: str) -> str:
    if area is None or paths == 0:
        return f"Tidak ada jalur yang {ending}."
    return (
        f"{percent(share, 1)} jalur ({whole(paths)} dari {whole(total)}) {ending}. Nilai tengahnya "
        f"{percent(area['median'], 2, signed=True)}, rata-ratanya {percent(area['mean'], 2, signed=True)}. Separuh "
        f"jalur {name} berakhir di antara {percent(area['p25'], 2, signed=True)} dan "
        f"{percent(area['p75'], 2, signed=True)}."
    )


def edge_text(value: float, step: float) -> str:
    """Batas batang sebagai teks: desimal secukupnya untuk lebar batang itu, dan 0 ditulis tanpa tanda."""
    digits = 0
    while digits < 6 and abs(step * 10**digits - round(step * 10**digits)) > 1e-9:
        digits += 1
    if abs(value) < step * 1e-9:
        return percent(0.0, 0)
    return percent(value, digits, signed=True)


def distribution_rows(d: Mapping[str, Any]) -> list[dict[str, str]]:
    """Analisis sebaran hasil akhir per area, dengan aturan tetap (bukan pendapat, bukan rekomendasi).

    Kegunaan: membaca batang hijau dan merah dalam beberapa kalimat. Semua angka diambil dari `distribution`.
    Kolom `area` = "hijau", "merah", atau "" (baris umum), dipakai layar untuk memberi tanda warna.

    Baris: area hijau, area merah, perbandingan keduanya (termasuk sumbangan tiap area ke rata-rata: bagian jalur
    dikali rata-rata area; jumlah keduanya = rata-rata hasil akhir semua jalur), puncak sebaran (batang
    terpanjang), bentuk sebaran (rata-rata dibanding nilai tengah, ambang `SKEW_SHARE` dari lebar separuh tengah),
    dan catatan jalur di luar rentang gambar bila ada.
    """
    total = int(d["n_paths"])
    gain, loss = d["gain"], d["loss"]
    rows = [
        {
            "area": AREA_GAIN,
            "topik": "Area hijau",
            "isi": _area_text(d["gain_pct"], int(d["gain_paths"]), total, gain, "berakhir untung", "hijau"),
        },
        {
            "area": AREA_LOSS,
            "topik": "Area merah",
            "isi": _area_text(d["loss_pct"], int(d["loss_paths"]), total, loss, "berakhir rugi atau impas", "merah"),
        },
    ]
    if gain is not None and loss is not None:
        ratio = d["gain_paths"] / d["loss_paths"]
        if ratio >= 1.0:
            pair = f"Untuk tiap 1 jalur merah ada {num(ratio, 1)} jalur hijau."
        else:
            pair = f"Untuk tiap 1 jalur hijau ada {num(1.0 / ratio, 1)} jalur merah."
        from_gain = d["gain_pct"] / 100.0 * gain["mean"]
        from_loss = d["loss_pct"] / 100.0 * loss["mean"]
        rows.append(
            {
                "area": AREA_ALL,
                "topik": "Perbandingan",
                "isi": f"{pair} Rata-rata hasil akhir semua jalur {percent(d['mean'], 2, signed=True)}: area hijau "
                f"menyumbang {num(from_gain, 2, signed=True)} poin persen dan area merah "
                f"{num(from_loss, 2, signed=True)} poin persen (bagian jalur dikali rata-rata areanya).",
            }
        )
    peak = d["peak"]
    rows.append(
        {
            "area": AREA_GAIN if peak["positive"] else AREA_LOSS,
            "topik": "Puncak sebaran",
            "isi": f"Batang terpanjang ada di hasil akhir {edge_text(peak['low'], d['step'])} sampai "
            f"{edge_text(peak['high'], d['step'])}, memuat {percent(peak['share_pct'], 1)} jalur. Di sinilah "
            f"jalur paling sering berakhir, di area {'hijau' if peak['positive'] else 'merah'}.",
        }
    )
    middle = d["p75"] - d["p25"]
    gap = d["mean"] - d["median"]
    both = f"Rata-rata {percent(d['mean'], 2, signed=True)}, nilai tengah {percent(d['median'], 2, signed=True)}."
    if middle > 0 and gap > SKEW_SHARE * middle:
        shape = (
            f"{both} Rata-rata di atas nilai tengah: ekor atas lebih panjang, segelintir jalur yang sangat untung "
            "menarik rata-rata naik. Nilai tengah lebih mewakili jalur yang biasa."
        )
    elif middle > 0 and gap < -SKEW_SHARE * middle:
        shape = (
            f"{both} Rata-rata di bawah nilai tengah: ekor bawah lebih panjang, segelintir jalur yang sangat rugi "
            "menarik rata-rata turun."
        )
    else:
        shape = f"{both} Keduanya berdekatan: sebaran kira-kira setangkup di kedua sisi nilai tengah."
    rows.append({"area": AREA_ALL, "topik": "Bentuk sebaran", "isi": shape})
    if d["clipped_low_pct"] > 0 or d["clipped_high_pct"] > 0:
        rows.append(
            {
                "area": AREA_ALL,
                "topik": "Di luar gambar",
                "isi": f"{percent(d['clipped_high_pct'], 2)} jalur berakhir di atas rentang gambar dan "
                f"{percent(d['clipped_low_pct'], 2)} di bawahnya. Jalur itu tetap dihitung, di batang paling ujung "
                "areanya.",
            }
        )
    return rows


MIN_TRADES_NOTE = 30  # di bawah ini kesimpulan menyebut jumlah trade terlalu sedikit
RANK_LOW, RANK_HIGH = 25.0, 75.0  # batas "lebih ringan" dan "lebih berat" untuk letak urutan asli
OFTEN_PCT, RARE_PCT = 50.0, 5.0  # batas kata "lebih sering daripada tidak" dan "jarang"


def _limit_text(label: str, limit: str | None, prob: float | None) -> str:
    """Kalimat batas penghentian. Batas yang tidak tercatat disebut apa adanya, bukan dianggap peluang nol."""
    if limit is None or prob is None:
        return f"{label} tidak tercatat di catatan ini, jadi peluangnya tidak dihitung."
    tail = ""
    if prob >= OFTEN_PCT:
        tail = ": lebih sering tercapai daripada tidak"
    elif prob < RARE_PCT:
        tail = ": jarang"
    return f"{label} {limit} tercapai di {percent(prob, 1)} jalur{tail}."


def conclusion(s: Mapping[str, Any], *, feasible: bool) -> dict[str, Any]:
    """Kesimpulan singkat dari ringkasan simulasi, dengan aturan tetap (bukan pendapat, bukan rekomendasi).

    Kegunaan: membaca tabel persentil dan peluang dalam beberapa kalimat. Semua angka diambil dari `summary`;
    tidak ada hitungan baru. `feasible` = strategi lolos checklist; bila tidak, kalimat inti menyebutnya supaya
    angka positif tidak terbaca sebagai bukti untung.

    Aturan kalimat inti (dipilih yang pertama cocok):
    1. P95 hasil akhir <= 0: hampir semua jalur rugi.
    2. Peluang rugi atau impas >= 50%: lebih banyak jalur rugi daripada untung.
    3. P5 hasil akhir <= 0: kebanyakan jalur positif, sebagian tetap rugi.
    4. Selain itu: jalur buruk (P5) pun masih positif.

    Letak urutan asli memakai persentil drawdown-nya di antara jalur: <= 25 lebih ringan dari kebanyakan
    susunan, >= 75 lebih berat, di antaranya biasa.

    Hasil: `{"headline": str, "rows": [{"topik": str, "isi": str}, ...]}`.
    """
    final = s["percentiles"]["final_return_pct"]
    dd = s["percentiles"]["max_drawdown_pct"]
    streak = s["percentiles"]["longest_losing_streak"]
    p5, p50, p95 = (percent(final[q], 2, signed=True) for q in ("5", "50", "95"))
    loss = percent(s["prob_loss_pct"], 1)
    if final["95"] <= 0:
        headline = f"Hampir semua jalur berakhir rugi: jalur yang paling beruntung sekalipun (P95) hanya {p95}."
    elif s["prob_loss_pct"] >= OFTEN_PCT:
        headline = f"Lebih banyak jalur yang rugi daripada yang untung: {loss} jalur berakhir rugi atau impas."
    elif final["5"] <= 0:
        headline = f"Kebanyakan jalur berakhir positif, tetapi {loss} jalur tetap berakhir rugi atau impas."
    else:
        headline = f"Di simulasi ini jalur yang buruk sekalipun (P5) masih berakhir positif ({p5})."
    if feasible:
        headline += " Simulasi hanya mengacak trade masa lalu dan tidak menjamin hasil ke depan."
    else:
        headline += " Strategi ini belum dinyatakan layak, jadi tidak ada angka di sini yang menjadi bukti untung."

    dd_limit = None if s["dd_limit_pct"] is None else percent(s["dd_limit_pct"], 1)
    streak_limit = None if s["loss_streak_limit"] is None else f"{whole(int(s['loss_streak_limit']))} trade"
    rows = [
        {
            "topik": "Hasil akhir",
            "isi": f"Nilai tengah {p50}. Sembilan dari sepuluh jalur berakhir di antara {p5} dan {p95}. "
            f"{loss} jalur berakhir rugi atau impas.",
        },
        {
            "topik": "Drawdown terdalam",
            "isi": f"Nilai tengah {percent(dd['50'], 2)}; satu dari dua puluh jalur turun {percent(dd['95'], 2)} "
            f"atau lebih. {_limit_text('Batas kill switch', dd_limit, s['prob_dd_limit_pct'])}",
        },
        {
            "topik": "Rugi beruntun",
            "isi": f"Nilai tengah {_metric_text('longest_losing_streak', streak['50'])} trade; satu dari dua puluh "
            f"jalur mencapai {_metric_text('longest_losing_streak', streak['95'])} trade atau lebih. "
            f"{_limit_text('Batas rugi beruntun', streak_limit, s['prob_streak_limit_pct'])}",
        },
    ]
    actual = (s.get("actual") or {}).get("max_drawdown_pct")
    rank = (s.get("actual_rank") or {}).get("max_drawdown_pct")
    if actual is not None and rank is not None:
        seen = f"Drawdown urutan asli {percent(actual, 2)}"
        if rank <= RANK_LOW:
            text = (
                f"{seen}, lebih dangkal daripada {percent(100.0 - rank, 0)} jalur. Urutan historisnya lebih ringan "
                "daripada kebanyakan susunan lain, jadi drawdown yang lebih dalam wajar terjadi."
            )
        elif rank >= RANK_HIGH:
            text = (
                f"{seen}, lebih dalam daripada {percent(rank, 0)} jalur. Urutan historisnya lebih berat daripada "
                "kebanyakan susunan lain."
            )
        else:
            text = f"{seen}, di tengah sebaran (persentil {num(rank, 0)}). Urutan historisnya tidak istimewa."
        rows.append({"topik": "Urutan asli", "isi": text})
    notes = []
    if int(s["n_trades"]) < MIN_TRADES_NOTE:
        notes.append(f"Hanya {whole(int(s['n_trades']))} trade: angka di atas belum bisa dipegang.")
    if s["method"] == "iid":
        notes.append(
            "Metode per trade memutus kaitan antartrade. Bila rugi cenderung datang berkelompok, risiko "
            "sebenarnya bisa lebih besar; bandingkan dengan metode blok."
        )
    else:
        notes.append(
            f"Metode blok menjaga rentetan sepanjang {whole(int(s['block']))} trade; rentetan yang lebih panjang "
            "dari itu tetap terputus."
        )
    rows.append({"topik": "Catatan", "isi": " ".join(notes)})
    return {"headline": headline, "rows": rows}
