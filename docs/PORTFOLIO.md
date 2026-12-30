# Portofolio strategi

Buka **Strategy › Portofolio** untuk melihat bagaimana pembagian modal memengaruhi risiko gabungan.
Selama belum ada dua strategi yang memenuhi syarat, layar hanya menjelaskan cara kerja dan alasan
strategi belum ikut. Tidak ada contoh angka, grafik kosong, atau penggantian dengan strategi yang hampir lolos.

## Syarat untuk ikut

1. Ambil hasil historis terakhir setiap strategi terdaftar, menurut urutan catatan di tracker. Hanya
   backtest dan walk-forward yang dihitung. Replay, sesi paper, dan pemeriksaan mesin bukan hasil historis.
2. Putusan terakhir harus `LAYAK`. Hasil yang menyentuh holdout atau tidak punya tanda bebas holdout yang
   sah tidak boleh ikut. Hasil lama yang lebih baik tidak dipakai sebagai pengganti.
3. Arsip di `research/runs/<ID>/` harus terbaca dan cocok dengan catatan. Pemeriksaan mencakup waktu, isi
   berkas, identitas strategi, jumlah trade, biaya, dan modal. Tanpa deret harian yang sah, strategi ditolak.
   Lihat [panduan arsip](BACKTEST.md).
4. Harus ada sedikitnya 32 tanggal bersama: 30 untuk menentukan bobot, lalu sedikitnya dua untuk menghitung
   variasi harian. Bila data setelah pembobotan kurang dari 30 hari, layar memberi peringatan. Ini batas
   kerja tampilan, bukan jaminan bahwa data sudah cukup untuk membuat keputusan.

Tabel **Strategi yang belum ikut** menyebut butir checklist yang gagal bila tersedia. Tanda `-` berarti
putusan belum tersedia atau tidak boleh ditampilkan. Tekan **Muat ulang** setelah tracker atau arsip berubah.

## Cara membaca

- **Bobot** adalah porsi modal tiap strategi. Angka lebih pekat berarti lebih tinggi dalam kolom yang sama.
  Bobot tidak negatif dan berjumlah 100% sebelum pembulatan.
- **Kontribusi risiko** menunjukkan porsi varians gabungan pada periode penentuan bobot. Jika dua strategi
  menyerap modal yang sama, belum tentu keduanya menyumbang risiko yang sama. Nilai negatif berarti strategi
  meredam gejolak gabungan. Jika varians gabungan nol, kontribusi ditulis `-`.
- **Trade dan biaya** berasal dari seluruh catatan sumber masing-masing, bukan jumlah transaksi baru atau
  biaya untuk menyesuaikan bobot. Jumlah pengujian adalah hitungan menyeluruh di tracker, bukan jumlah
  strategi atau banyaknya pilihan metode.
- **Kurva** mulai di indeks 100 setelah masa penentuan bobot. Angka 90 berarti modal 10% di bawah nilai
  awal. Penurunan terdalam dihitung dari puncak sebelumnya, termasuk titik awal. Angka harian tidak
  memperlihatkan penurunan di tengah hari.
- **Volatilitas tahunan** adalah simpangan baku sampel perubahan harian dikali akar 365. Ini ukuran besar
  gejolak, bukan perkiraan arah atau keuntungan.

## Pembagian modal

- **Sama rata** memberi tiap strategi bagian yang sama. Ini pembanding sederhana tanpa perkiraan korelasi.
- **HRP** mengelompokkan strategi yang pergerakannya mirip. Jarak antara dua strategi adalah akar dari
  setengah selisih antara satu dan korelasi. Pengelompokan memakai jarak antarpasangan terdekat
  (single linkage). Daun pohon menentukan urutan strategi. Daftar dibelah dua berulang kali. Dalam
  setiap belahan, perkiraan varians kelompok memakai bobot internal berbanding terbalik dengan varians
  masing-masing. Kelompok dengan varians lebih besar mendapat bagian lebih kecil. Rujukan:
  [Marcos López de Prado, Building Diversified Portfolios that Outperform Out-of-Sample (2016)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2708678).
- **Varians minimum** mencari bobot yang membuat varians gabungan paling kecil berdasarkan kovarians
  sampel. Optimasi memakai SLSQP dengan total bobot satu dan tanpa posisi negatif. Bobot bisa terkumpul
  pada satu strategi. Tidak ada sasaran Sharpe maksimum: rata-rata hasil harian sulit ditaksir dari
  riwayat pendek. Rujukan: [Harry Markowitz, Portfolio Selection (1952)](https://www.jstor.org/stable/2975974).

Jika matriks kovarians singular, beberapa deret tidak memberikan informasi risiko yang berbeda. Layar
memberi peringatan dan tidak menampilkan varians minimum. HRP tetap bisa dipakai tanpa membalik matriks
jika tiap strategi punya variasi dan risiko kelompok dapat dibagi. Jika ada strategi yang sama sekali
tidak berubah, gunakan sama rata. Korelasi mulai 0,98 juga memicu peringatan. Tidak ada perpindahan
otomatis ke metode lain.

## Tanggal dan batasan

Return tiap strategi adalah perubahan relatif modal dari arsip harian setelah biaya yang tercatat.
Tanggal mengikuti UTC. Akhir hari ditampilkan pukul 08.00 WITA keesokan harinya. Hanya tanggal dengan
data lengkap untuk semua strategi yang dipakai. Hari di luar irisan dilewati, tidak diisi nol. Perubahan
yang melintasi jeda beberapa hari juga dilewati karena bukan perubahan satu hari.

Bobot ditentukan sekali dari 30 tanggal bersama pertama. Untuk setiap hari berikutnya, perubahan gabungan
adalah jumlah perubahan tiap strategi dikali bobotnya. Kurva mengandaikan porsi modal kembali ke bobot
tersebut setiap hari tanpa biaya tambahan. Kontribusi risiko dihitung sebagai bobot strategi dikali
kovariansnya terhadap gabungan, dibagi varians gabungan, semuanya pada 30 tanggal pertama.

Pemilihan strategi menggunakan putusan yang diketahui **sekarang**. Kurva ini ilustrasi historis,
bukan hasil uji portofolio yang dipilih dan dijalankan pada masa lalu. Korelasi bisa berubah, terutama
jika semua strategi memperdagangkan simbol yang sama. Pembagian modal tidak membuat strategi rugi jadi
untung. Halaman ini tidak mengirim order, menjalankan backtest, atau menambah hitungan pengujian.

Kode berada di `_3_backtest_n_optimizing/portfolio.py` dan `portfolio_view.py`. Tes hitungan tangan,
ketergantungan waktu, dan seleksi arsip ada di `tests/test_portfolio.py` dalam folder yang sama.
