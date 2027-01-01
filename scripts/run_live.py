"""Live engine Numora: replay candle tersimpan, sesi paper di data pasar langsung, cek paritas mesin, atau sesi
testnet (order uang mainan ke Binance Demo Trading).

Tidak ada order sungguhan di mode mana pun. Hanya mode testnet yang butuh kunci, dan itu kunci Demo Trading yang
dibaca dari environment variable. Cara pakai (dari root repo); angka aturan bursa diambil dari
`python scripts/risk_check.py` di mesin sendiri:

    # 1. Cek mesin: live engine harus menghasilkan trade yang sama persis dengan backtest.
    python scripts/run_live.py --mode parity --strategy donchian_breakout --tf 60 \\
        --start 2024-01-01 --end 2024-06-30 --step 0.001 --min-qty 0.001 --min-notional 50

    # 2. Replay: strategi dijalankan candle demi candle pada data tersimpan (dicatat sebagai 1 pengujian).
    python scripts/run_live.py --mode replay --strategy donchian_breakout --tf 60 \\
        --start 2024-01-01 --end 2024-06-30 --step 0.001 --min-qty 0.001 --min-notional 50 \\
        --hypothesis "..."

    # 3. Paper: data pasar langsung dari Binance, akun tiruan. Berhenti sendiri setelah 120 menit.
    python scripts/run_live.py --mode paper --session coba1 --strategy donchian_breakout --tf 15 \\
        --step 0.001 --min-qty 0.001 --min-notional 50 --max-minutes 120 --hypothesis "..."

    # 4. Testnet: sesi paper yang tiap masuk dan keluarnya juga dikirim ke Binance Demo Trading (uang mainan).
    #    Butuh BINANCE_TESTNET_API_KEY dan BINANCE_TESTNET_API_SECRET di environment. Panduan: docs/TESTNET.md.
    #    Tiap posisi yang terisi juga dijaga order stop di bursa; matikan dengan --no-exchange-stop.
    python scripts/run_live.py --mode testnet --session tn1 --strategy donchian_breakout --tf 15 \\
        --max-minutes 120 --hypothesis "..."

    # 5. Pantau pasar: hanya menampilkan pasar saat ini di halaman Execution. Tanpa strategi, tanpa order,
    #    tanpa kunci, bukan pengujian. Sama dengan tombol "Pantau pasar live".
    python scripts/run_live.py --mode watch

Penjelasan argumen: `python scripts/run_live.py --help`. Logikanya ada di
`numora_quant/_quant_core_calculation/_4_execution_n_paper_trade/cli.py`. Cara membaca hasil: `docs/LIVE_ENGINE.md`.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from numora_quant._quant_core_calculation._4_execution_n_paper_trade.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
