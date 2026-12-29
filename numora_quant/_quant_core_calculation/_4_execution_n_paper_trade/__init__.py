"""Pilar 4, Execution dan Paper Trade: live engine, akun paper, stream data pasar, dan replay.

Isi (M6 bagian 1, semuanya tanpa order sungguhan):

- `aggregator.py` menggabung candle dasar (mis. 1 menit) menjadi candle strategi dengan menit bebas.
- `paper.py`      akun tiruan: mengisi order dengan biaya dan slippage yang sama dengan backtest.
- `engine.py`     live engine: candle masuk satu per satu, setiap order lewat `RiskEngine.evaluate`.
- `journal.py`    folder sesi di disk supaya sesi bisa dilanjutkan dan dilihat ulang.
- `stream.py`     pembaca WebSocket kline Binance: hanya candle tutup, sambung ulang, tambal lubang lewat REST.
- `replay.py`     memutar ulang candle tersimpan atau rekaman pesan WebSocket lewat kode yang sama.
- `cli.py`        perintah `scripts/run_live.py` (mode replay, paper, parity).

Logika murni: tanpa Reflex dan tanpa Plotly. Cara pakai dan batasannya: `docs/LIVE_ENGINE.md`.
"""
