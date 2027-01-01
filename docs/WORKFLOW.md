# Alur kerja: Research, Strategy, Backtesting

Dokumen ini menjawab satu pertanyaan: dari mengamati pasar sampai punya hasil uji, langkahnya apa, dan bagian mana
yang sudah tersambung otomatis. Ditulis 1 Jan 2027; status strategi saat itu: belum ada yang LAYAK.

## Urutan kerja

| Langkah | Halaman | Yang dikerjakan | Hasilnya |
|---|---|---|---|
| 1. Data | Data & Research, tab Download | Unduh candle, transaksi, open interest, funding | Berkas parquet di store |
| 2. Amati | Data & Research (TPO, Volume Profile, Footprint, Seasonal, ML) dan Strategy, Simulasi, chart **Bebas** | Cari pola dengan mata, indikator, skrip, profil | Dugaan, belum bukti |
| 3. Tulis aturan | Berkas Python strategi (lihat `docs/BACKTEST.md`, "Menambah strategi") | Dugaan ditulis sebagai aturan masuk, stop, keluar | Strategi terdaftar di `STRATEGY_REGISTRY` |
| 4. Uji | Backtesting & Optimization | Pilih strategi, rentang, biaya; jalankan backtest atau walk-forward | Satu catatan di tracker, arsip trade, putusan checklist |
| 5. Periksa | Strategy: Daftar, Detail, Bandingkan, Simulasi chart **Pengujian**, Risk | Lihat skor, trade di atas candle, Monte Carlo | Keputusan: buang, perbaiki, atau lanjut |
| 6. Jalankan | Execution (replay, paper, Demo Trading) | Strategi yang sama berjalan di live engine | Sesi dengan trade dan selisih eksekusi |
| 7. Evaluasi | Trade Evaluation | Baca hasil sesi | Perbandingan dengan backtest |

## Yang sudah tersambung otomatis

- **Satu store data.** Candle, transaksi, open interest, funding, dan opsi yang diunduh di langkah 1 dipakai semua
  halaman. Tidak ada salinan kedua.
- **Hitungan profil dan navigator tanggal.** TPO, Volume Profile, dan Footprint di chart Simulasi memakai hitungan
  yang sama dengan tab Research. Tanggal yang dipilih di navigator tanggal berlaku di keduanya.
- **Fitur strategi dan live engine.** Fitur seperti ATR dan Donchian dihitung oleh kode yang sama untuk backtest
  dan untuk live engine (ada tes paritasnya), jadi sinyal backtest dan sinyal live tidak bisa berbeda rumus.
- **Backtest ke Strategy.** Setiap backtest atau walk-forward menulis catatan ke tracker dan arsip trade. Halaman
  Strategy membacanya: Daftar dan skor, Detail, Bandingkan, chart Pengujian (trade di atas candle), dan Risk
  (Monte Carlo dari trade arsip).
- **Strategi ke Execution.** Nama strategi dan parameternya dipakai live engine apa adanya, dengan risk engine
  yang sama dengan backtest.
- **Holdout dan hitungan pengujian.** Berlaku di semua halaman: holdout tidak dibaca di mana pun sebelum evaluasi
  final, dan setiap pengujian menambah hitungan.

## Yang belum tersambung

- **Temuan Research tidak otomatis menjadi strategi.** Langkah 3 masih ditulis tangan sebagai fungsi Python
  `(candle, parameter) -> tabel sinyal` lalu didaftarkan. Belum ada cara membuat strategi lewat klik.
- **Skrip indikator gaya Pine hanya untuk dilihat.** Backtest dan live engine tidak membacanya. Skrip yang terlihat
  bagus di chart tetap harus ditulis ulang sebagai strategi untuk diuji.
- **Chart Bebas tidak menjalankan aturan.** Ia menggambar candle, indikator, skrip, dan profil. Mencoba aturan
  masuk dan keluar tempatnya di halaman Backtest, karena di sana biaya dihitung dan pengujiannya tercatat.
- **Portofolio kosong** sampai ada dua strategi LAYAK. Pembanding model ML belum punya tampilan.
- **Hasil Trade Evaluation tidak otomatis kembali ke Strategy.** Membandingkan sesi dengan backtest masih dibaca
  sendiri.

## Aturan yang menjaga alurnya

1. Dugaan dari langkah 2 bukan bukti. Pola yang ditemukan dengan melihat chart mudah kebetulan.
2. Setiap kali aturan diuji di langkah 4, hitungan pengujian bertambah, dan ambang signifikansinya ikut naik.
3. Holdout (1 Mei sampai 25 Des 2026) hanya dibuka sekali, di evaluasi final, dan pembukaannya dicatat.
4. Strategi baru boleh ke langkah 6 dengan uang simulasi. Order uang sungguhan tidak ada tanpa izin eksplisit.
