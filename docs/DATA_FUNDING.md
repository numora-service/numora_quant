# Riwayat funding BTCUSDT

Funding adalah pembayaran antarposisi pada waktu tertentu. Tarif positif berarti LONG membayar SHORT,
tarif negatif berarti sebaliknya. Data ini membantu membaca biaya memegang posisi, bukan bukti bahwa
strategi carry menguntungkan. Premium index belum termasuk.

## Unduh dan periksa

```bash
python scripts/sync_funding.py
python scripts/sync_funding.py --source rest --start 2026-04-01 --end 2026-04-30
```

Perintah pertama memakai arsip Vision dari 1 Januari 2020 sampai 30 April 2026, termasuk kedua tanggal UTC.
Perintah kedua adalah alternatif bila REST bisa diakses. Keduanya tanpa kunci. Rujukan dan batas laju
ada di [catatan Binance, 30 Desember 2026](BINANCE.md#riwayat-funding-usd-m-diperiksa-30-desember-2026).

Hasil disimpan di `_offline_data/BTCUSDT/futures/funding/funding.parquet`. Unduhan ulang memperbarui
waktu yang sama dan mempertahankan harga mark yang sudah tersedia. Jangan jalankan dua penulis bersamaan.
Holdout terpisah dan terkunci sebelum akses. Hanya untuk evaluasi final dengan izin pemilik,
`--open-holdout` bersama `--holdout-reason` mencatat pembukaan lebih dulu. Untuk uji maju Desember 2026
pakai REST karena satu ZIP Desember juga memuat holdout.

Fungsi `read_funding(data_dir, symbol, start_ms, end_ms)` di `io/funding_store.py` memakai awal termasuk,
akhir tidak termasuk. Kolom: `funding_time` (ms UTC asli), `funding_rate` (0,0001 berarti 0,01%),
`mark_price` (kosong bila tidak tersedia). Waktu ganda atau mundur dan tarif tidak terhingga ditolak.
Periksa peringatan dan `frame.attrs["gaps"]` sebelum memakai data. Selang melebihi median jarak
yang dibulatkan ke jam (maksimum 8 jam untuk pemeriksaan BTCUSDT) ditambah toleransi semenit ditandai.
Jadwal berubah bisa memicu peringatan palsu atau menyamarkan lubang pendek. Tidak ada pengisian tebakan.
Skrip mengembalikan kode 1 bila unduhan kosong atau terdeteksi lubang.

## Cara membaca

`funding_summary(frame)` meringkas keseluruhan dan tiap tahun UTC: jumlah, rata-rata, bagian tarif positif,
serta kejadian terbesar menurut nilai absolut dengan tanda aslinya. Angka tahunan sederhana = rata-rata
tarif × (jumlah kejadian − 1) × 365 hari / jarak dari kejadian pertama sampai terakhir, tanpa bunga berbunga.
Satu kejadian tidak bisa disetahunkan. Ringkasan skrip hanya untuk unduhan kali itu, bukan seluruh store.

Di mesin backtest, masukkan `tuple(zip(frame.funding_time.tolist(), frame.funding_rate.tolist(), strict=True))`
ke `BacktestConfig.funding_events`. Deret ini menggantikan tarif tetap; tanpa deret, perilaku lama tidak berubah.
Kejadian tepat saat masuk tidak dihitung, tepat saat keluar dihitung. Biaya = arah (+1 LONG, −1 SHORT)
× jumlah unit × harga buka candle × tarif. Saat jeda antarcandle gunakan harga tutup terakhir yang diketahui.
Harga buka adalah pendekatan, bukan harga mark bursa. Stop dan target dalam candle mengikuti waktu keluar
mesin (akhir candle), kecuali stop yang sudah terlewati saat buka. Urutan sebenarnya dalam candle tidak
diketahui. Jangan memakai tarif kejadian mendatang untuk membuat sinyal.
