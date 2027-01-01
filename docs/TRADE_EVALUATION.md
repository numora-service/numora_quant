# Trade Evaluation

Halaman `/terminal/evaluation` menilai trade yang **sudah terjadi**. Halaman ini tidak menjalankan strategi,
tidak membaca data pasar, dan tidak mengirim order. Karena itu membukanya tidak menambah hitungan pengujian.

Kode hitungan: `numora_quant/_quant_core_calculation/_5_evaluation/` (`trade_log.py`, `report.py`, `view.py`,
`snapshot.py`).
Tampilan: `numora_quant/_quant_core_visual/_5_evaluation/`.

## Dua sumber

| Sumber | Dari mana | Uang |
| --- | --- | --- |
| Sesi demo | Folder sesi engine di `runtime/live/<nama>/` (paper, replay, demo, testnet / Binance Demo Trading) | Simulasi |
| Akun asli | Berkas riwayat trade Binance Futures yang diunduh sendiri lalu diimpor | Sungguhan |

Kedua sumber dibawa ke satu bentuk trade yang sama, lalu dinilai dengan hitungan yang sama.

### Sesi demo

Trade dibaca dari `trades.jsonl`, identitas sesi dari `state.json` dan `journal.jsonl`. Bila sesi dicerminkan ke
bursa simulasi (mode testnet / Binance Demo Trading), `orders.jsonl` ikut dibaca untuk bagian Eksekusi.

Hasil trade selalu hasil **akun paper**. Bagian Eksekusi mengukur seberapa jauh isian bursa simulasi meleset
dari harga acuan paper (`slip_bps`; positif = bursa lebih buruk). Selisih itu ikut memuat gerak harga selama
jeda antara candle tutup dan order sampai di bursa.

### Akun asli (impor berkas)

Aplikasi **tidak memakai API key asli**, jadi tidak ada yang ditarik dari akun. Langkahnya:

