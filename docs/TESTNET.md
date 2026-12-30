# Sesi testnet: order uang mainan ke Binance Demo Trading (M6 bagian 2)

Kode: `_1_data_n_research/io/binance_signed.py` (client bertanda tangan) dan
`_4_execution_n_paper_trade/exchange_mirror.py` (cermin order). Perintah: `scripts/run_live.py --mode testnet`.

Tidak ada order sungguhan. Client bertanda tangan hanya mau mengirim ke alamat testnet
(`https://demo-fapi.binance.com`, ditulis tetap di kode); pasar lain ditolak saat objeknya dibuat, pengalihan
alamat (HTTP 3xx) tidak diikuti, dan tidak ada argumen untuk melewatinya. Mode LIVE tetap tidak ada.

## Apa ini dan untuk apa

Sesi testnet adalah sesi paper biasa yang tiap masuk dan keluarnya JUGA dikirim sebagai order MARKET ke akun
Binance Demo Trading (uang mainan).

Kegunaannya: menguji pipa order dari ujung ke ujung sebelum ada kode order sungguhan. Yang diuji:

- kunci terbaca dari environment variable dan tanda tangan diterima bursa,
- order sampai, terisi, dan hasilnya terbaca,
- posisi di bursa sama dengan catatan sesi, dan sesi berhenti dengan jelas bila tidak sama,
- sesi bisa dimatikan lalu dilanjutkan tanpa order ganda.

Yang TIDAK diuji: untung rugi strategi dan kualitas eksekusi. Harga, buku order, dan eksekusi di Demo Trading
bisa berbeda dari pasar asli (pernyataan Binance sendiri, lihat `docs/BINANCE.md`).

## Cara kerja singkat

1. Akun paper tetap pembuat keputusan. Live engine tidak diubah; tiap order sudah lewat `RiskEngine.evaluate`
   di sana.
2. Setelah satu candle dasar diproses dan keadaan engine disimpan, kejadian `entry` dan `exit` candle itu
   diserahkan ke cermin:
   - `entry` menjadi order MARKET searah posisi (LONG = BUY, SHORT = SELL),
   - `exit` menjadi order MARKET `reduceOnly` sebesar posisi yang dipegang cermin di bursa.
3. Cermin punya catatan sendiri (`held`): jumlah bertanda yang seharusnya ada di bursa akibat ordernya.
   Sesudah tiap order dan tiap `--reconcile-seconds` (bawaan 60 detik), posisi akun testnet dibandingkan dengan
   catatan itu.
4. Bila berbeda, order ditolak bursa, atau nasib order tidak diketahui, cermin BERHENTI: order pembuka tidak
   dikirim lagi dan file `KILL` dibuat di folder sesi (akun paper ikut berhenti membuka posisi). Order penutup
   tetap dikirim karena hanya bisa mengurangi posisi.
5. Tiap niat order ditulis ke `orders.jsonl` (dan dipaksa sampai ke disk) SEBELUM dikirim. Order yang nasibnya
   tidak diketahui (timeout, HTTP 5xx atau 408 apa pun, kode -1006 dan -1007) TIDAK dikirim ulang; statusnya
   ditanyakan ke bursa lewat nomor order buatan klien. Order hanya dicoba lagi bila bursa menyatakan pasti
   tidak dijalankan (HTTP 503 "Service Unavailable.", atau kode -1008).
6. Order yang setelah ditunggu belum berstatus akhir (mis. baru terisi sebagian): bagian yang terisi masuk
   catatan, cermin berhenti, dan order itu ditanyakan lagi saat sesi dilanjutkan.
7. Satu sesi hanya boleh dipegang satu proses. File `orders.lock` (berisi nomor proses) dibuat saat mulai dan
   dihapus saat berhenti; proses kedua pada sesi yang sama ditolak supaya tidak ada order ganda.

## Persiapan (sekali saja, di mesin sendiri)

1. Buka Binance Demo Trading, masuk dengan akun Binance, lalu buat kunci di menu API Management milik Demo
   Trading. Kunci akun asli TIDAK dipakai dan tidak akan terbaca: nama variabelnya berbeda.
2. Pastikan akun futures Demo Trading memakai mode satu arah (One-way), tidak punya posisi dan order terbuka
   untuk simbol yang dipakai, dan saldonya cukup.
3. Set dua environment variable di terminal yang akan menjalankan sesi (jangan ditulis di file yang ikut
   di-commit, jangan ditempel ke chat):

```bash
export BINANCE_TESTNET_API_KEY="..."
export BINANCE_TESTNET_API_SECRET="..."
```

## Menjalankan

```bash
python scripts/run_live.py --mode testnet --session tn1 --strategy donchian_breakout --tf 15 \
    --max-minutes 120 --hypothesis "Uji pipa order testnet; tidak ada harapan untung"
```

