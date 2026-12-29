"""Risk engine dasar (M3): satu pintu yang memutuskan boleh tidaknya sebuah order dan berapa ukurannya.

Engine ini tidak mengirim order dan tidak membuka koneksi. Ia hanya menerima keadaan akun dan niat order,
lalu mengembalikan `RiskDecision`. Backtest (M4) dan live engine (M6) memanggil engine yang sama, sehingga
aturan risikonya identik di kedua tempat.

Urutan pemakaian per candle tutup:

    engine.observe(account)                    # perbarui ekuitas, cek batas rugi harian dan drawdown
    decision = engine.evaluate(intent, account)
    engine.record_entry(time_ms)               # setelah order pembuka benar-benar terisi
    engine.record_exit(time_ms, pnl)           # setelah posisi tertutup; pnl bersih sesudah biaya

Aturan dasarnya: order yang mengurangi posisi (reduce-only) selalu diizinkan, juga saat kill switch aktif,
supaya posisi selalu bisa ditutup. Yang diblokir hanya order pembuka posisi.
"""

from __future__ import annotations

import json
import math
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from ..._1_data_n_research.features.incremental.batch import DAY_MS, HOUR_MS
from . import models as m
from .models import AccountState, OrderIntent, RiskConfig, RiskDecision, SymbolFilters
from .sizing import floor_to_step, loss_per_unit, stop_fraction

STATE_VERSION = 1
RESET_WORD = "RESET"
MANUAL = "MANUAL"
MAX_DRAWDOWN = "MAX_DRAWDOWN"
KILL_FILE = "KILL_FILE"
_EPS = 1e-12


class RiskTimeError(ValueError):
    """Waktu yang masuk lebih awal dari yang sudah diproses. Engine hanya menerima waktu yang maju."""


@dataclass
class RiskState:
    """Keadaan berjalan engine. Seluruhnya bisa disimpan sebagai JSON."""

    last_time_ms: int | None = None
    last_equity: float | None = None
    session_id: int | None = None
    session_start_equity: float | None = None
    peak_equity: float | None = None
    trades_in_session: int = 0
    consecutive_losses: int = 0
    halt_reasons: list[str] = field(default_factory=list)
    kill_active: bool = False
    kill_reason: str = ""
    kill_detail: str = ""
    kill_time_ms: int | None = None


@dataclass(frozen=True)
class RiskStatus:
    """Ringkasan keadaan risiko untuk ditampilkan atau dicatat.

    Args:
        can_open: True = order pembuka posisi masih mungkin disetujui.
        blocks: Kode alasan yang sedang memblokir order pembuka.
        session_pnl: Perubahan ekuitas sejak awal session (mata uang kuotasi).
        session_pnl_fraction: `session_pnl` dibagi ekuitas awal session.
        drawdown_fraction: Turun berapa dari puncak ekuitas (0.05 = 5%).
        daily_loss_room: Sisa rugi yang masih boleh terjadi di session ini (mata uang kuotasi).
    """

    time_ms: int | None
    equity: float | None
    session_id: int | None
    session_start_equity: float | None
    peak_equity: float | None
    session_pnl: float
    session_pnl_fraction: float
    drawdown_fraction: float
    daily_loss_room: float
    trades_in_session: int
    consecutive_losses: int
    can_open: bool
    blocks: tuple[str, ...]
    kill_active: bool
    kill_reason: str
    kill_detail: str

    def to_dict(self) -> dict[str, Any]:
        """Ringkasan sebagai dict biasa."""
        out = asdict(self)
        out["blocks"] = list(self.blocks)
        return out


