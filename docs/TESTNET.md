# Sesi testnet: order uang mainan ke Binance Demo Trading (M6 bagian 2 dan 3)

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
- sesi bisa dimatikan lalu dilanjutkan tanpa order ganda,
- order stop pelindung terpasang di bursa, dibatalkan saat keluar, dan dikenali saat terpicu (M6 bagian 3).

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
   tetap dikirim karena hanya bisa mengurangi posisi. Dengan `--on-reject close` (bawaan), posisi testnet sesi
   itu juga DITUTUP lebih dulu; lihat "Saat bursa menolak order".
5. Tiap niat order ditulis ke `orders.jsonl` (dan dipaksa sampai ke disk) SEBELUM dikirim. Order yang nasibnya
   tidak diketahui (timeout, HTTP 5xx atau 408 apa pun, kode -1006 dan -1007) TIDAK dikirim ulang; statusnya
   ditanyakan ke bursa lewat nomor order buatan klien. Order hanya dicoba lagi bila bursa menyatakan pasti
   tidak dijalankan (HTTP 503 "Service Unavailable.", atau kode -1008).
6. Order yang setelah ditunggu belum berstatus akhir (mis. baru terisi sebagian): bagian yang terisi masuk
   catatan, cermin berhenti, dan order itu ditanyakan lagi saat sesi dilanjutkan.
7. Order stop di bursa (bawaan aktif, lihat bagian "Order stop di bursa").
8. Satu sesi hanya boleh dipegang satu proses. File `orders.lock` (berisi nomor proses) dibuat saat mulai dan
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

- Lama sesi: `--max-minutes 120` sering berakhir tanpa satu pun order. Pada candle 15 menit 1 Mei 2025 sampai
  30 Apr 2026, 54,3% jendela 2 jam tidak memuat sinyal `donchian_breakout`; untuk 8 jam 6,9% dan untuk 12 jam
  1,5% (hitungan kemunculan sinyal, bukan pengujian). Untuk menguji pipa order pakai `--max-minutes 480` atau
  lebih, atau `--tf 5` (11,4% jendela 2 jam dan 0,8% jendela 4 jam tanpa sinyal; sekitar 5% sinyalnya ditolak
  aturan jarak stop minimum). Sesi `tn1` (30 Des 2026, 2 jam) berakhir dengan 0 order. Di Mac, awali perintah dengan `caffeinate -i`
  supaya komputer tidak tidur selama sesi.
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
  4. bila akun testnet memegang posisi yang tidak lagi dipegang akun paper (posisi yatim: program mati setelah
     keadaan engine disimpan tetapi sebelum order keluar terkirim; ditentukan dari posisi di bursa, walau
     ukurannya berbeda dari catatan), posisi itu TIDAK ditutup otomatis
     (keputusan pemilik, 30 Des 2026). Tidak ada order yang dikirim, dan order stop atau take profit sesi itu
     yang masih ada di bursa TIDAK dibatalkan, jadi tetap melindungi posisi. Cermin berhenti (file `KILL`
     ditulis, baris `orphan` di `orders.jsonl`) dan layar menulis besar posisi, sisi akun paper, keadaan order
     stop dan take profit, peringatan bila tidak ada order stop aktif yang sisinya menutup posisi itu (SELL untuk
     LONG, BUY untuk SHORT; order itu tidak diubah), dan langkahnya: (1) tutup posisi itu
     sendiri di Binance Demo Trading, (2) hapus file `KILL`, (3) jalankan ulang dengan `--resume
     --adopt-position`. Saat itu posisi bursa sudah nol, catatan disamakan, dan order stop dan take profit sisa
     sesi dibatalkan. Perubahan ini hanya untuk saat mulai atau lanjut; selama sesi berjalan perilakunya tetap,
     lihat bagian order stop,
  5. bila akun testnet memegang posisi searah dengan akun paper tetapi ukurannya berbeda (program mati di
     candle yang menutup lalu membuka posisi searah), posisi testnet dibiarkan dan ditutup saat akun paper
     keluar. Selisihnya ditulis di terminal ("PERHATIAN") dan di baris `size_note`; hasil trade itu di testnet
     tidak sebanding dengan akun paper.
- Sesi testnet tidak bisa dilanjutkan dengan `--mode paper`, dan sesi paper tidak bisa dilanjutkan dengan
  `--mode testnet`.

