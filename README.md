# Numora Quant

Numora Quant adalah aplikasi riset kuantitatif untuk kontrak perpetual BTCUSDT.
Gunakan aplikasi ini untuk menguji hipotesis pasar. Hasil riset bukan jaminan keuntungan.

## Lima pilar

Pilar 1 sudah dapat digunakan. Pilar 2 sampai 5 masih berupa kerangka.

1. **Data dan riset:** mengolah data pasar dan menampilkan grafik interaktif.
2. **Strategi dan manajemen risiko:** merumuskan sinyal dan batas risiko.
3. **Backtest dan optimasi:** menguji strategi pada data historis.
4. **Eksekusi dan paper trading:** menyimulasikan dan menjalankan order.
5. **Evaluasi:** membandingkan hasil eksekusi dengan hasil backtest.

Pada grafik riset, telusuri detail sesi (drill-down) dan periksa TPO,
Volume Profile, Footprint, serta CVD. Tab **Seasonal** menampilkan pola musiman.
Tab **Machine Learning** mengelompokkan tipe candle dengan Gaussian Mixture
Model (GMM) dan memprediksi volatilitas sesi berikutnya dengan HAR-X dan LightGBM.

## Instalasi

Siapkan Python 3.14 (minimal 3.12) dan Node.js untuk Reflex. Jalankan semua perintah dari
direktori utama repositori. Contoh berikut menggunakan Bash.

```bash
python3.14 -m venv ../numora-venv
source ../numora-venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp -n .env.example .env
```

Riset, grafik, dan sesi paper berjalan tanpa kunci API apa pun. Kunci hanya dipakai sesi testnet
(`scripts/run_live.py --mode testnet`): kunci Binance Demo Trading yang terpisah dari akun asli, dibaca dari
environment variable `BINANCE_TESTNET_API_KEY` dan `BINANCE_TESTNET_API_SECRET`. Engine sesi tidak punya mode
order sungguhan. Satu-satunya jalur uang asli adalah tiket order manual di halaman Execution, yang hanya aktif
bila pemilik menyetel `NUMORA_REAL_MONEY=1`, `BINANCE_API_KEY`, dan `BINANCE_API_SECRET` di terminalnya
(`docs/LIVE_UI.md`, bagian "Tiket order manual").
Jangan pernah memasukkan `.env`, kunci API, atau token ke Git.

## Pemeriksaan dan cara menjalankan

Periksa gaya kode, tipe, pengujian, dan impor aplikasi di lingkungan yang aktif:

```bash
ruff check .
ruff format --check .
mypy
pytest --cov
python -c "import numora_quant.numora_quant"
```

Jalankan aplikasi lalu buka alamat lokal yang ditampilkan Reflex:

```bash
reflex run
```

## Memperbarui data Binance

Perintah sekali jalan, tanpa API key. Melanjutkan dari candle terakhir yang tersimpan:

```bash
python scripts/sync_binance.py --market futures --tf 1m
python scripts/sync_binance.py --market futures --tf 1m --check   # periksa gap dan duplikat
```

Pilihan lain dan arti laporan kualitas ada di [docs/BINANCE.md](docs/BINANCE.md).

## Struktur dan data

- `numora_quant/_quant_core_calculation/`: logika perhitungan murni tanpa Reflex atau Plotly.
- `numora_quant/_quant_core_visual/`: antarmuka Reflex dan grafik Plotly.
- `numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data/`: lokasi bawaan data lokal, termasuk berkas Parquet.

Nama berkas data memakai tanggal UTC; kolom waktu di dalamnya dan tampilan memakai zona `Asia/Makassar`.
Sesi harian dimulai pukul 08.00 WITA (00.00 UTC).

## Dokumentasi

- [Aturan kerja dan konvensi kode](AGENTS.md)
- [Progres pengembangan](docs/PROGRESS.md)
- [Binance: endpoint, batas pemakaian, dan pipeline data](docs/BINANCE.md)
- [Live engine: replay, paper, demo](docs/LIVE_ENGINE.md)
- [Sesi testnet: order uang mainan ke Binance Demo Trading](docs/TESTNET.md)
- [Halaman Execution: chart live sesi paper](docs/LIVE_UI.md)
- [Halaman Strategy: daftar, detail, perbandingan, metode](docs/STRATEGY_UI.md)
- [Halaman Backtesting & Optimization: menjalankan backtest dan walk-forward lewat klik](docs/BACKTEST.md#menjalankan-dari-aplikasi-halaman-backtesting--optimization)
- [Halaman Trade Evaluation: menilai trade sesi demo dan akun asli](docs/TRADE_EVALUATION.md)
- [Method Library: daftar metode, status, dan hasil uji TSMOM](docs/METHOD_LIBRARY.md)
- [Rancangan lima pilar dan kontrak data](docs/blueprint/)
