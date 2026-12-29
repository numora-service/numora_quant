# Halaman Execution: chart live sesi paper (M7 bagian 1)

Halaman `/terminal/execution` menampilkan sesi paper yang dijalankan `scripts/run_live.py`. Panduan mesinnya
ada di `docs/LIVE_ENGINE.md`. Dokumen ini menjelaskan layarnya: untuk apa, cara membacanya, dan batasannya.

Semua angka di layar adalah akun tiruan. Tidak ada order yang dikirim ke bursa, dan angka di sini bukan bukti
strategi menguntungkan.

## Apa ini dan untuk apa

Sesi paper berjalan di terminal dan menulis folder `runtime/live/<sesi>/`. Halaman Execution membaca folder
itu sekali per detik dan menggambar:

- candle yang sedang berjalan dan candle yang sudah tutup,
- tempat engine masuk dan keluar, serta letak stop posisi yang terbuka,
- keadaan akun tiruan (ekuitas, posisi, biaya),
- aturan risiko mana yang sedang memblokir order,
- kesehatan sesi: masih jalan, diam, atau sudah berhenti.

Halaman ini PENAMPIL. Ia tidak memulai atau menghentikan sesi dan tidak mengirim order. Satu-satunya yang
ditulisnya adalah file `KILL` (tombol darurat).

## Cara mencoba

Dua terminal, dari root repo.

```bash
# Terminal 1: sesi contoh dengan candle BUATAN (tanpa internet, berhenti sendiri setelah 10 menit)
python scripts/run_live.py --mode demo --strategy random_entry --tf 5 --session demo

# Terminal 2
reflex run
```

Buka `http://localhost:3000/terminal/execution` (menu samping: ikon petir). Sesi terbaru terpilih otomatis.

Untuk data pasar sungguhan, ganti terminal 1 dengan sesi paper:

```bash
python scripts/run_live.py --mode paper --session coba1 --strategy donchian_breakout --tf 15 \
    --step 0.001 --min-qty 0.001 --min-notional 50 --max-minutes 120 --hypothesis "..."
```

Pertama kali `reflex run` setelah pembaruan ini, Reflex memasang dua paket npm (`moment`, `react-moment`)
untuk pewaktu satu detik. Butuh internet sekali.

## Isi halaman

| Bagian | Isi |
|---|---|
| Baris atas | Pilihan sesi, tombol muat ulang daftar, lencana keadaan (Berjalan, Diam, Berhenti, Tidak diketahui), lencana DEMO, lencana KILL |
| Chart | Candle, volume, penanda trade, garis posisi, panel ekuitas di bawahnya |
| Kartu Sesi & koneksi | Strategi, simbol, timeframe, sumber candle, catatan tracker, keadaan stream |
| Kartu Akun & posisi | Ekuitas, posisi terbuka, ringkasan trade dan biaya |
| Kartu Risiko & tombol darurat | Boleh buka posisi atau tidak, pemblokir, batas rugi, tombol KILL |
| Kartu Setting chart | Timeframe chart, jumlah candle, saklar volume, ekuitas, penanda, garis |
| Tabel | Sub tab Trade, Order ditolak, Jurnal; tiap tabel punya panduan baca di atasnya |
| Tentang halaman ini | Ringkasan kegunaan, cara baca, batasan, perintah terminal |

## Cara membaca chart

- Candle paling kanan masih berjalan dan berubah tiap detik sampai tutup. Engine tidak pernah mengambil
  keputusan dari candle itu; keputusan hanya dari candle yang sudah tutup.
- Panah ke atas = masuk LONG, panah ke bawah = masuk SHORT. Titik = keluar, dengan alasan dan hasil bersihnya.
  Kotak = order yang ditolak risk engine.
- Garis putus-putus = harga masuk, stop, dan take profit posisi yang sedang terbuka.
- Panel bawah = ekuitas akun tiruan. Titik terakhirnya dinilai di harga terakhir, jadi ikut bergerak.
- Waktu di sumbu chart dan di tabel memakai WITA.
- Roda mouse tidak men-zoom chart, supaya halaman tetap bisa digulir. Zoom lewat tombol + dan - di pojok
  chart atau dengan menyeret sumbu waktu. Geser chart dengan menyeretnya.

## Keadaan sesi

| Lencana | Arti |
|---|---|
| Berjalan | `live.json` ditulis dalam 10 detik terakhir |
| Diam | Sesi mestinya jalan tetapi `live.json` berhenti ditulis lebih dari 10 detik. Proses `run_live` kemungkinan mati atau macet; periksa terminalnya |
| Berhenti | Sesi berhenti dengan rapi; alasannya tampil di kartu Sesi |
| Tidak diketahui | Folder sesi tidak punya `live.json`: sesi dibuat sebelum chart live ada, atau denyut dimatikan (`--heartbeat-seconds 0`) |

Kesehatan dinilai dari waktu ubah file `live.json` menurut jam komputer, bukan dari isi filenya. Jadi sesi
demo (yang jamnya buatan) tetap dinilai benar.

## Setting chart

- Timeframe chart: angka menit bebas. Harus sama dengan timeframe sesi atau kelipatannya (sesi 5 menit bisa
  ditampilkan 5, 15, 45, 60, ...). Angka lain ditolak dengan pesan dan chart tetap di nilai sah terakhir.
- Jumlah candle: 10 sampai 5000, bawaan 500.
- Saklar Volume, Ekuitas, Penanda trade, Garis posisi.

Candle chart yang datanya tidak lengkap (ada candle sesi yang hilang di dalamnya) tidak digambar. Jumlahnya
ditulis di bawah chart.

## Tombol KILL