Urutan pemeriksaan saat mulai: kunci ada, aturan ukuran order bursa, folder sesi, candle pemanasan, akun
testnet siap (mode satu arah, bersih), baru catatan tracker ditulis. Kegagalan sebelum itu tidak menghabiskan
hitungan pengujian.

## Order stop di bursa

Kegunaan: menjaga posisi testnet saat program mati, koneksi putus, atau komputer tidur. Tanpa ini, stop hanya
dijalankan akun paper, jadi hanya jalan selama program hidup.

Cara kerja:

1. Setelah order masuk terisi, cermin memasang SATU order `STOP_MARKET` dengan `closePosition=true` lewat Algo
   Order API (`POST /fapi/v1/algoOrder`). Order ini hidup di bursa dan, bila terpicu, menutup seluruh posisi
   simbol itu. Ia tidak bisa membuka posisi.
2. Harga pemicu = harga stop akun paper, dibulatkan ke kelipatan harga bursa ke arah yang lebih ketat (LONG ke
   atas, SHORT ke bawah). Pemicu dibandingkan dengan harga kontrak terakhir (`CONTRACT_PRICE`).
3. Niat pemasangan ditulis ke `orders.jsonl` sebelum dikirim, sama seperti order biasa. Nomor buatan klien:
   `nq-<sid>-<waktu kejadian>-s`.
4. Saat akun paper keluar: order stop dibatalkan dulu, pembatalannya dipastikan dengan menanyakan status ke
   bursa, baru order penutup `reduceOnly` dikirim.
5. Bila order stop ternyata sudah terpicu dan SELESAI (status `FINISHED`) dengan posisi nol: catatan posisi
   dikosongkan, baris `stop_filled` ditulis (nomor dan harga isi order hasil pemicuan), dan order keluar akun
   paper untuk posisi itu tidak dikirim. Selama order stop masih dijalankan bursa (`TRIGGERING`, `TRIGGERED`),
   catatan tidak diubah, cermin berhenti, dan order keluar akun paper ditahan; pengecekan berikutnya
   menuntaskannya. Bila order stop selesai tetapi masih ada sisa posisi, sisa itu masuk catatan, cermin
   berhenti, dan order keluar yang ditahan dikirim untuk sisa tersebut.
6. Bila harga stop sudah terlewati saat mau dipasang (bursa menolak dengan kode -2021 atau -4142): posisi
   langsung ditutup dengan order MARKET `reduceOnly`.
7. Tiap pencocokan posisi (`--reconcile-seconds`) juga menanyakan status order stop dan membaca daftar order
   bersyarat terbuka. Stop yang terpicu dikenali di sini; stop yang hilang atau batal padahal posisi masih
   dipegang, dan order bersyarat lain pada simbol itu, menghentikan cermin. Bila bursa tidak bisa ditanya,
   layar menulis bahwa order stop TIDAK PASTI, bukan "terpasang".
8. Saat `--resume`: order stop (lalu take profit) sesi itu ditanyakan ke bursa; sisi dan harga pemicunya diambil dari jawaban
   bursa, bukan dari catatan. Terpicu selama program mati = catatan dikosongkan. Posisi searah tanpa stop,
   atau stop yang sisi atau harganya tidak sesuai, dibatalkan lalu dipasang ulang di harga stop akun paper.
   Order bersyarat lain pada simbol itu (bukan milik sesi; order take profit sesi itu sendiri bukan order
   lain) membuat sesi ditolak.
9. Jawaban pembatalan tidak dipercaya begitu saja. Order stop baru dianggap tidak ada bila bursa menyatakan
   statusnya batal, kedaluwarsa, atau ditolak, atau bila bursa tidak mengenal nomornya DAN daftar order
   bersyarat terbuka tidak memuatnya.

Aturan dasarnya: setelah pemasangan, salah satu harus benar: order stop dipastikan terpasang, posisi sudah
tertutup, atau cermin berhenti. Posisi tanpa stop tidak pernah dibiarkan diam-diam.

Cermin BERHENTI (file `KILL`) bila: order stop ditolak karena sebab lain, nasib pemasangannya tidak diketahui,
jawaban bursa berbeda dari yang diminta (nomor, sisi, atau harga pemicu), order stop tidak bisa dibatalkan atau
dicek, order stop terpicu tetapi belum selesai, atau selesai dengan sisa posisi. Pemasangan
stop dan order penutup tidak pernah dicegah oleh `KILL` karena keduanya mengurangi risiko.

