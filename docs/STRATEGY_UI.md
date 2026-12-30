# Halaman Strategy: daftar, detail, perbandingan (M8), metode (M9)

Alamat: `http://localhost:3000/terminal/strategy_n_risk` (tab Strategy). Tab Risk di halaman yang sama belum
diisi.

Halaman ini PENAMPIL. Ia membaca dua hal dan tidak menulis apa pun:

- daftar strategi terdaftar (`STRATEGY_REGISTRY`), dan
- catatan pengujian di `research/test_tracker.jsonl`.

Membuka halaman tidak menjalankan pengujian, tidak membaca candle, dan tidak menambah jumlah pengujian. Semua
angka adalah angka yang tersimpan saat pengujian dijalankan (`scripts/run_backtest.py`); tidak ada yang
dihitung ulang. Angka masa lalu bukan janji hasil ke depan.

## Empat sub-tab

| Sub-tab | Isi | Kegunaan |
| --- | --- | --- |
| Daftar | Satu baris per strategi terdaftar, urut peringkat skor komposit | Melihat strategi apa saja yang ada, sudah diuji berapa kali, dan putusan checklist-nya |
| Detail | Tiga kartu (Strategi, Kondisi uji, Hasil tersimpan), tabel checklist, lipatan walk-forward, riwayat catatan | Memeriksa satu strategi: diuji dengan data, biaya, dan aturan risiko apa, lalu hasilnya |
| Bandingkan | Dua strategi pada baris yang sama | Melihat dua hasil berdampingan, dengan peringatan bila kondisi ujinya tidak sama |
| Metode | Katalog Method Library: tabel metode per tier dan tiga kartu rincian metode terpilih | Melihat metode apa yang ada, untuk apa, cara membacanya, batasannya, dan statusnya. Lihat `docs/METHOD_LIBRARY.md` |

Tombol bulat di kanan atas (Muat ulang) membaca lagi daftar strategi dan catatan pengujian. Halaman tidak
memperbarui diri sendiri.

## Cara membaca angka

- Putusan: hasil checklist tujuh butir yang tersimpan di catatan. `LAYAK` hanya bila tidak ada butir `GAGAL`
  dan tidak ada `PERIKSA MANUAL`. Selain itu `BELUM LAYAK`. Putusan bukan rekomendasi.
- Pengujian: berapa kali strategi itu diuji, termasuk sesi paper. Makin banyak yang dicoba, makin mudah satu
  hasil tampak bagus karena kebetulan.
- Bukti: nomor catatan dan metodenya. Backtest = satu kali jalan dengan parameter tetap. Walk-forward =
  parameter dipilih di data latih lalu dipakai di data uji yang belum dilihat.
- Rentang data: dalam WITA. Ujung kanan tidak ikut ("sampai sebelum").
- Biaya: fee + slippage, ditambah funding bila dihitung, dalam USDT.
- Hasil bersih: perubahan modal setelah biaya, dalam persen.
- Drawdown: penurunan terdalam dari puncak modal.
- R: hasil satu trade dibagi risiko yang dipasang. Rata-rata R di bawah nol berarti rata-rata trade rugi.
- p sebelum koreksi: peluang hasil sebagus ini muncul bila strategi tidak punya keunggulan.
- p terkoreksi: p dikali jumlah pengujian sekeluarga saat catatan dibuat. Baru disebut signifikan bila di bawah
  0,05. Angka ini tidak dihitung ulang walaupun jumlah pengujian sekarang sudah bertambah.
- Teks persentase hasil bersih memakai satu warna. Yang lebih terang = angkanya lebih tinggi di tabel itu.
  Terang bukan tanda layak.
- `-` berarti tidak tercatat. Kosong tidak pernah ditulis sebagai nol.

## Skor komposit dan peringkat

Prompt induk meminta Daftar diurutkan dengan skor komposit dan memberi peringatan bila trade kurang dari 30.
Rumus dan bobot di bawah adalah ASUMSI yang bisa diubah pemilik (`SCORE_PARTS` di `strategy_view.py`).

Skor 0 sampai 100 dijumlah dari lima bagian. Tiap bagian dipotong ke 0 sampai 1 lalu dikali bobotnya:

| Bagian | Bobot | Nilai penuh (1) bila | Nol bila |
| --- | --- | --- | --- |
| Sharpe tahunan | 30 | Sharpe 2,0 atau lebih | Sharpe 0 atau minus |
| Hasil tahunan dibanding drawdown terdalam | 25 | hasil setahun 3 kali drawdown terdalam | hasil setahun nol atau minus |
| Periode positif | 20 | semua periode kalender positif | tidak ada periode positif |
| Profit factor | 15 | profit factor 2,0 atau lebih | profit factor 1,0 atau kurang |
| Signifikansi | 10 | p terkoreksi keluarga 0 | p terkoreksi keluarga 1 |

Aturan:

1. Hasil bersih disetahunkan dari hasil bersih dan jumlah hari yang tercatat (bunga majemuk, 365 hari).
2. Strategi yang hasil bersihnya nol atau minus setelah biaya mendapat skor 0, berapa pun nilai bagiannya.
   Tanpa aturan ini strategi yang rugi masih mengumpulkan angka dari periode yang kebetulan positif.