- `--market` tidak perlu diisi: mode ini selalu memakai `futures_testnet`, jadi candle dan order berasal dari
  tempat yang sama.
- `--step`, `--min-qty`, `--min-notional` tidak perlu diisi: diambil dari `exchangeInfo` bursa testnet. Bila
  diisi dan angkanya berbeda dari bursa, sesi ditolak sebelum mulai. Aturan bursa dipakai utuh, termasuk qty
  terbesar per order dan kelipatan harga (`--tick` diabaikan di mode ini).
- Sesi baru dicatat 1 pengujian di test tracker (jenis `paper`), sama seperti sesi paper.
- Melanjutkan: perintah yang sama ditambah `--resume` (tanpa `--hypothesis`). Urutannya:
  1. catatan dibangun ulang dari `orders.jsonl`; order yang belum punya hasil akhir ditanyakan ke bursa. Bila
     masih ada yang belum berstatus akhir, sesi ditolak dan nomor ordernya disebut,
  2. tidak boleh ada order terbuka untuk simbol itu (sesi ini hanya mengirim order MARKET),
  3. posisi akun testnet harus sama persis dengan catatan. Bila tidak sama, sesi ditolak; samakan posisinya di
     Demo Trading, atau tambah `--adopt-position` untuk memakai posisi bursa sebagai catatan.
     `--adopt-position` ditolak bila akun paper tidak memegang posisi searah, karena posisi itu tidak akan
     pernah mendapat order keluar,
  4. bila akun testnet memegang posisi yang tidak lagi dipegang akun paper (program mati setelah keadaan engine
     disimpan tetapi sebelum order keluar terkirim), posisi itu langsung ditutup dengan order `reduceOnly`.
     Penutupan ini tetap dikirim walau file `KILL` ada, karena hanya mengurangi posisi,
  5. bila akun testnet memegang posisi searah dengan akun paper tetapi ukurannya berbeda (program mati di
     candle yang menutup lalu membuka posisi searah), posisi testnet dibiarkan dan ditutup saat akun paper
     keluar. Selisihnya ditulis di terminal ("PERHATIAN") dan di baris `size_note`; hasil trade itu di testnet
     tidak sebanding dengan akun paper.
- Sesi testnet tidak bisa dilanjutkan dengan `--mode paper`, dan sesi paper tidak bisa dilanjutkan dengan
  `--mode testnet`.

Urutan pemeriksaan saat mulai: kunci ada, aturan ukuran order bursa, folder sesi, candle pemanasan, akun
testnet siap (mode satu arah, bersih), baru catatan tracker ditulis. Kegagalan sebelum itu tidak menghabiskan
hitungan pengujian.

## Cara membaca keluaran

Di terminal, baris berawalan `[testnet]`:

```text
[testnet] akun siap: posisi 0.000, order terbuka 0, saldo bebas 5000 USDT.
[testnet] entry BUY 0.109: FILLED, terisi 0.109 di 87012.40 (selisih dari acuan paper +1.3 bps)
[testnet] exit SELL 0.109: FILLED, terisi 0.109 di 86950.10 (selisih dari acuan paper +0.8 bps)
```

- Selisih (bps) = beda harga isi testnet dari harga acuan akun paper; positif = lebih buruk bagi kita. Angka
  ini memuat pergerakan harga selama jeda kirim (lihat batasan), jadi bukan ukuran kualitas eksekusi.
- Saat berhenti, ringkasan mencetak jumlah order (dikirim, terisi, ditolak, tidak diketahui, tidak dikirim),
  posisi menurut catatan dan menurut bursa, dan peringatan bila posisi masih terbuka di akun testnet.

Di halaman Execution, kartu "Akun & posisi" mendapat bagian "Order testnet (uang mainan)": keadaan cermin,
posisi catatan vs akun testnet, jumlah order, dan rata-rata selisih harga. Lencana di atas chart berubah
menjadi "Testnet: order uang mainan ke Binance Demo Trading".

## File `orders.jsonl`

Di folder sesi, hanya ditambah (tidak pernah ditulis ulang). Tidak memuat kunci atau tanda tangan.