`--reconcile-seconds 0` (pencocokan berkala mati) ditolak selama order stop aktif, karena order stop yang
terpicu hanya dikenali lewat pencocokan itu. Bila sesi dilanjutkan dengan `--no-exchange-stop` dan masih ada
order stop warisan, pencocokan tetap jalan tiap 60 detik sampai order stop itu berakhir.

Mematikan: tambahkan `--no-exchange-stop`. Pakai ini bila Demo Trading ternyata menolak Algo Order (belum
terverifikasi, lihat batasan); cermin kembali berperilaku seperti M6 bagian 2. Take profit bursa ikut mati.

## Saat bursa menolak order (`--on-reject`)

Keputusan pemilik: "tutup penolakan dan dicatat", dan selama sesi berjalan "harus ada order, jadi meskipun
terlewati harus close". Pilihan `--on-reject {close,halt}` (hanya `--mode testnet`):

- `close` (bawaan): penolakan dicatat, cermin berhenti (file `KILL`), lalu akun testnet DIRATAKAN: bila bursa
  masih memegang posisi, posisi itu ditutup dengan order MARKET `reduceOnly`, lalu order take profit dan order
  stop sesi ini dibereskan. Bila bursa tidak memegang posisi (mis. order masuk yang ditolak), tidak ada yang
  ditutup: cukup dicatat dan berhenti.
- `halt`: perilaku lama persis. Cermin berhenti, posisi dan order pengaman dibiarkan untuk diperiksa pemilik.

Aturan keselamatan penutupan:

1. Hanya order MARKET `reduceOnly=true`. Ukuran dan sisi diambil dari posisi BURSA yang baru dicek (bukan
   catatan): posisi positif ditutup SELL, negatif BUY. `reduceOnly` membuat bursa menolak order yang akan
   membuka atau membalik posisi.
2. Order stop TIDAK dibatalkan sebelum posisi bursa dipastikan nol, kecuali bursa menolak order penutup dengan
   -2022 (order reduce-only bertabrakan dengan order terbuka). Urutannya saat -2022: order take profit
   dibatalkan dulu sebelum percobaan berikutnya, karena take profit bukan pelindung. Bila masih ditolak -2022,
   atau take profit memang tidak ada, order stop dibatalkan TEPAT sebelum order penutup berikutnya dikirim
   (keputusan pemilik 30 Des 2026: "boleh"). Akibatnya: bila order penutup itu gagal lagi, posisi tanpa stop
   sampai percobaan berikutnya berhasil; tiap langkah dicatat di `flatten_try`. Penolakan dengan kode lain
   tidak pernah membuat stop dibatalkan. Setelah posisi nol: take profit lalu stop dibatalkan dan dipastikan.
3. Satu order penutup paling banyak per pengecekan (tiap candle dan tiap `--reconcile-seconds`; tanpa loop
   cepat). Nomor order buatan klien deterministik: `nq-<sid>-<waktu mulai penutupan>-f<n>`. Order yang nasibnya
   tidak jelas atau belum berstatus akhir ditanyakan dulu ke bursa sebelum ada order baru; tidak ada order ganda.
4. Bursa diam atau posisi tidak bisa dicek: tidak ada order; dicoba lagi pada pengecekan berikutnya, sampai
   posisi bursa nol. Tiap percobaan dicatat (`flatten_try`) dan ditulis ke layar; halaman Execution
   menampilkan keadaan terakhir (`flatten` di `live.json`).
5. File `KILL` tetap menolak order pembuka, tetapi tidak menghalangi order penutup.
6. Setelah posisi nol dan order pengaman bersih: baris `flat`, dan cermin berhenti dengan alasan "akun testnet
   sudah DITUTUP setelah: ...". Order pembuka tidak dikirim sampai pemilik memeriksa (hapus `KILL`, lalu
   `--resume`).
7. Posisi yatim saat mulai atau `--resume` TETAP tidak ditutup otomatis (keputusan pemilik sebelumnya).
8. Bila program mati saat penutupan belum selesai, `--resume` tidak melanjutkannya: catatan dibangun ulang dari
   `orders.jsonl` (termasuk order penutup), lalu aturan lanjut biasa berlaku (posisi yatim berhenti tanpa
   ditutup; posisi searah akun paper dipasangi stop).

Tabel keputusan selama sesi berjalan:

