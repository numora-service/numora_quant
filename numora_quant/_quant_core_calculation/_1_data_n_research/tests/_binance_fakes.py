"""Alat bantu tes Binance: sesi HTTP tiruan dan pembuat candle. Tidak memakai jaringan."""

from __future__ import annotations

import hashlib
import io
import zipfile
from typing import Any

MINUTE = 60_000
T0 = 1_798_243_200_000  # 2026-12-26 00:00:00 UTC


class FakeResponse:
    def __init__(self, status=200, payload=None, headers=None, text="", content=b""):
        self.status_code = status
        self._payload = payload
        self.headers = headers or {}
        self.text = text
        self.content = content

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class FakeSession:
    """Mengembalikan jawaban sesuai antrean, atau lewat fungsi `handler(url, params)`."""

    def __init__(self, responses=None, handler=None):
        self.responses = list(responses or [])
        self.handler = handler
        self.calls: list[tuple[str, dict[str, Any] | None]] = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        if self.handler is not None:
            return self.handler(url, params)
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def kline(open_ms: int, step: int = MINUTE, price: float = 100.0, volume: float = 10.0) -> list[Any]:
    """Satu baris klines mentah berbentuk seperti jawaban REST Binance."""
    return [
        open_ms,
        f"{price:.1f}",
        f"{price + 1:.1f}",
        f"{price - 1:.1f}",
        f"{price + 0.5:.1f}",
        f"{volume:.3f}",
        open_ms + step - 1,
        f"{price * volume:.2f}",
        25,
        f"{volume / 2:.3f}",
        f"{price * volume / 2:.2f}",
        "0",
    ]


def klines(start_ms: int, count: int, step: int = MINUTE) -> list[list[Any]]:
    return [kline(start_ms + i * step, step, price=100.0 + i) for i in range(count)]


class KlineServer:
    """Meniru endpoint klines: melayani candle di antara startTime dan endTime, dibatasi limit."""

    def __init__(self, rows: list[list[Any]], headers=None):
        self.rows = rows
        self.headers = headers or {}
        self.requests: list[dict[str, Any]] = []

    def __call__(self, url, params):
        self.requests.append(dict(params or {}))
        lo = params.get("startTime", 0)
        hi = params.get("endTime", 10**18)
        picked = [r for r in self.rows if lo <= r[0] <= hi][: params.get("limit", 500)]
        return FakeResponse(200, picked, headers=self.headers)


def kline_zip(rows: list[list[Any]], header: bool = False, name: str = "data.csv") -> bytes:
    lines = []
    if header:
        lines.append(
            "open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,taker_buy_quote_volume,ignore"
        )
    lines += [",".join(str(v) for v in r) for r in rows]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(name, "\n".join(lines) + "\n")
    return buf.getvalue()


def checksum_text(content: bytes, name: str = "file.zip") -> str:
    return f"{hashlib.sha256(content).hexdigest()}  {name}\n"