3. Tidak ada skor sebagian. Satu bahan tidak tercatat membuat skor ditulis `-`. Sama halnya bila p terkoreksi
   di luar 0 sampai 1 (catatan rusak), atau jumlah trade bukan bilangan bulat (tanpa nomor peringkat).
4. Peringkat 1 = skor tertinggi. Skor sama diurutkan menurut nama.
5. Strategi dengan kurang dari 30 trade diberi peringatan "Kurang dari 30 trade: angka belum bisa dipegang"
   dan TETAP diberi nomor peringkat (keputusan pemilik 30 Des 2026: cukup peringatan). Baca nomornya dengan
   hati-hati: dengan trade sesedikit itu urutan lebih banyak ditentukan kebetulan. Strategi tanpa nomor
   peringkat (tanpa hasil, tanpa skor, atau jumlah trade tidak tercatat) berada di bawah, urut nama.
6. Skor memakai catatan yang sama dengan kolom lain (catatan hasil terakhir). Catatan yang menyentuh holdout
   tidak pernah diberi skor.

Yang perlu diingat: peringkat hanya mengurutkan, tidak menyatakan layak. Peringkat 1 pun bisa BELUM LAYAK.
Skor tidak masuk ke tracker dan tidak mengubah putusan checklist. Membandingkan skor dua strategi yang diuji
dengan metode atau rentang data berbeda tidak setara; sub-tab Bandingkan menampilkan peringatannya.

## Aturan pemilihan bukti

1. Hasil satu strategi adalah catatan TERAKHIR berjenis `backtest` atau `walk_forward`. Catatan `replay`
   dipisah (keputusan pemilik 30 Des 2026): tidak menjadi hasil historis, tidak ikut peringkat, dan tidak ikut
   Bandingkan; ia hanya dihitung dan muncul di Riwayat dengan label Replay. Tidak ada
   pemilihan hasil terbaik. Bila catatan terakhir tidak lengkap, isian yang kosong ditulis `-`; catatan lain
   tidak dipakai sebagai gantinya.
2. Catatan yang menyentuh holdout tidak pernah ditampilkan. Yang ditolak: catatan bertanda
   `touches_holdout = true`, catatan tanpa tanda itu, dan catatan bertanda `false` yang rentang datanya atau
   rentang salah satu lipatannya jelas bersinggungan dengan holdout proyek (1 Mei sampai 25 Des 2026).
   Hitungan pengujiannya tetap dijumlahkan, dan catatannya tetap muncul di Riwayat tanpa angka.
3. Sesi paper, replay, cek paritas mesin, riset lama, dan penilaian model bukan hasil historis strategi. Mereka hanya
   ikut dihitung dan muncul di Riwayat. Hasil sesi paper dan testnet ada di halaman Execution.
4. Bila file catatan rusak atau ada hitungan yang tidak sah, halaman menampilkan pesan dan mengosongkan semua
   angka. Jumlah pengujian parsial tidak pernah ditampilkan.

## Sub-tab Bandingkan

Tabel tidak memuat selisih, skor, peringkat, atau pemenang. Di atas tabel muncul peringatan untuk tiap kondisi uji
yang berbeda atau tidak diketahui: metode pengujian, rentang data, simbol atau pasar, timeframe, modal awal,
aturan risiko, dan tarif biaya. Selama ada peringatan, angka kedua kolom tidak sebanding: bedanya bisa berasal
dari periode atau metode, bukan dari strateginya.

## Batasan

- Saat ini ada tiga strategi (`donchian_breakout`, `random_entry`, `tsmom`) dan ketiganya `BELUM LAYAK`.
- Portofolio (gabungan beberapa strategi) belum ada: butuh kurva modal per catatan, yang belum diarsipkan.
- Hanya ringkasan yang tersimpan di tracker. Kurva modal dan daftar trade tidak disimpan per nomor catatan,
  jadi tidak ada chart di halaman ini.
- Catatan `replay` hanya muncul di Riwayat. Angka hasilnya belum punya tampilan sendiri di halaman ini.
- Keterangan butir checklist disalin apa adanya dari catatan, jadi angka di dalamnya memakai titik desimal.
- Di layar sempit (ponsel) menu samping memakan sebagian besar lebar; tabel digulir ke samping.

## Letak kode

| Bagian | File |
| --- | --- |
| Logika (murni, tanpa Reflex) | `numora_quant/_quant_core_calculation/_3_backtest_n_optimizing/strategy_view.py` |
| Tes | `numora_quant/_quant_core_calculation/_3_backtest_n_optimizing/tests/test_strategy_view.py` |
| Katalog metode (murni) | `numora_quant/_quant_core_calculation/_2_strategy/methods/catalog.py` |
| State | `numora_quant/_quant_core_visual/_2_strategy/_states.py` |
| Tampilan | `numora_quant/_quant_core_visual/_2_strategy/index.py` |

## Menambah hasil

Strategi baru didaftarkan di `STRATEGY_REGISTRY`, lalu diuji dari terminal:

```bash
python scripts/run_backtest.py --strategy donchian_breakout --tf 60 --start 2024-01-01 --end 2026-04-30 \
  --family "setup 1 jam" --hypothesis "..."
```

Setiap kali perintah ini dijalankan, jumlah pengujian bertambah dan p terkoreksi makin berat. Tulis hipotesis
dan kriteria lulusnya sebelum menjalankan.