| `kind` | Arti |
|---|---|
| `session` | Nomor acak sesi (`sid`), dipakai di nomor order buatan klien: `nq-<sid>-<waktu kejadian>-<e atau x>` |
| `start` | Keadaan akun saat mulai atau lanjut: catatan, posisi bursa, order terbuka, saldo bebas |
| `intent` | Niat order, ditulis sebelum dikirim: sisi, qty, `reduce_only`, harga acuan paper |
| `result` | Hasil dari bursa: status, `final` (status akhir atau belum), qty terisi, harga rata-rata, `slip_bps`, `delay_ms`, catatan posisi sesudahnya. `event` bernilai `entry`, `exit`, atau `orphan` (penutupan posisi yang tidak dipegang akun paper saat sesi dilanjutkan) |
| `rejected` | Bursa menyatakan order tidak dijalankan (kode error Binance ikut dicatat) |
| `unknown` | Nasib order tidak diketahui dan bursa tidak menemukannya saat ditanya |
| `resolved` | Niat dari sesi sebelumnya yang tidak ditemukan di bursa saat ditanyakan lagi |
| `skipped` | Kejadian yang tidak dikirim (basi, cermin berhenti, catatan kosong, sudah pernah dikirim) |
| `reconcile` | Hasil pencocokan posisi yang berubah atau tidak cocok |
| `adopt` | Catatan disamakan dengan bursa lewat `--adopt-position` |
| `size_note` | Saat lanjut: posisi testnet searah dengan akun paper tetapi ukurannya berbeda (dibiarkan, hanya dicatat) |
| `halt` | Cermin berhenti, beserta alasannya |

## Bila cermin berhenti

1. Baca alasannya di terminal, di halaman Execution, atau di baris `halt` terakhir `orders.jsonl`.
2. Periksa akun Demo Trading: posisi dan order untuk simbol itu.
3. Hentikan sesi (Ctrl+C), samakan posisi akun dengan catatan (biasanya: tutup posisi di Demo Trading), hapus
   file `KILL` di folder sesi, lalu jalankan lagi dengan `--resume` (tambah `--adopt-position` bila posisi
   bursa yang benar).

## Batasan yang perlu diketahui

- Belum pernah dijalankan ke server Binance. Sandbox pengembangan tidak bisa menjangkau Binance (HTTP 451),
  jadi semuanya diuji dengan bursa tiruan. Uji pertama ke Demo Trading dilakukan pemilik.
- Order terlambat sekitar satu candle dasar. Engine baru melihat candle setelah candle itu tutup, jadi order
  masuk dikirim kira-kira 60 detik setelah harga acuan paper, dan order keluar karena stop bisa terlambat
  sampai 60 detik dari saat stop tersentuh.
- Tidak ada order stop di bursa. Bila program mati atau koneksi putus, posisi di akun testnet tetap terbuka
  tanpa pelindung sampai sesi dilanjutkan. Order bersyarat Binance sudah pindah ke Algo Order API dan belum
  dipakai di sini.
- Isi sebagian: order masuk yang berstatus akhir tetapi hanya terisi sebagian diterima apa adanya (order keluar
  menutup jumlah yang terisi). Order keluar yang terisi sebagian, dan order apa pun yang belum berstatus akhir
  setelah ditunggu, menghentikan cermin; sisanya diurus pemilik.
- Pesan error dari bursa disalin ke catatan setelah disamarkan (kunci dan tanda tangan diganti `***`); isi
  jawaban yang bukan JSON tidak disalin sama sekali.
- Order pembuka yang sudah basi (lebih dari dua candle dasar, mis. candle yang dikejar setelah `--resume`)
  tidak dikirim. Akun paper tetap mencatat posisinya, jadi setelah resume akun paper dan akun testnet bisa
  berbeda sampai posisi paper itu ditutup.
- Leverage dan jenis margin akun testnet tidak diubah oleh kode ini. Order yang ditolak karena margin kurang
  menghentikan cermin.
- Satu simbol, satu sesi per akun testnet. Order atau posisi lain pada simbol yang sama akan terbaca sebagai
  ketidakcocokan.
- Jalur `/market` WebSocket testnet belum terverifikasi (lihat `docs/BINANCE.md`).
- Komisi dan funding akun testnet tidak dibaca. Untung rugi yang ditampilkan tetap milik akun paper.

## Tes

Semuanya tanpa jaringan dan tanpa kunci asli:

- `_1_data_n_research/tests/test_binance_signed.py`: vektor tanda tangan resmi Binance, penjaga alamat
  produksi, pengalihan tidak diikuti, kunci hilang, rahasia tidak bocor ke pesan error, order tidak dikirim
  ulang saat nasibnya tidak diketahui.
- `_4_execution_n_paper_trade/tests/test_exchange_mirror.py`: masuk, keluar, ditolak, tidak diketahui, isi
  sebagian, order belum berstatus akhir, kejadian basi, kejadian ganda, berhenti dan file `KILL`, lanjut sesi,
  catatan terpotong, posisi yang tidak dipegang akun paper, `--adopt-position`, kunci sesi, pencocokan posisi.
- `_4_execution_n_paper_trade/tests/test_testnet_cli.py`: perintah `--mode testnet` dari ujung ke ujung dengan
  bursa tiruan.