1. Di Binance buka Futures, Riwayat Order, tab Riwayat Trade, lalu ekspor
   ([panduan resmi Binance](https://www.binance.com/en/support/faq/detail/e21b95dc590e4c13b8f8bdcc9bbc4f82)).
2. Di halaman Trade Evaluation pilih **Akun asli**, lalu seret berkasnya ke kotak impor.
3. Isi **Modal awal (USDT)** bila ingin angka persen. Boleh dikosongkan.

Berkas yang diterima: CSV, XLSX, atau JSON. Isian berkas disimpan di `runtime/real/<nama>.jsonl`. Folder
`runtime/` tidak ikut ke GitHub, jadi data akun tetap di komputer sendiri. Tombol tempat sampah menghapusnya.

Kolom yang dikenali (huruf besar kecil dan tanda baca diabaikan):

| Isi | Nama kolom yang diterima | Wajib |
| --- | --- | --- |
| Waktu | `time`, `Date(UTC)`, `Time(UTC)`, `date`, `datetime`, `timestamp` | ya |
| Simbol | `symbol`, `pair`, `contract` | ya |
| Sisi | `side`, `direction` (isi BUY atau SELL) | ya |
| Harga | `price`, `avgPrice` | ya |
| Jumlah | `qty`, `quantity`, `executedQty`, `size` | ya |
| Fee | `commission`, `fee` (boleh berisi "0.32 USDT") | tidak |
| Aset fee | `commissionAsset`, `Fee Coin` | tidak |
| Laba terealisasi | `realizedPnl`, `Realized Profit`, `Closed PNL` | tidak |
| Maker | `maker`, `role` | tidak |
| Mode hedge | `positionSide` | tidak |

Baris pertama tiap kelompok adalah nama resmi `GET /fapi/v1/userTrades`
([dokumentasi Binance](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/trade)).
Nama lainnya adalah nama yang umum dipakai berkas ekspor.

**Asumsi yang belum terverifikasi:** susunan kolom berkas ekspor dari situs Binance tidak tertulis di
dokumentasi resmi dan belum dicoba dengan berkas sungguhan. Bila berkas ditolak, pesan galat menyebut kolom yang
ada di berkas; laporkan daftar itu supaya nama kolomnya ditambahkan. Waktu tanpa zona dibaca sebagai UTC.

## Dari isian menjadi trade

Berkas riwayat memuat **isian** (satu baris per isian order), bukan trade utuh. Aturan penyusunannya, dihitung
terpisah per simbol (dan per `positionSide` pada mode hedge):

- Satu trade = posisi dari kosong sampai kembali tepat nol.
- Isian yang membalik posisi dipecah: bagian penutup masuk trade lama, sisanya membuka trade baru. Fee dibagi
  menurut jumlah; laba terealisasi seluruhnya milik bagian penutup.
- Harga masuk dan keluar = rata-rata tertimbang jumlah.
- Hasil kotor = jumlah laba terealisasi dari berkas. Bila kolomnya tidak ada, dihitung dari harga masuk rata-rata.
- Hasil bersih = hasil kotor dikurangi fee.

Yang **tidak** dinilai, dan selalu dilaporkan di layar:

- Isian penutup tanpa pembuka (berkas mulai di tengah posisi). Unduh dari tanggal saat posisi masih kosong.
- Posisi yang belum tertutup di akhir berkas.
- Fee yang dibayar dengan aset lain (mis. BNB): tidak dikurangkan, karena nilainya dalam USDT tidak ada di berkas.
- Funding: tidak ada di berkas riwayat trade. Hasil bersih akun asli **belum dipotong funding**.
- R (hasil dibagi risiko awal): berkas tidak memuat stop awal, jadi tidak bisa dihitung.

## Enam kartu

1. **Sumber**: pilih Sesi demo atau Akun asli, saringan tanggal masuk, sisi, dan simbol, lalu keterangan sumber.
2. **Ringkasan**: kesimpulan tertulis yang mengikuti angka, peringatan, lalu angka ringkas.
3. **Biaya dan eksekusi**: fee, slippage, funding, biaya per nilai transaksi (bps), dan mutu eksekusi.
4. **Kurva hasil**: hasil bersih kumulatif dan penurunan dari puncak, satu titik tiap trade selesai.
5. **Rincian**: per nama hari, jam masuk, sisi, alasan keluar, simbol, bulan, dan sebaran R.
6. **Snapshot dan daftar trade**: chart satu hari untuk trade terpilih, lalu tabel satu baris per trade
   (terbaru di atas). Klik baris untuk melihat snapshot trade itu.

## Snapshot satu trade

Snapshot menggambar trade terpilih di atas candle, memakai chart yang sama dengan chart Simulasi (TradingView
Lightweight Charts lewat `assets/numora_live_chart.js`). Saat halaman dibuka, yang tampil adalah trade terbaru.

Cara pakai:

1. Klik satu baris di tabel, atau tekan `‹` dan `›`, atau isi nomor trade lalu tekan **Tampilkan**.
2. **Timeframe (menit)** bebas diisi 1 sampai 1440 (mis. 5, 15, 45, 60), lalu tekan **Tampilkan**. Tombol
   **Otomatis** kembali ke 15 menit; bila 15 menit tidak bisa disusun dari catatan sesi, dipakai timeframe sesi.
3. Tombol perbesar, perkecil, dan tampilkan semua candle ada di kanan. Saklar "Zoom roda mouse" bawaannya mati,
   jadi roda mouse menggulir halaman.

Hari yang digambar = hari trade itu **masuk**, dari 08.00 WITA sampai 08.00 WITA besoknya. Bila trade keluar di
hari lain, chart diperpanjang sampai akhir hari keluar, paling banyak 7 hari.

| Gambar | Arti |
| --- | --- |
| Garis putih | Harga masuk |
| Area merah tipis | Jarak harga masuk ke stop loss (risiko yang dipasang) |
| Area hijau tipis | Jarak harga masuk ke take profit (bila dipasang) |
| Area hijau atau merah pekat | Jarak harga masuk ke harga keluar (hasil) |
| Panah dan `#nomor` | Candle masuk. Titik = candle keluar, dengan alasan keluar dan hasil dalam R |
| Garis tepi putih | Trade yang sedang dipilih; trade lain di hari yang sama ikut digambar tanpa garis tepi |

Di bawah chart ada rinciannya: waktu dan harga masuk, keluar, stop loss, take profit (dengan jarak persen dari
harga masuk), hasil bersih, hari yang digambar, dan asal candle.

Asal candle:

- **Sesi demo**: candle yang dicatat sesi itu sendiri. Kelipatan timeframe sesi memakai `bars.jsonl`; angka lain
  memakai `base.jsonl` (candle dasar, bawaan 1 menit). Sesi lama tanpa `base.jsonl` hanya bisa digambar pada
  timeframe sesi dan kelipatannya. Candle hanya ada sejak sesi dijalankan.
- **Akun asli**: candle 1 menit dari store aplikasi (diisi lewat tab Download). Bila hari itu belum diunduh,
  layar memintanya.
  Pembacaan melewati pemeriksaan holdout yang sama dengan chart Simulasi, jadi trade yang harinya di dalam
  holdout (1 Mei sampai 25 Des 2026) **tidak digambar**; angka dan tabelnya tetap tampil.

Batasan snapshot:

- Berkas riwayat trade akun asli tidak memuat stop loss dan take profit, jadi untuk akun asli hanya harga masuk
  dan keluar (rata-rata tertimbang isiannya) yang digambar.
- Sesi demo menggambar stop dan take profit **awal** yang tercatat pada trade itu. Stop yang digeser di tengah
  trade tidak digambar sebagai garis bergerak.
- Snapshot hanya untuk melihat. Pola yang tampak di chart adalah dugaan, bukan bukti; aturan baru tetap harus
  diuji lewat backtest yang tercatat.

## Cara membaca angkanya

| Angka | Arti |
| --- | --- |
| Hasil bersih | Hasil sesudah semua biaya yang tercatat. |
| Profit factor | Jumlah untung dibagi jumlah rugi. Di bawah 1 berarti rugi. |
| Rata-rata R | Rata-rata hasil dibagi risiko awal. -1R = kena stop penuh. |
| Penurunan terdalam | Jarak terjauh dari puncak hasil kumulatif ke lembah sesudahnya. |
| Biaya per nilai transaksi | Biaya dibagi nilai transaksi, dalam bps (1 bps = 0,01%). Bandingkan dengan biaya backtest. |
| t dan p | Uji t satu sisi: apakah rata-rata per trade di atas nol. p kecil = sulit dijelaskan kebetulan. |
| Porsi, Menang | Persen pada tabel Rincian. Makin pekat warnanya makin besar persennya; bukan tanda baik atau buruk. |

Hari dimulai 08.00 WITA (00.00 UTC). Semua waktu ditampilkan dalam WITA.

## Batasan

- Di bawah 30 trade, halaman menyatakan angkanya belum cukup untuk kesimpulan apa pun.
- Nilai p **tidak dikoreksi** multiple testing. Melihat banyak sesi, banyak saringan, atau banyak baris Rincian
  berarti banyak perbandingan; yang tampak bagus sering hanya kebetulan.
- Baris Rincian tidak boleh dijadikan aturan strategi tanpa pengujian yang tercatat di tracker.
- Penurunan dihitung tiap trade selesai, jadi penurunan di tengah trade yang masih terbuka tidak terlihat.
- Hasil sesi demo adalah hasil akun paper dengan model biaya; bukan bukti hasil uang sungguhan.
- Halaman ini tidak pernah menyatakan sebuah strategi layak. Putusan layak hanya datang dari checklist backtest.

## Tes

```bash
python -m pytest numora_quant/_quant_core_calculation/_5_evaluation numora_quant/_quant_core_visual/_5_evaluation
```

Tes tidak memakai jaringan dan hanya menulis ke folder sementara.
