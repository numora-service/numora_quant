"""
io/binance_real.py - Client REST bertanda tangan untuk AKUN ASLI (uang sungguhan) Binance USD-M Futures.

Pemilik memberi izin eksplisit untuk order uang asli lewat tiket order MANUAL pada 2 Jan 2027 (lihat
`docs/PROGRESS.md`). Izin itu hanya untuk order yang diklik pemilik sendiri di halaman Execution. Strategi dan
engine sesi (`scripts/run_live.py`) TIDAK memakai kelas ini dan tetap tidak pernah mengirim order sungguhan.

Pagar yang dipasang di sini:

- Kelas hanya bisa dibuat bila environment variable `NUMORA_REAL_MONEY` bernilai persis `1` di mesin pemilik.
  Tanpa itu `RealMoneyClient` menolak dibuat (`LiveTradingBlocked`), jadi kode lain tidak bisa memakainya diam-diam.
- Kunci dibaca dari `BINANCE_API_KEY` dan `BINANCE_API_SECRET`: nama yang berbeda dari kunci testnet, supaya dua
  akun tidak tertukar. Nilai kunci tidak pernah ditulis ke log, pesan error, jurnal, `repr`, maupun state halaman.
- Alamat tujuan ditulis tetap (`https://fapi.binance.com`); pengalihan alamat tidak diikuti.
- Aturan kirim ulang sama dengan client testnet: order (POST/DELETE) tidak dicoba ulang kecuali bursa menyatakan
  pasti gagal; nasib yang tidak diketahui dilaporkan sebagai `OrderUnknown`.

Alamat produksi `https://fapi.binance.com` dari halaman General Info USD-M (dicek 2 Jan 2027, `docs/BINANCE.md`).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any, ClassVar

from .binance_endpoints import BinanceMarket
from .binance_signed import Credentials, CredentialsError, LiveTradingBlocked, SignedClient

ENV_REAL_KEY = "BINANCE_API_KEY"
ENV_REAL_SECRET = "BINANCE_API_SECRET"
ENV_REAL_ENABLE = "NUMORA_REAL_MONEY"
REAL_ENABLE_VALUE = "1"
REAL_REST_BASE = "https://fapi.binance.com"

_REAL_KEY_HINT = (
    "Kunci ditolak. Periksa: kunci dibuat di akun Binance asli (bukan Demo Trading), izin Futures aktif, IP mesin "
    "ini diizinkan, dan kedua nilai disalin utuh."
)


def real_money_enabled(env: Mapping[str, str] | None = None) -> bool:
    """True bila pemilik menyalakan mode uang asli di mesin ini (`NUMORA_REAL_MONEY=1`)."""
    source = os.environ if env is None else env
    return str(source.get(ENV_REAL_ENABLE, "")).strip() == REAL_ENABLE_VALUE


def load_real_credentials(env: Mapping[str, str] | None = None) -> Credentials:
    """Baca kunci akun asli dari environment variable.

    Raises:
        LiveTradingBlocked: Mode uang asli belum dinyalakan (`NUMORA_REAL_MONEY=1`).
        CredentialsError: Salah satu nilai kosong atau memuat spasi. Pesannya tidak pernah memuat nilai kunci.
    """
    source = os.environ if env is None else env
    if not real_money_enabled(source):
        raise LiveTradingBlocked(
            f"Mode uang asli belum dinyalakan. Set {ENV_REAL_ENABLE}={REAL_ENABLE_VALUE} di terminal yang "
            "menjalankan aplikasi bila memang ingin mengirim order sungguhan."
        )
    key = str(source.get(ENV_REAL_KEY, "")).strip()
    secret = str(source.get(ENV_REAL_SECRET, "")).strip()
    missing = [name for name, value in ((ENV_REAL_KEY, key), (ENV_REAL_SECRET, secret)) if not value]
    if missing:
        raise CredentialsError(
            f"Environment variable {' dan '.join(missing)} belum diisi. Buat kunci di akun Binance (menu API "
            "Management) dengan izin Futures dan TANPA izin penarikan, lalu set kedua variabel itu di terminal "
            "yang menjalankan aplikasi. Jangan menaruhnya di file yang ikut di-commit."
        )
    if any(ch.isspace() for ch in key + secret) or not (key + secret).isascii():
        raise CredentialsError(f"Nilai {ENV_REAL_KEY} atau {ENV_REAL_SECRET} memuat spasi atau karakter tidak wajar.")
    return Credentials(key, secret)


class RealMoneyClient(SignedClient):
    """Client REST bertanda tangan untuk akun ASLI futures. Order yang dikirim memakai uang sungguhan.

    Args:
        credentials: Kunci akun asli (lihat `load_real_credentials`).
        market: Harus pasar `futures` (produksi).
        env: Sumber environment variable untuk memeriksa saklar `NUMORA_REAL_MONEY`; bawaan `os.environ`.
        **kwargs: Sama dengan `SignedClient` (session, timeout, recv_window, dan seterusnya).

    Raises:
        LiveTradingBlocked: Saklar uang asli mati, atau `market` bukan futures produksi.
    """

    REST_BASE: ClassVar[str] = REAL_REST_BASE
    KEY_HINT: ClassVar[str] = _REAL_KEY_HINT

    def __init__(
        self,
        credentials: Credentials,
        market: str | BinanceMarket = "futures",
        *,
        env: Mapping[str, str] | None = None,
        **kwargs: Any,
    ) -> None:
        if not real_money_enabled(env):
            raise LiveTradingBlocked(
                f"Client uang asli hanya bisa dibuat bila {ENV_REAL_ENABLE}={REAL_ENABLE_VALUE} diset pemilik di "
                "mesinnya."
            )
        super().__init__(credentials, market, **kwargs)

    def _check_market(self) -> None:
        if (
            type(self).REST_BASE != REAL_REST_BASE
            or self.market.is_testnet
            or self.market.key != "futures"
            or self.market.rest_base != REAL_REST_BASE
        ):
            raise LiveTradingBlocked(
                f"Client uang asli hanya untuk futures produksi ({REAL_REST_BASE}); '{self.market.key}' ditolak."
            )


__all__ = [
    "ENV_REAL_ENABLE",
    "ENV_REAL_KEY",
    "ENV_REAL_SECRET",
    "REAL_ENABLE_VALUE",
    "REAL_REST_BASE",
    "RealMoneyClient",
    "load_real_credentials",
    "real_money_enabled",
]
