# Panduan uji pemilik: empat hal yang belum terbukti terhadap layanan asli

Ditulis 1 Jan 2027 dari audit gap (lihat `docs/PROGRESS.md`, bagian "Audit gap penyelesaian"). Sandbox ditolak
Binance (HTTP 451 untuk `fapi`, `eapi`, dan `demo-fapi`; dicek 1 Jan 2027), jadi keempat uji ini hanya bisa
dijalankan dari Mac pemilik. Semua memakai data publik atau uang simulasi. Tidak ada order sungguhan.

Jangan menempel kunci API ke chat. Kirim hanya keluaran perintah di bagian "Yang dilaporkan".

## 0. Persiapan

Buka Terminal, aktifkan lingkungan Python yang biasa dipakai menjalankan aplikasi (yang sama dengan saat sesi
`tn2`), lalu:

```bash
cd /Users/surya/Developer/pythonApps/numora_quant
git status -sb
```

Bila baris pertama menyebut `ahead 1` (saat audit: `ahead 1, behind 3`): di Mac ada satu commit lokal bernama
`ok` (1 Jan 2027, 10.38 WITA) yang belum di-push. Isinya teks `git pull` yang tidak sengaja terketik di dalam
keterangan fungsi `bollinger` (`features/incremental/batch.py`) dan berkas funding yang ditulis ulang. Pilih
salah satu:

```bash
# (a) Disarankan: buang commit lokal itu dan samakan dengan GitHub.
#     Jalankan HANYA bila `git status -sb` tidak menampilkan baris lain di bawah baris pertama
#     (artinya tidak ada perubahan yang belum di-commit). runtime/ dan data unduhan tidak terhapus;
#     funding.parquet kembali ke versi GitHub.
git fetch origin
git reset --hard origin/main

# (b) Simpan commit itu: gabungkan saja. Salah ketik di batch.py ikut tersimpan dan perlu dihapus nanti.
git pull
```

## 1. Funding sesudah holdout (sekitar 1 menit, tanpa kunci)

Status sekarang: BELUM terbukti. Di Mac hanya ada `funding.parquet` (berakhir 30 Apr 2026); `forward.parquet`
belum ada.

Hasil 1 Jan 2027, 21.14 WITA: LULUS. `count` 18, `dugaan_lubang_ms` kosong, `forward.parquet` (2.852 byte)
tertulis. Tidak perlu diulang.

```bash
python scripts/sync_funding.py --start 2026-12-26 --end 2026-12-31 --source rest
ls -la numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data/BTCUSDT/futures/funding/
```

Rentang ini seluruhnya sesudah holdout (holdout berakhir 25 Des 2026), jadi holdout tidak tersentuh dan
`funding.parquet` tidak ditulis ulang.

Lulus bila: perintah mencetak ringkasan JSON dengan `"count": 18` (3 kejadian per hari x 6 hari),
`dugaan_lubang_ms` kosong, dan berkas `forward.parquet` muncul. Gagal bila: muncul HTTP 451 atau pesan galat lain.

Yang dilaporkan: seluruh keluaran kedua perintah.

## 2. Pengumpul potret opsi (sekitar 1 menit, tanpa kunci)

Status sekarang: BELUM terbukti. Folder `option/eoh/` di Mac berakhir di 23 Okt 2023, jadi pengumpul belum
pernah menulis potret.

Hasil 1 Jan 2027, 21.18 WITA: LULUS. Satu potret (560 kontrak) tersimpan di `option/eoh/2027-01-01.parquet`.
Tidak perlu diulang; untuk mengumpulkan riwayat pakai `--every` (lihat keterangan di dalam skrip).

```bash
python scripts/collect_option_gex.py
ls numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data/BTCUSDT/option/eoh/ | tail -3
```

Lulus bila: tercetak satu baris potret (waktu WITA, jumlah kontrak, net GEX, call wall, put wall) dan muncul
berkas bertanggal sesudah 2023-10-23 (nama berkas memakai tanggal UTC, jadi sebelum 08.00 WITA masih tanggal
kemarin). Gagal bila: "Gagal: ..." atau tidak ada berkas baru.

Yang dilaporkan: seluruh keluaran kedua perintah.

## 3. Demo Trading: order saat candle mulai (4 jam, butuh kunci Demo Trading)

Yang SUDAH terbukti di sesi `tn2` (30 sampai 31 Des 2026): dua order masuk terisi, dua order stop pelindung
terpasang lewat Algo Order API lalu terpicu dan menutup posisi, pencocokan posisi cocok, tidak ada order ganda.

Yang BELUM terbukti: selisih waktu order sesudah perbaikan PR #46 (dulu 61 sampai 63 detik), keluar karena
sinyal strategi (order stop dibatalkan dulu), dan penolakan order.

Catatan: sesi baru menambah SATU pengujian di tracker (`donchian_breakout`, jenis `paper`). Jalankan hanya bila
pemilik setuju hitungan naik dari 2.646 menjadi 2.647.

```bash
export BINANCE_TESTNET_API_KEY="..."      # kunci Demo Trading, bukan kunci akun asli
export BINANCE_TESTNET_API_SECRET="..."
caffeinate -i python scripts/run_live.py --mode testnet --session tn3 --strategy donchian_breakout --tf 5 \
    --max-minutes 240 --hypothesis "Uji pipa order sesudah PR #46; tidak ada harapan untung"
```

Biarkan sesi berhenti sendiri sesudah 240 menit. Bila saat itu masih ada posisi, order stop di bursa tetap
terpasang (seperti di `tn2`); tutup posisinya di layar Demo Trading. Sesudah sesi berhenti:

```bash
python3 - <<'PY'
import json
for line in open("runtime/live/tn3/orders.jsonl"):
    r = json.loads(line)
    keep = ("kind", "event", "side", "status", "delay_ms", "slip_bps", "reason", "code", "ok", "trigger")
    print({k: r[k] for k in keep if k in r})
PY
```

Lulus bila: `delay_ms` pada baris `result` jauh di bawah 60.000 (di `tn2`: 60.834 dan 62.912), tiap order masuk
diikuti baris `stop` berstatus `NEW`, semua baris `reconcile` memuat `'ok': True`, dan tidak ada baris `halt`,
`rejected`, atau `unknown`. Bila ada baris `stop_cancel` diikuti `result` dengan `event` bernilai `exit` dan
status `FILLED`, keluar karena sinyal ikut terbukti. Sesi tanpa satu pun order (seperti `tn1`) tidak membuktikan
apa pun; pada candle 5 menit sekitar 0,8% jendela 4 jam tidak memuat sinyal.

Sesi ini menambah satu baris di `research/test_tracker.jsonl`. Simpan ke GitHub dengan cara yang sama seperti
sesudah `tn1` dan `tn2`.

Yang dilaporkan: keluaran skrip ringkas di atas.

## 4. Yang tidak bisa diuji sekarang

- **Take profit di bursa** (`TAKE_PROFIT_MARKET`): tidak ada strategi terdaftar yang mengisi kolom
  `take_profit`, jadi jalur ini hanya pernah diuji dengan bursa tiruan. Perlu perubahan kode kecil (lihat rencana
  perbaikan) sebelum bisa diuji di Demo Trading.
- **Penolakan order dan kode -2022**: tidak bisa dipicu dengan sengaja tanpa mengubah kode.