| Kejadian | `halt` (perilaku lama) | `close` (bawaan) |
|---|---|---|
| Order masuk ditolak, tidak diketahui, atau tidak terisi | Berhenti | Berhenti; posisi bursa (bila ada) ditutup |
| Order keluar ditolak, tidak diketahui, belum selesai, atau hanya terisi sebagian | Berhenti, posisi tertinggal | Posisi ditutup `reduceOnly`, lalu berhenti |
| Order stop ditolak, tidak diketahui, harganya tidak sah, atau jawaban bursa berbeda | Berhenti, posisi tanpa stop | Posisi ditutup, lalu berhenti |
| Harga stop terlewati dan penutupan langsung gagal | Berhenti | Ditutup lagi tiap pengecekan, lalu berhenti |
| Harga take profit sudah terlewati saat dipasang (-2021 atau -4142) | Hanya peringatan; posisi menunggu order keluar akun paper | Posisi ditutup sekarang dengan MARKET `reduceOnly` (`tp_close`), order stop dibatalkan setelah posisi nol, cermin jalan terus. Bila order penutup itu gagal: ditutup lagi tiap pengecekan, lalu berhenti |
| Order stop hilang atau statusnya tidak dikenal saat pencocokan | Berhenti | Posisi ditutup, lalu berhenti |
| Order stop atau take profit terpicu lalu selesai dengan sisa posisi, atau posisi tidak bisa dicek | Berhenti | Sisa ditutup, lalu berhenti |
| Take profit atau stop tidak bisa dibatalkan saat order keluar | Berhenti, order keluar ditahan | Penutupan menggantikan order keluar; stop tetap sampai posisi nol |
| Order pengaman lama belum dipastikan batal saat entry baru | Berhenti, entry tidak dikirim | Berhenti; order pengaman itu dibereskan tiap pengecekan sampai pasti batal |
| Order stop atau take profit terpicu tetapi belum selesai (ditanya ulang beberapa kali dulu; bawaan 5 kali berjarak 0,5 detik) | Berhenti, ditunggu | Berhenti; sisa posisi bursa LANGSUNG ditutup `reduceOnly` (keputusan pemilik 30 Des 2026: "langsung tutup kalau sudah terpicu"). Bila bursa sudah menutupnya sendiri, tidak ada order yang dikirim |
| Masalah pemasangan take profit (tidak diketahui, berbeda, status aneh) | Berhenti, stop tetap | Sama (stop tetap melindungi) |
| Posisi bursa berbeda dari catatan, atau ada order bersyarat milik pihak lain | Berhenti | Sama: bisa menyangkut posisi yang dibuka tangan, jadi tidak ditutup otomatis |
| Posisi yatim saat mulai atau `--resume` | Berhenti tanpa menutup | Sama |

## Order take profit di bursa