def _finite(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _valid_time(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


class RiskEngine:
    """Penjaga risiko: ukuran posisi, batas rugi harian, batas posisi, dan kill switch.

    Args:
        config: Aturan risiko. Kosong = bawaan `RiskConfig()`.
        filters: Aturan ukuran order per simbol dari bursa. Simbol tanpa aturan ditolak.
        kill_file: Bila diisi dan file itu ada, kill switch dianggap aktif. Berguna sebagai tombol darurat
            dari luar proses: cukup buat file kosong di alamat itu.
    """

    def __init__(
        self,
        config: RiskConfig | None = None,
        filters: Mapping[str, SymbolFilters] | None = None,
        *,
        kill_file: str | Path | None = None,
    ) -> None:
        self.config = config or RiskConfig()
        self.filters: dict[str, SymbolFilters] = dict(filters or {})
        self.kill_file = Path(kill_file) if kill_file is not None else None
        self.state = RiskState()

    # ------------------------------------------------------------------ waktu dan session
    def session_id(self, time_ms: int) -> int:
        """Nomor session untuk sebuah waktu. Rumusnya sama dengan `session_ids` di indikator M2."""
        return (time_ms - self.config.session_start_utc_hour * HOUR_MS) // DAY_MS

    def _advance(self, time_ms: int, equity: float | None = None) -> None:
        """Majukan jam engine dan pindah session bila perlu."""
        if not _valid_time(time_ms):
            raise ValueError(f"time_ms harus bilangan bulat milidetik epoch, dapat {time_ms!r}")
        state = self.state
        if state.last_time_ms is not None and time_ms < state.last_time_ms:
            raise RiskTimeError(f"Waktu mundur: {time_ms} lebih awal dari {state.last_time_ms}")
        session = self.session_id(time_ms)
        if state.session_id is None:
            state.session_id = session
            state.session_start_equity = equity
        elif session > state.session_id:
            # Ekuitas awal session = ekuitas terakhir session sebelumnya bila pengamatannya bersambung.
            carried = state.last_equity if session == state.session_id + 1 else None
            state.session_start_equity = carried if carried is not None else equity
            if state.session_start_equity is None:
                state.session_start_equity = state.last_equity
            state.session_id = session
            state.trades_in_session = 0
            state.consecutive_losses = 0
            state.halt_reasons = []
        elif state.session_start_equity is None and equity is not None:
            state.session_start_equity = equity
        state.last_time_ms = time_ms

    # ------------------------------------------------------------------ pengamatan
    def observe(self, account: AccountState) -> RiskStatus:
        """Catat ekuitas terbaru lalu periksa batas rugi harian dan drawdown.

        Dipanggil tiap candle tutup, juga saat tidak ada niat order, supaya batas tetap terpantau.
        """
        if not _finite(account.equity):
            raise ValueError(f"equity bukan angka yang sah: {account.equity!r}")
        equity = float(account.equity)
        self._advance(account.time_ms, equity)
        state = self.state
        state.last_equity = equity
        if state.peak_equity is None or equity > state.peak_equity:
            state.peak_equity = equity
        start = state.session_start_equity
        if start is not None and start > 0 and (equity - start) / start <= -self.config.daily_loss_limit + _EPS:
            self._halt(m.DAILY_LOSS_LIMIT)
        peak = state.peak_equity
        if peak is not None and peak > 0 and not state.kill_active:
            drawdown = (peak - equity) / peak
            if drawdown >= self.config.max_drawdown - _EPS:
                detail = f"Ekuitas {equity:.2f} turun {drawdown:.2%} dari puncak {peak:.2f}"
                self._trip(MAX_DRAWDOWN, detail, account.time_ms)
        return self.status()

    def record_cash_flow(self, time_ms: int, amount: float) -> None:
        """Catat setoran (positif) atau penarikan (negatif) supaya tidak terbaca sebagai untung atau rugi."""
        if not _finite(amount):
            raise ValueError(f"amount bukan angka yang sah: {amount!r}")
        self._advance(time_ms)
        state = self.state
        for name in ("last_equity", "session_start_equity", "peak_equity"):
            value = getattr(state, name)
            if value is not None:
                setattr(state, name, value + float(amount))

    def record_entry(self, time_ms: int) -> None:
        """Catat satu posisi baru yang benar-benar terisi (menambah hitungan trade session)."""
        self._advance(time_ms)
        self.state.trades_in_session += 1

    def record_exit(self, time_ms: int, pnl: float) -> None:
        """Catat hasil satu trade yang sudah tertutup. `pnl` bersih sesudah biaya; negatif = rugi."""
        if not _finite(pnl):
            raise ValueError(f"pnl bukan angka yang sah: {pnl!r}")
        self._advance(time_ms)
        state = self.state
        if pnl < 0:
            state.consecutive_losses += 1
            if state.consecutive_losses >= self.config.max_consecutive_losses:
                self._halt(m.MAX_CONSECUTIVE_LOSSES)
        else:
            state.consecutive_losses = 0

    def _halt(self, reason: str) -> None:
        """Hentikan order pembuka sampai session berikutnya. Tiap alasan dicatat sekali."""
        if reason not in self.state.halt_reasons:
            self.state.halt_reasons.append(reason)

    # ------------------------------------------------------------------ kill switch
    def _trip(self, reason: str, detail: str, time_ms: int | None) -> None:
        state = self.state
        if state.kill_active:
            return
        state.kill_active = True
        state.kill_reason = reason
        state.kill_detail = detail
        state.kill_time_ms = time_ms

    def trip_kill_switch(self, detail: str = "", time_ms: int | None = None) -> None:
        """Aktifkan kill switch secara manual. Order pembuka ditolak sampai `reset_kill_switch`."""
        if time_ms is not None:
            self._advance(time_ms)
        self._trip(MANUAL, detail or "Diaktifkan manual", time_ms)

    def reset_kill_switch(self, confirm: str) -> None:
        """Matikan kill switch. `confirm` harus persis "RESET" supaya tidak terpanggil tanpa sengaja.

        Puncak ekuitas dipasang ulang ke ekuitas terakhir; tanpa itu drawdown langsung memicu kill switch lagi.
        File kill (bila dipakai) harus dihapus dulu oleh pemilik.
        """
        if confirm != RESET_WORD:
            raise ValueError(f'Reset kill switch ditolak: confirm harus persis "{RESET_WORD}"')
        if self._kill_file_present():
            raise ValueError(f"File kill masih ada di {self.kill_file}. Hapus dulu file itu.")
        state = self.state
        state.kill_active = False
        state.kill_reason = ""
        state.kill_detail = ""
        state.kill_time_ms = None
        if state.last_equity is not None:
            state.peak_equity = state.last_equity

    def _kill_file_present(self) -> bool:
        return self.kill_file is not None and self.kill_file.exists()

    @property
    def kill_active(self) -> bool:
        """True bila kill switch aktif, baik dari engine maupun dari file kill."""
        return self.state.kill_active or self._kill_file_present()

    # ------------------------------------------------------------------ ringkasan
    def _blocks(self) -> tuple[str, ...]:
        state = self.state
        blocks: list[str] = []
        if self.kill_active:
            blocks.append(m.KILL_SWITCH)
        blocks.extend(state.halt_reasons)
        if state.trades_in_session >= self.config.max_trades_per_session:
            blocks.append(m.MAX_TRADES_PER_SESSION)
        return tuple(blocks)

    def _daily_loss_room(self) -> float:
        state = self.state
        if state.session_start_equity is None or state.last_equity is None:
            return 0.0
        room = state.session_start_equity * self.config.daily_loss_limit + (
            state.last_equity - state.session_start_equity
        )
        return max(room, 0.0)

    def status(self) -> RiskStatus:
        """Ringkasan keadaan risiko saat ini."""
        state = self.state
        equity, start, peak = state.last_equity, state.session_start_equity, state.peak_equity
        session_pnl = equity - start if equity is not None and start is not None else 0.0
        blocks = self._blocks()
        kill_file = self._kill_file_present() and not state.kill_active
        return RiskStatus(
            time_ms=state.last_time_ms,
            equity=equity,
            session_id=state.session_id,
            session_start_equity=start,
            peak_equity=peak,
            session_pnl=session_pnl,
            session_pnl_fraction=session_pnl / start if start else 0.0,
            drawdown_fraction=(peak - equity) / peak if peak and equity is not None else 0.0,
            daily_loss_room=self._daily_loss_room(),
            trades_in_session=state.trades_in_session,
            consecutive_losses=state.consecutive_losses,
            can_open=not blocks,
            blocks=blocks,
            kill_active=self.kill_active,
            kill_reason=KILL_FILE if kill_file else state.kill_reason,
            kill_detail=f"File kill ada di {self.kill_file}" if kill_file else state.kill_detail,
        )

    # ------------------------------------------------------------------ keputusan
    def _reject(self, intent: OrderIntent, reasons: list[str]) -> RiskDecision:
        unique = tuple(dict.fromkeys(reasons))
        return RiskDecision(
            approved=False,
            time_ms=intent.time_ms,
            symbol=intent.symbol,
            side=intent.side,
            reduce_only=intent.reduce_only,
            strategy_id=intent.strategy_id,
            reasons=unique,
            messages=tuple(m.REASON_TEXT[code] for code in unique),
        )

    def evaluate(self, intent: OrderIntent, account: AccountState) -> RiskDecision:
        """Putuskan sebuah niat order: disetujui dengan ukuran tertentu, atau ditolak beserta alasannya.

        Memanggil `observe(account)` lebih dulu, jadi batas rugi harian dan drawdown selalu memakai ekuitas
        terbaru. Tidak mengirim order. Masukan yang rusak (NaN, sisi tidak dikenal) ditolak, bukan ditebak.
        """
        if (
            intent.side not in m.SIDES
            or not intent.symbol
            or not _valid_time(intent.time_ms)
            or not _valid_time(account.time_ms)
            or not _finite(account.equity)
            or not _finite(intent.entry_price)
            or intent.entry_price <= 0
        ):
            return self._reject(intent, [m.INVALID_INPUT])
        self.observe(account)
        if intent.reduce_only:
            return self._evaluate_reduce(intent, account)
        return self._evaluate_entry(intent, account)

    def _evaluate_reduce(self, intent: OrderIntent, account: AccountState) -> RiskDecision:
        position = account.position(intent.symbol)
        if position is None or position.side == intent.side:
            return self._reject(intent, [m.NO_POSITION_TO_REDUCE])
        held = Decimal(repr(abs(float(position.qty))))
        qty = held
        if intent.qty is not None:
            if not _finite(intent.qty) or intent.qty <= 0:
                return self._reject(intent, [m.INVALID_INPUT])
            if intent.qty < float(held):
                rules = self.filters.get(intent.symbol)
                if rules is None:
                    return self._reject(intent, [m.NO_SYMBOL_FILTERS])
                qty = floor_to_step(intent.qty, rules.step_size, offset=rules.min_qty)
                if qty <= 0 or qty < rules.min_qty:
                    return self._reject(intent, [m.BELOW_MIN_QTY])
        equity = float(account.equity)
        remaining = sum(item.notional for item in account.open_positions()) - float(qty) * (
            position.notional / abs(position.qty)
        )
        return RiskDecision(
            approved=True,
            time_ms=intent.time_ms,
            symbol=intent.symbol,
            side=intent.side,
            qty=float(qty),
            qty_text=format(qty.normalize(), "f"),
            notional=float(qty) * float(intent.entry_price),
            leverage_after=max(remaining, 0.0) / equity if equity > 0 else 0.0,
            bound_by=m.BOUND_REDUCE_ONLY,
            reduce_only=True,
            strategy_id=intent.strategy_id,
        )

    def _evaluate_entry(self, intent: OrderIntent, account: AccountState) -> RiskDecision:
        config = self.config
        reasons: list[str] = list(self._blocks())
        equity = float(account.equity)
        entry = float(intent.entry_price)
        if equity <= 0:
            reasons.append(m.NO_EQUITY)

        stop = intent.stop_price
        stop_ok = False
        if stop is None or not _finite(stop) or stop <= 0:
            reasons.append(m.INVALID_INPUT)
        elif (intent.side == "LONG" and stop >= entry) or (intent.side == "SHORT" and stop <= entry):
            reasons.append(m.INVALID_STOP)
        elif stop_fraction(entry, stop) < config.min_stop_fraction - _EPS:
            reasons.append(m.STOP_TOO_TIGHT)
        else:
            stop_ok = True

        positions = account.open_positions()
        if any(not _finite(item.qty) or not _finite(item.notional) for item in positions):
            return self._reject(intent, [*reasons, m.INVALID_INPUT])
        held = account.position(intent.symbol)
        if held is not None and held.side != intent.side:
            reasons.append(m.OPPOSITE_POSITION)
        if held is None and len({item.symbol for item in positions}) >= config.max_open_positions:
            reasons.append(m.MAX_OPEN_POSITIONS)

        rules = self.filters.get(intent.symbol)
        if rules is None:
            reasons.append(m.NO_SYMBOL_FILTERS)
        if reasons or rules is None or not stop_ok or stop is None:
            return self._reject(intent, reasons)

        unit_loss = loss_per_unit(
            intent.side, entry, float(stop), fee_rate=config.fee_rate, slippage_rate=config.slippage_rate
        )
        total_notional = sum(item.notional for item in positions)
        symbol_notional = held.notional if held is not None else 0.0
        candidates: list[tuple[str, float]] = [
            (m.BOUND_RISK, equity * config.risk_per_trade / unit_loss),
            (m.BOUND_DAILY_BUDGET, self._daily_loss_room() / unit_loss),
            (m.BOUND_LEVERAGE, (config.max_leverage * equity - total_notional) / entry),
            (m.BOUND_SYMBOL_LEVERAGE, (config.symbol_leverage * equity - symbol_notional) / entry),
        ]
        if rules.max_qty is not None:
            candidates.append((m.BOUND_MAX_QTY, float(rules.max_qty)))
        bound_by, raw_qty = min(candidates, key=lambda item: item[1])
        if raw_qty <= 0:
            return self._reject(intent, [m.NO_RISK_BUDGET if bound_by == m.BOUND_DAILY_BUDGET else m.LEVERAGE_FULL])

        qty = floor_to_step(raw_qty, rules.step_size, offset=rules.min_qty)
        if qty <= 0 or qty < rules.min_qty:
            return self._reject(intent, [m.BELOW_MIN_QTY])
        notional = float(qty) * entry
        if Decimal(repr(notional)) < rules.min_notional:
            return self._reject(intent, [m.BELOW_MIN_NOTIONAL])
        risk_amount = float(qty) * unit_loss
        return RiskDecision(
            approved=True,
            time_ms=intent.time_ms,
            symbol=intent.symbol,
            side=intent.side,
            qty=float(qty),
            qty_text=format(qty.normalize(), "f"),
            notional=notional,
            risk_amount=risk_amount,
            risk_fraction=risk_amount / equity,
            leverage_after=(total_notional + notional) / equity,
            bound_by=bound_by,
            strategy_id=intent.strategy_id,
        )

    # ------------------------------------------------------------------ simpan dan muat
    def state_dict(self) -> dict[str, Any]:
        """Keadaan engine, bisa disimpan sebagai JSON. Aturan ikut dicatat sebagai jejak, bukan untuk dimuat."""
        return {"version": STATE_VERSION, "state": asdict(self.state), "config": self.config.to_dict()}

    def load_state_dict(self, payload: Mapping[str, Any]) -> None:
        """Pulihkan keadaan dari `state_dict`. Kill switch yang aktif saat disimpan tetap aktif."""
        if payload.get("version") != STATE_VERSION:
            raise ValueError(f"Versi keadaan {payload.get('version')} tidak didukung (yang didukung {STATE_VERSION}).")
        saved = payload.get("state")
        if not isinstance(saved, Mapping):
            raise ValueError("Keadaan tersimpan tidak memuat bagian 'state'.")
        known = set(RiskState.__dataclass_fields__)
        if set(saved) != known:
            raise ValueError("Isi keadaan tersimpan tidak cocok dengan versi engine ini.")
        self.state = RiskState(**dict(saved))

    def save(self, path: str | Path) -> None:
        """Simpan keadaan ke file JSON secara atomik (tulis ke file sementara lalu ganti nama)."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(target.name + ".tmp")
        temp.write_text(json.dumps(self.state_dict(), indent=2), encoding="utf-8")
        os.replace(temp, target)

    def load(self, path: str | Path) -> None:
        """Muat keadaan dari file JSON hasil `save`."""
        self.load_state_dict(json.loads(Path(path).read_text(encoding="utf-8")))


__all__ = [
    "KILL_FILE",
    "MANUAL",
    "MAX_DRAWDOWN",
    "RESET_WORD",
    "STATE_VERSION",
    "RiskEngine",
    "RiskState",
    "RiskStatus",
    "RiskTimeError",
]