Tombol di kartu Risiko membuat atau menghapus file `KILL` di folder sesi, sama dengan `touch
runtime/live/<sesi>/KILL`. Selama file ada, engine menolak order pembuka posisi mulai candle berikutnya.
Posisi yang sudah terbuka TIDAK ditutup; stop dan take profit tetap bekerja.

## Cara kerja singkat

```
run_live.py (terminal)  ->  runtime/live/<sesi>/  ->  session_view.load_view  ->  Execution_State  ->  chart
   engine + stream           state.json, bars.jsonl,     (logika murni)           (Reflex, 1x/detik)   (browser)
                             trades.jsonl, journal.jsonl,
                             live.json, KILL
```

- `live.json` adalah denyut: ditulis engine tiap candle dasar tutup dan tiap `--heartbeat-seconds` (bawaan 1
  detik). Isinya candle strategi yang sedang berjalan, harga terakhir, ekuitas bila dinilai di harga itu, dan
  keadaan stream. Hanya untuk ditampilkan.
- `session_view.py` (di `_quant_core_calculation`, tanpa Reflex) membaca folder, menggabung candle ke
  timeframe chart, menyusun penanda, dan memformat angka. Status risiko dihitung `RiskEngine.status()` dari
  keadaan tersimpan; rumusnya tidak ditulis ulang. File hanya diurai ulang bila berubah.
- `_states.py` mengirim data penuh ke chart saat sesi, timeframe, jumlah candle, atau saklar berubah. Selain
  itu hanya 4 candle terakhir yang dikirim tiap detik.
- `assets/numora_live_chart.js` membungkus TradingView Lightweight Charts 5.4.0 (`assets/lightweight_chart.js`,
  disajikan dari aplikasi sendiri, tanpa CDN).

Chart riset (TPO, Volume Profile, Footprint, Aggression) tetap Plotly dan tidak diubah.

## Mode demo

`--mode demo` menjalankan engine yang sama dengan mode paper, tetapi candlenya dibuat sendiri (jalan acak)
dan dipercepat. Gunanya hanya untuk melihat layar bekerja tanpa internet.

| Argumen | Arti |
|---|---|
| `--speed` | Percepatan waktu. Bawaan 30: satu candle 1 menit selesai dalam 2 detik |
| `--seed` | Biji pengacak candle. Biji sama menghasilkan candle yang sama |
| `--max-minutes` | Lama sesi dalam menit nyata. Bawaan 10 untuk demo |
| `--demo-bars` | Berhenti setelah sekian candle dasar buatan (dipakai tes) |

Sesi demo tidak menambah hitungan pengujian: catatannya ditulis ke `<folder sesi>/demo_tracker.jsonl`, bukan
ke `research/test_tracker.jsonl`. Sesi demo tidak bisa dilanjutkan dengan `--resume`. Hasil sesi demo tidak
punya arti apa pun tentang strategi.

## Batasan

- Chart hanya bisa menampilkan timeframe sesi dan kelipatannya. Candle dasar 1 menit tidak disimpan ke folder
  sesi, jadi sesi 15 menit tidak bisa dilihat per 1 menit.
- Sesi yang dimulai sebelum pembaruan ini (misalnya `coba1`) tidak punya `live.json`: keadaannya "Tidak
  diketahui" dan tidak ada candle berjalan. Lanjutkan sesinya dengan `--resume` memakai kode baru supaya
  denyutnya ditulis.
- Halaman membaca folder sesi sekali per detik; ini bukan aliran tick. Candle berjalan diperbarui paling
  cepat tiap detik.
- Biaya memperbarui chart naik mengikuti panjang riwayat, karena itu jumlah candle dibatasi 5000. Kecepatan
  belum diukur dengan angka.
- Tombol KILL tidak menutup posisi.
- Pustaka chart (sekitar 200 kB) dimuat di semua halaman, bukan hanya halaman Execution.
- Belum ada pengaturan indikator di chart live (EMA, Donchian, dan sejenisnya).
- Halaman belum diuji dengan sesi paper yang tersambung ke server Binance asli; di lingkungan pengembangan
  hanya diuji dengan sesi demo.
- Tampilan tab Machine Learning (M5) belum diubah di sesi ini.

## Atribusi

Chart live memakai TradingView Lightweight Charts (lisensi Apache-2.0), hak cipta TradingView, Inc.,
https://www.tradingview.com/. Logo TradingView ditampilkan di chart dan tautannya ada di kartu "Tentang
halaman ini", sesuai syarat atribusi pustaka itu. Isi NOTICE pustakanya disalin di
`assets/lightweight_chart.NOTICE.txt`.

## Tes

- `_4_execution_n_paper_trade/tests/test_session_view.py`: penggabungan candle, candle berjalan, penanda,
  garis posisi, kesehatan sesi, file KILL, order ditolak, teks kartu, daftar sesi, cache, dan penolakan nama
  sesi yang menunjuk ke luar folder.
- `test_live_cli.py`: isi `live.json`, denyut di antara candle, mode demo dari ujung ke ujung.
- `test_aggregator.py`, `test_stream.py`, `test_journal.py`: candle berjalan, keterangan stream, tulis
  `live.json`.
- `tests/test_rxconfig.py`: `live.json` dan `demo_tracker.jsonl` tidak memicu hot reload.

Layar diperiksa di browser dengan sesi demo (29 Des 2026): chart, candle berjalan, zoom lewat tombol, roda
mouse menggulir halaman, timeframe 15 dan 60 diterima dan 7 ditolak, saklar, tombol KILL, sub tab tabel,
pindah halaman lalu kembali. Kode UI sendiri tidak punya tes otomatis.