Dokumentasi resmi yang dipakai (diperiksa 30 Des 2026):
[New Algo Order](https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/New-Algo-Order)
dan [Error Code](https://developers.binance.com/docs/derivatives/usds-margined-futures/error-code). Menurut
dokumentasi itu: `algoType=CONDITIONAL` menerima `TAKE_PROFIT_MARKET`; `closePosition=true` hanya untuk
`STOP_MARKET` dan `TAKE_PROFIT_MARKET`, tidak boleh bersama `quantity` atau `reduceOnly`, dan bila terpicu menutup
seluruh posisi; `TAKE_PROFIT_MARKET` SELL terpicu saat harga >= pemicu, BUY saat harga <= pemicu (kebalikan
`STOP_MARKET`); pemicu yang akan langsung terpicu ditolak dengan -2021 atau -4142.

Cara kerja:

1. Bila trade akun paper punya `take_profit` yang sah, cermin memasang SATU order `TAKE_PROFIT_MARKET` dengan
   `closePosition=true` di samping order stop, hanya SETELAH order stop dipastikan aktif (status NEW). Trade tanpa
   take profit (NaN atau kosong) hanya dicatat `tp_skipped`, tanpa peringatan.
2. Harga pemicu = harga take profit akun paper, dibulatkan ke kelipatan harga bursa MENJAUHI harga masuk (LONG ke
   atas, SHORT ke bawah), jadi bursa tidak mengambil untung lebih awal daripada akun paper. Pemicu harus di sisi
   untung dari order stop; bila tidak, tidak dipasang. Nomor buatan klien: `nq-<sid>-<waktu kejadian>-t`.
3. Take profit terpicu dan SELESAI dengan posisi nol: catatan dikosongkan (`tp_filled`), order stop BARU
   dibatalkan setelah itu, dan order keluar akun paper untuk posisi itu tidak dikirim.
4. Order stop terpicu dan posisi nol: order take profit dibatalkan.
5. Akun paper keluar (sinyal, stop, take profit, batas waktu): take profit dibatalkan dulu, lalu order stop,
   lalu order penutup `reduceOnly` dikirim. Bila take profit ternyata sedang dijalankan bursa, order penutup
   ditahan sampai pengecekan berikutnya, sama seperti order stop. Bila take profit tidak bisa dibatalkan atau
   dicek (bursa diam), order stop TIDAK dibatalkan dan order penutup ditahan (cermin berhenti); pengecekan
   berikutnya mencoba lagi. Jadi posisi tidak pernah kehilangan order stop karena alur take profit.
6. Saat `--resume`: take profit sesi itu ditanyakan ke bursa. Yang masih aktif dan sesuai dipakai tanpa dipasang
   ulang. Yang sudah tidak aktif dipasang lagi bila akun paper masih memegang posisi dengan take profit. Yang
   sisi atau harganya lain, atau tidak lagi diminta (akun paper tanpa take profit, atau
   `--no-exchange-take-profit`), dibatalkan. Order stop tidak disentuh.
7. Dokumentasi tidak menyebut apakah bursa membatalkan sendiri order `closePosition` pasangannya. Kode ini selalu
   membatalkan sendiri, dan menerima status batal, kedaluwarsa, atau tidak ada sebagai hasil yang benar. Saat
   pencocokan menemukan posisi bursa nol, take profit ditanyakan LEBIH DULU daripada order stop, supaya stop
   pasangan yang sudah dibatalkan bursa tidak dibaca sebagai "posisi tanpa stop".
8. Order pengaman lama tidak boleh menempel ke posisi baru. Bila stop sudah terlewati lalu posisi ditutup
   (`stop_close`), take profit lama langsung dibatalkan. Bila entry baru datang saat catatan posisi nol tetapi
   order stop atau take profit lama masih tercatat, keduanya dibatalkan dulu; bila belum bisa dipastikan
   batal, entry itu tidak dikirim dan cermin berhenti.

Keputusan berhenti atau peringatan (dipilih yang paling aman; order stop tidak pernah dibatalkan karena take
profit gagal):

- Hanya PERINGATAN, cermin jalan terus: take profit ditolak bursa (`tp_rejected`), harga take profit akun
  paper tidak sah, take profit langsung batal atau belakangan hilang (`tp_lost`). Harga yang sudah terlewati
  (`tp_crossed`, -2021 atau -4142) hanya peringatan pada `--on-reject halt`; pada `--on-reject close` (bawaan)
  posisi ditutup sekarang lewat order (`tp_close`), sesuai keputusan pemilik "meskipun terlewati harus close". Alasannya: posisi tetap dilindungi order stop, dan akun paper tetap keluar
  saat take profit-nya tercapai; yang hilang hanya take profit saat program mati.
- BERHENTI (file `KILL`): nasib pemasangan take profit tidak diketahui (`tp_unknown`), jawaban bursa berbeda
  dari yang diminta, status yang tidak dikenal, take profit terpicu tetapi belum selesai, selesai dengan sisa
  posisi, atau tidak bisa dibatalkan atau dicek. Dalam semua keadaan ini order stop tetap terpasang.

Mematikan: tambahkan `--no-exchange-take-profit` (hanya `--mode testnet`). Order stop tetap dipasang; take
profit dijalankan akun paper saja.

## Cara membaca keluaran

Di terminal, baris berawalan `[testnet]`:

```text
[testnet] akun siap: posisi 0.000, order terbuka 0, order stop terbuka 0, saldo bebas 5000 USDT.
[testnet] entry BUY 0.109: FILLED, terisi 0.109 di 87012.40 (selisih dari acuan paper +1.3 bps)
[testnet] order stop terpasang di bursa: SELL seluruh posisi bila harga menyentuh 86110.5.
[testnet] exit SELL 0.109: FILLED, terisi 0.109 di 86950.10 (selisih dari acuan paper +0.8 bps)
```

- Selisih (bps) = beda harga isi testnet dari harga acuan akun paper; positif = lebih buruk bagi kita. Angka
  ini memuat pergerakan harga selama jeda kirim (lihat batasan), jadi bukan ukuran kualitas eksekusi.
- Saat berhenti, ringkasan mencetak jumlah order (dikirim, terisi, ditolak, tidak diketahui, tidak dikirim),
  posisi menurut catatan dan menurut bursa, jumlah order stop (dipasang, terpicu) dan take profit (dipasang, terpicu, gagal) beserta keadaannya, dan
  peringatan bila posisi masih terbuka di akun testnet (dengan atau tanpa order stop yang aktif).

Di halaman Execution, kartu "Akun & posisi" mendapat bagian "Order testnet (uang mainan)": keadaan cermin,
posisi catatan vs akun testnet, jumlah order, order stop di bursa, dan rata-rata selisih harga. Lencana di atas chart berubah
menjadi "Testnet: order uang mainan ke Binance Demo Trading".

## File `orders.jsonl`

Di folder sesi, hanya ditambah (tidak pernah ditulis ulang). Tidak memuat kunci atau tanda tangan.

| `kind` | Arti |
|---|---|
| `session` | Nomor acak sesi (`sid`), dipakai di nomor order buatan klien: `nq-<sid>-<waktu kejadian>-<huruf>` (`e` masuk, `x` keluar, `o` posisi yatim pada sesi lama, `c` tutup karena stop terlewati, `p` tutup karena take profit terlewati, `s` order stop, `t` order take profit, `f<n>` order penutup ke-n dari `--on-reject close`) |
| `start` | Keadaan akun saat mulai atau lanjut: catatan, posisi bursa, order terbuka, saldo bebas |
| `intent` | Niat order, ditulis sebelum dikirim: sisi, qty, `reduce_only`, harga acuan paper |
| `result` | Hasil dari bursa: status, `final` (status akhir atau belum), qty terisi, harga rata-rata, `slip_bps`, `delay_ms`, catatan posisi sesudahnya. `event` bernilai `entry`, `exit`, `stop_close` (penutupan karena harga stop sudah terlewati), `tp_close` (penutupan karena harga take profit sudah terlewati, hanya `--on-reject close`), atau `flatten` (order penutup `--on-reject close`). Catatan sesi lama bisa memuat `orphan` (penutupan otomatis posisi yatim, sudah tidak dipakai) |
| `rejected` | Bursa menyatakan order tidak dijalankan (kode error Binance ikut dicatat) |
| `unknown` | Nasib order tidak diketahui dan bursa tidak menemukannya saat ditanya |
| `resolved` | Niat dari sesi sebelumnya yang tidak ditemukan di bursa saat ditanyakan lagi; atau (`superseded: true`) yang isiannya sudah tercakup catatan posisi yang dicek ke bursa sesudahnya, jadi tidak ditambahkan lagi |
| `skipped` | Kejadian yang tidak dikirim (basi, cermin berhenti, catatan kosong, sudah pernah dikirim) |
| `reconcile` | Hasil pencocokan posisi yang berubah atau tidak cocok |
| `adopt` | Catatan disamakan dengan bursa lewat `--adopt-position`, atau dengan posisi bursa yang sudah nol saat penutupan (`reason`) |
| `size_note` | Saat lanjut: posisi testnet searah dengan akun paper tetapi ukurannya berbeda (dibiarkan, hanya dicatat) |
| `halt` | Cermin berhenti, beserta alasannya |
| `flatten` | Penutupan posisi testnet dimulai (`--on-reject close`): sebab dan catatan saat itu |
| `flatten_try` | Satu langkah penutupan: `outcome` (order penutup dikirim, menunggu order sebelumnya, posisi tidak bisa dicek, order pengaman belum dipastikan batal), nomor percobaan |
| `flat` | Penutupan selesai: posisi bursa nol dan order pengaman bersih; jumlah order penutup (`tries`, 0 = tidak ada yang ditutup) |
| `stop_intent` | Niat memasang order stop, ditulis sebelum dikirim: sisi, harga pemicu, harga stop akun paper |
| `stop` | Order stop dipastikan terpasang (status NEW), beserta nomor dari bursa (`algo_id`) |
| `stop_cancel` | Order stop sudah tidak aktif: dibatalkan sebelum order keluar, berakhir tanpa menutup posisi, atau tidak dikenal bursa dan tidak ada di daftar terbuka (`found: false`) |
| `stop_triggered` | Order stop terpicu tetapi belum selesai (cermin berhenti sampai tuntas) |
| `stop_filled` | Order stop terpicu dan selesai: nomor order hasil pemicuan, harga isi, selisih dari harga pemicu (`slip_bps`, positif = lebih buruk), posisi bursa dan catatan posisi sesudahnya (bukan nol = ada sisa) |
| `stop_crossed` | Bursa menolak pemasangan karena harga stop sudah terlewati (kode -2021 atau -4142); posisi ditutup sekarang |
| `stop_rejected` | Bursa menolak pemasangan karena sebab lain; posisi tanpa stop, cermin berhenti |
| `stop_unknown` | Nasib pemasangan tidak diketahui dan bursa tidak menemukannya saat ditanya; cermin berhenti |
| `stop_lost` | Saat pencocokan: order stop tidak lagi aktif padahal posisi masih dipegang; cermin berhenti |
| `stop_foreign` | Saat pencocokan: ada order bersyarat pada simbol itu yang bukan milik sesi; cermin berhenti |
| `stop_skipped` | Order stop tidak dipasang (harga stop akun paper tidak sah, atau sudah pernah dikirim) |
| `orphan` | Saat lanjut: posisi bursa (`held`) yang tidak dipegang akun paper, dengan catatan cermin (`book`); tidak ada order, order stop dan take profit dibiarkan, cermin berhenti |
| `tp_intent` | Niat memasang order take profit, ditulis sebelum dikirim: sisi, harga pemicu, harga take profit akun paper |
| `tp` | Order take profit dipastikan terpasang (status NEW), beserta `algo_id` |
| `tp_cancel` | Order take profit sudah tidak aktif: dibatalkan, berakhir tanpa menutup posisi, atau tidak ada di bursa |
| `tp_triggered` | Order take profit terpicu tetapi belum selesai |
| `tp_filled` | Order take profit terpicu dan selesai: nomor dan harga isi order hasil pemicuan, posisi sebelum dan sesudah |
| `tp_rejected` | Bursa menolak pemasangan take profit; hanya peringatan, order stop tetap |
| `tp_crossed` | Harga take profit sudah terlewati saat dipasang (-2021 atau -4142); `--on-reject close`: posisi ditutup sekarang (`tp_close`); `halt`: hanya peringatan |
| `tp_unknown` | Nasib pemasangan take profit tidak diketahui; cermin berhenti, order stop tetap |
| `tp_lost` | Saat pencocokan: order take profit tidak lagi aktif; hanya peringatan |
| `tp_skipped` | Take profit tidak dipasang (trade tanpa take profit, harganya tidak sah, atau sudah pernah dikirim) |

## Bila cermin berhenti

1. Baca alasannya di terminal, di halaman Execution, atau di baris `halt` terakhir `orders.jsonl`. Dengan
   `--on-reject close`, tunggu sampai baris `flat` muncul (layar: "akun testnet sudah DITUTUP"); sebelum itu
   cermin masih mencoba menutup posisi di tiap pengecekan, jadi jangan menutup posisi bersamaan dari tangan.
2. Periksa akun Demo Trading: posisi dan order untuk simbol itu.
3. Hentikan sesi (Ctrl+C), samakan posisi akun dengan catatan (biasanya: tutup posisi di Demo Trading), hapus
   file `KILL` di folder sesi, lalu jalankan lagi dengan `--resume` (tambah `--adopt-position` bila posisi
   bursa yang benar).

## Batasan yang perlu diketahui

- Penutupan `--on-reject close` hanya diuji dengan bursa tiruan. Belum pasti: apakah MARKET `reduceOnly`
  ditolak -2022 selama order stop `closePosition` masih terpasang (bila ya, take profit dibatalkan dulu, lalu
  order stop dibatalkan tepat sebelum order penutup berikutnya), kode error bila posisi sudah nol, apakah
  order `reduceOnly` yang dikirim saat order stop sedang dieksekusi bursa diterima atau ditolak, dan apakah
  `find_order` di Demo Trading selalu mengenali order yang nasibnya tidak jelas.
- Belum pernah dijalankan ke server Binance. Sandbox pengembangan tidak bisa menjangkau Binance (HTTP 451),
  jadi semuanya diuji dengan bursa tiruan. Uji pertama ke Demo Trading dilakukan pemilik.
- Order masuk dan order keluar karena sinyal (atau batas lama pegang) dikirim saat candle dasar berikutnya
  MULAI, begitu pesan pertama candle itu datang dari stream (Binance mengirim pembaruan candle berjalan tiap
  250 milidetik bila ada transaksi). Sebelum 31 Des 2026 order itu baru dikirim saat candle tersebut TUTUP,
  jadi telat sekitar 60 detik dari harga acuan paper (terukur 61 detik di sesi `tn2`). Harga acuan paper
  tidak berubah: tetap harga buka candle itu. Belum diukur di Demo Trading sesudah perbaikan.
- Yang masih menunggu candle tutup: keluar karena stop atau take profit di akun PAPER (dinilai dari high dan
  low candle yang sudah tutup, jadi bisa tercatat sampai 60 detik setelah harga menyentuhnya). Di bursa,
  order stop dan take profit sudah terpasang dan terpicu sendiri tanpa menunggu.
- Bila tidak ada transaksi sama sekali di awal candle, pesan pertamanya tidak datang dan eksekusi jatuh ke
  cara lama (saat candle tutup). Untuk BTCUSDT ini praktis tidak terjadi.
- Order stop di bursa belum terverifikasi di Demo Trading. Dokumentasi Binance tidak menyebut apakah Algo
  Order API tersedia di alamat testnet. Bila bursa menolaknya, cermin berhenti dengan alasan "order stop
  ditolak bursa"; jalankan sesi baru dengan `--no-exchange-stop`.
- Order stop terpicu oleh harga TESTNET saat itu juga, sedangkan akun paper menilai stop dari candle pasar
  asli setelah candle tutup. Harga Demo Trading bisa berbeda dari pasar asli, jadi order stop bisa terpicu
  padahal akun paper belum keluar (atau sebaliknya), dan bisa langsung terlewati saat dipasang. Dalam keadaan
  itu akun testnet sudah kosong sedangkan akun paper masih memegang posisi sampai ia keluar sendiri.
- Order take profit di bursa belum terverifikasi di Demo Trading, termasuk apakah `STOP_MARKET` dan
  `TAKE_PROFIT_MARKET` yang sama-sama `closePosition` boleh terpasang bersamaan, kode error yang dipakai saat
  harga take profit sudah terlewati (-2021 atau -4142), dan urutan status take profit yang terpicu. Bila
  bursa menolaknya dengan kode lain, hanya peringatan; pakai `--no-exchange-take-profit` bila perlu. Bila kode
  "sudah terlewati" di Demo Trading ternyata berbeda dari dua kode itu, penutupan `tp_close` tidak berjalan dan
  yang muncul hanya peringatan `tp_rejected`.
- Take profit bursa terpicu oleh harga testnet, sedangkan akun paper menilai take profit dari candle pasar asli
  setelah candle tutup; keduanya bisa keluar di waktu berbeda.
- Yang tidak dijelaskan dokumentasi dan karena itu tidak diandalkan: apakah order stop `closePosition` batal
  sendiri saat posisi ditutup dengan cara lain, kode error saat membatalkan atau menanyakan order stop yang
  sudah batal atau terpicu, dan nomor order hasil pemicuan. Kode ini selalu membatalkan sendiri dan selalu
  memastikan lewat pertanyaan status.
- Dengan `--no-exchange-stop`: bila program mati atau koneksi putus, posisi di akun testnet tetap terbuka
  tanpa pelindung sampai sesi dilanjutkan.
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
  catatan terpotong, posisi yang tidak dipegang akun paper, `--adopt-position`, kunci sesi, pencocokan posisi,
  order stop (pasang, batal, terpicu, terlewati, ditolak, tidak diketahui, hilang, lanjut sesi), dan order take
  profit (pasang, ditolak, terlewati, tidak diketahui, terpicu lalu stop dibatalkan, stop terpicu lalu take
  profit dibatalkan, keluar sinyal membatalkan keduanya, lanjut sesi, posisi yatim tanpa order), dan
  `--on-reject close` (hanya `reduceOnly` dengan ukuran dan sisi dari posisi bursa, stop tidak dibatalkan
  sebelum nol, satu percobaan per pengecekan, ditanya dulu sebelum kirim ulang, `KILL` tidak menghalangi,
  lanjut sesi, posisi yatim tetap tidak ditutup, `halt` sama dengan perilaku lama).
- `_4_execution_n_paper_trade/tests/test_testnet_cli.py`: perintah `--mode testnet` dari ujung ke ujung dengan
  bursa tiruan.
