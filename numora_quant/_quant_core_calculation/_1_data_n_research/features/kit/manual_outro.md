## Warna siap pakai

`color.aqua`, `color.black`, `color.blue`, `color.fuchsia`, `color.gray`, `color.green`, `color.lime`,
`color.maroon`, `color.navy`, `color.olive`, `color.orange`, `color.purple`, `color.red`, `color.silver`,
`color.teal`, `color.white`, `color.yellow`. Warna juga boleh ditulis langsung: `"#2962FF"` atau
`"rgba(41,98,255,0.5)"`.

## Pilihan gaya

| Untuk | Pilihan |
| --- | --- |
| `style` pada `s.plot` | {plot_styles} |
| Gaya garis (`linestyle`, `style` pada `s.line`, `border_style`, `line_style`) | {line_styles} |
| `extend` | {extends} |
| `xloc` | {xlocs} |
| `style` pada `s.plotshape` | {shapes} |
| `location` pada `s.plotshape` | {locations} |
| `size`, `text_size` | {sizes} |
| `style` pada `s.label` | {label_styles} |
| `yloc` pada `s.label` | {ylocs} |

## Yang belum ada

Supaya tidak dicari-cari: bagian Pine berikut belum dibuat.

- `barcolor` (mewarnai candle), `plotchar`, `plotarrow`, `plotcandle`, `plotbar`.
- `table` (tabel di sudut chart) dan `linefill`.
- `tooltip` pada label, `textalign`, dan gaya garis panah.
- `alert` dan `alertcondition`, serta semua `strategy.*` (strategi diuji lewat backtest, bukan lewat skrip chart).
- `request.security` untuk simbol lain. Timeframe lebih besar dari simbol yang sama: `timeframe.htf`.
- `input.string`, `input.color`, `input.source`, `input.timeframe`. Yang ada: `inputs.int`, `inputs.float`,
  `inputs.bool`.
- Menghapus atau mengubah objek gambar setelah dibuat (`box.delete`, `line.set_xy1`, ...). Skrip dijalankan
  ulang dari awal tiap kali chart dimuat, jadi cukup gambar keadaan akhirnya.
- Menggambar dengan mouse (garis atau kotak manual).
- Skrip baru tampil di chart Simulasi. Chart live di halaman Execution belum menampilkannya.

## Batas

- Paling banyak {max_objects} objek per jenis (`box`, `line`, `label`, `polyline`) per skrip. Yang lebih lama dibuang dan ada catatannya di bawah chart.
- Paling banyak 64 plot dan 64 hline per skrip.
- Skrip `overlay=False` wajib punya paling sedikit satu `s.plot` di panelnya.
