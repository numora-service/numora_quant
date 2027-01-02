# Binance: fakta yang dipakai kode dan sumbernya

Semua angka di halaman ini diambil dari dokumentasi resmi Binance pada **29 Des 2026** (bagian order
bertanda tangan: **30 Des 2026**). Binance mengubah
detailnya dari waktu ke waktu, jadi cek ulang tautannya sebelum mengubah `io/binance_endpoints.py`
(konstanta `CHECKED_ON` di file itu mencatat tanggal pengecekan terakhir).

Kode di M1 hanya memakai endpoint publik. Tidak ada API key yang dibaca, diminta, atau disimpan. Satu-satunya
kode yang membaca kunci adalah `io/binance_signed.py` (M6 bagian 2): kunci TESTNET dari environment variable
`BINANCE_TESTNET_API_KEY` dan `BINANCE_TESTNET_API_SECRET`, dan hanya dikirim ke alamat testnet.

## Alamat

| Nama di kode | REST | WebSocket | Catatan |
|---|---|---|---|
| `futures` | `https://fapi.binance.com` | `wss://fstream.binance.com` + jalur `/market` | USD-M, pasar utama |
| `futures_testnet` | `https://demo-fapi.binance.com` | `wss://demo-fstream.binance.com` | jalur `/market` di testnet belum terverifikasi |
| `spot` | `https://api.binance.com` | `wss://stream.binance.com:9443` | |
| `spot_data` | `https://data-api.binance.vision` | `wss://data-stream.binance.vision` | hanya data pasar publik |
| `spot_testnet` | `https://testnet.binance.vision/api` | `wss://stream.testnet.binance.vision` | |

Arsip bulk: `https://data.binance.vision/data/{futures/um|spot}/daily/klines/{SIMBOL}/{tf}/{SIMBOL}-{tf}-{YYYY-MM-DD}.zip`,
dengan file `.CHECKSUM` (SHA-256) di sampingnya. Arsip bulanan memakai `monthly` dan `{YYYY-MM}` di tempat yang
sama. `sync_klines(source="vision")` memakai arsip bulanan bila satu bulan kalender diminta utuh, dan turun ke
arsip harian bila arsip bulanannya belum terbit (404) atau yang diminta hanya sebagian bulan.

Sumber: [General Info USD-M](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/general-info),
[Spot REST](https://developers.binance.com/en/docs/products/spot/rest-api),
[Spot WebSocket](https://developers.binance.com/en/docs/products/spot/web-socket-streams),
[Spot Testnet](https://developers.binance.com/en/docs/products/spot/testnet/general-info).

## REST: klines dan batas pemakaian

| Hal | USD-M Futures | Spot |
|---|---|---|
| Endpoint klines | `GET /fapi/v1/klines` | `GET /api/v3/klines` |
| `limit` bawaan / maksimum | 500 / 1500 | 500 / 1000 |
| Bobot klines | 1 (limit < 100), 2 (< 500), 5 (<= 1000), 10 (> 1000) | 2 |
| Batas bobot per menit (contoh di dokumentasi) | 2400 | 6000 |
| `aggTrades` (`BinanceRestClient.agg_trades`) | bobot 20, bawaan 500 / maks 1000, hanya 48 jam terakhir, rentang < 1 jam | bobot 4, bawaan 500 / maks 1000 |

- Batas dihitung per alamat IP. Pemakaian berjalan dikirim di header `X-MBX-USED-WEIGHT-1M`.
- HTTP 429 = batas terlampaui, wajib mundur. HTTP 418 = IP diblokir (2 menit sampai 3 hari) karena terus
  mengirim setelah 429. Spot mengirim header `Retry-After`; halaman futures tidak menyebutnya, jadi client
  memakainya bila ada dan memakai jeda bertingkat bila tidak ada.
- Batas yang sebenarnya dibaca dari `exchangeInfo` (`rateLimits`), bukan dari angka contoh di atas.
- Kode error: -1121 simbol tidak sah, -1003 terlalu banyak permintaan.

Yang dilakukan `BinanceRestClient`: menghitung bobot sebelum mengirim; bila pemakaian melewati 80% batas,
menunggu sampai menit berikutnya; 429 ditunggu lalu dicoba lagi (maks 5 kali); 418 dan 451 langsung berhenti;
gangguan jaringan dan 5xx dicoba lagi dengan jeda bertingkat. Halaman klines dibatasi 1000 candle agar bobot
futures tetap 5 per permintaan.

Sumber: [Market Data REST USD-M](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data),
[Market Data REST Spot](https://developers.binance.com/en/docs/catalog/core-trading-spot-trading/api/rest-api/market),
[Error Codes](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/error-code).

## WebSocket

- Futures dipecah menjadi tiga jalur: `/public` (bookTicker, depth), `/market` (aggTrade, markPrice, kline,
  ticker, forceOrder), `/private` (data akun). Alamat lama tanpa jalur dimatikan 23 Apr 2026. Kline dan
  aggTrade ada di `/market`.
- Satu stream: `/ws/<stream>`. Beberapa stream: `/stream?streams=a/b`, pesannya dibungkus
  `{"stream": ..., "data": ...}`. Nama simbol huruf kecil.
- Futures: koneksi berlaku 24 jam, server mengirim ping tiap 3 menit dan memutus bila tanpa pong 10 menit,
  maks 10 pesan masuk per detik, maks 1024 stream per koneksi.
- Spot: ping tiap 20 detik, putus tanpa pong 1 menit, maks 5 pesan masuk per detik, 1024 stream,
  300 koneksi per 5 menit per IP.
- Kline diperbarui tiap 250 ms; `k.x = true` berarti candle sudah tutup. aggTrade tiap 100 ms.

M1 hanya menyediakan penyusun alamat dan pembaca pesan (`io/binance_ws.py`), tanpa membuka koneksi.

Sejak M6 koneksi dibuka oleh `_4_execution_n_paper_trade/stream.py` (pustaka `websockets`), hanya untuk stream
kline satu simbol: `wss://fstream.binance.com/market/ws/btcusdt@kline_1m`. Cara aturan di atas dipakai:

| Aturan Binance | Yang dilakukan kode |
|---|---|
| Server mengirim ping tiap 3 menit, putus bila tanpa pong 10 menit | Pustaka `websockets` menjawab pong sendiri. Ping dari sisi klien dimatikan (`ping_interval=None`) |
| Koneksi berlaku 24 jam | Koneksi diganti tiap 23 jam; candle yang terlewat saat berganti diambil lewat REST |
| Maks 10 pesan masuk per detik | Klien tidak mengirim pesan apa pun setelah tersambung (stream dipilih lewat alamat) |
| `k.x = true` berarti candle tutup | Hanya candle tutup yang diteruskan ke engine |
| HTTP 418 (IP diblokir), 451 (wilayah), 403 | Berhenti, tidak dicoba lagi. Gagal sambung lain: jeda 1, 2, 4, ... 60 detik |

Koneksi mati dideteksi dari tidak adanya pesan selama 60 detik, bukan dari ping. Asumsinya: stream kline
BTCUSDT selalu mengirim pembaruan (menurut dokumentasi tiap 250 ms). Untuk simbol yang sangat sepi batas ini
perlu dinaikkan.

Belum terverifikasi: (a) kode ini belum pernah tersambung ke server Binance asli (sandbox tidak bisa
menjangkaunya); diuji dengan koneksi tiruan dan lewat 127.0.0.1. (b) Alamat WebSocket testnet
(`wss://demo-fstream.binance.com`) dipakai dengan jalur `/market` seperti produksi; dokumentasi tidak menyebut
jalur itu untuk testnet. Cara pakai dan batasan lain: `docs/LIVE_ENGINE.md`.

Sumber: [Change Notice](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/websocket-market-streams/Important-WebSocket-Change-Notice),
[Connect](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/websocket-market-streams/Connect),
[Live Subscribing](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/websocket-market-streams/Live-Subscribing-Unsubscribing-to-streams),
[WS Market Streams](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/ws-streams/market).

## aggTrade untuk footprint live (hanya layar)

`_4_execution_n_paper_trade/trade_stream.py` (`TradeStream`) membaca stream aggTrade satu simbol untuk
footprint di chart live. Datanya HANYA untuk layar, tidak pernah dipakai keputusan trading. Karena itu lubang
data tidak menghentikan apa pun: dilaporkan sebagai `TradeGap` lalu stream lanjut (beda dengan stream kline
yang berhenti bila candle hilang).

Fakta resmi yang dipakai (dicek 29 Des 2026):

| Fakta Binance (USD-M Futures) | Yang dilakukan kode |
|---|---|
| Stream `<symbol>@aggTrade` di jalur `/market`, mis. `wss://fstream.binance.com/market/ws/btcusdt@aggTrade`, update tiap 100 ms | Alamat disusun `stream_url(market, [agg_trade_stream(symbol)])` |
| Field `e, E, s, a` (id aggTrade), `p, q` (termasuk order RPI), `nq` (tanpa RPI), `f, l, T` (waktu transaksi, ms), `m`, `st` | `parse_agg_trade` membaca `a, p, q, f, l, T, m, E, s`; `nq` dan `st` dibiarkan (opsional, diabaikan) |
| `m = true`: pembeli adalah maker, jadi penjual yang agresif (taker sell) | `AggTradeEvent.buyer_is_maker` True = agresor jual |
| Transaksi insurance fund dan ADL tidak ikut diagregasi | Tidak ditambah dari sumber lain |
| `GET /fapi/v1/aggTrades`: bobot 20, `limit` bawaan 500 maks 1000, `fromId` ikut terambil (inklusif), jangan campur `fromId` dengan `startTime/endTime`, rentang waktu < 1 jam, hanya 48 jam terakhir | `agg_trades` menghitung bobot sebelum mengirim, menolak campuran `from_id` dengan waktu (`ValueError`), `limit` 1..1000. Penambal memakai `fromId` dengan 1000 per halaman |
| Batas bobot 2400 per menit per IP (dibagi bersama `fapi` dan `dapi`) | Penambalan dibatasi 20 halaman (bobot 400) per sambung ulang; sisanya menjadi `TradeGap` |
| Koneksi 24 jam, ping server tiap 3 menit, maks 10 pesan masuk per detik | Sama dengan stream kline: diputar tiap 23 jam, pong otomatis, klien tidak mengirim pesan |

Asumsi eksplisit (TIDAK terdokumentasi): dokumentasi tidak menyebut bahwa id aggTrade selalu naik tepat 1.
Jadi lompatan id di dalam satu koneksi tidak dianggap lubang, supaya tidak memicu banyak permintaan REST
berbobot 20. Lubang hanya diperiksa pada transaksi pertama setelah tersambung (ulang), bila id-nya lebih dari
`last_trade_id + 1`; REST yang memutuskan apakah ada yang terlewat. Bila halaman REST pertama langsung dimulai
dari id transaksi itu, tidak ada lubang. Akibatnya: transaksi yang hilang di tengah satu koneksi (bila itu
pernah terjadi) tidak terdeteksi.

Spot (`GET /api/v3/aggTrades`): bobot 4, `limit` bawaan 500 maks 1000, `fromId` inklusif.

Belum terverifikasi: kode ini belum pernah tersambung ke server Binance asli; diuji dengan koneksi dan REST
tiruan. Batas 48 jam berarti putus lebih lama dari itu pasti menjadi `TradeGap`.

Sumber: [WS Market Streams USD-M](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/ws-streams/market),
[Skema OpenAPI WS USD-M (arti `m`)](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/ws-streams/1.0.0/schema.yaml),
[Market Data REST USD-M (aggTrades)](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data),
[Connect](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/websocket-market-streams/Connect),
[General Info USD-M](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/general-info),
[Integrasi CM-UM](https://developers.binance.com/en/docs/products/derivatives-trading-coin-futures/Important-CM-UM-Integration-Notice),
[Change Log USD-M](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/change-log),
[Market Data REST Spot (aggTrades)](https://developers.binance.com/docs/binance-spot-api-docs/rest-api/market-data-endpoints).

## Aturan ukuran order (dipakai risk engine M3)

Dicek 29 Des 2026. Dipakai `_2_strategy/risk/models.py` (`SymbolFilters.from_exchange_info`).

- `GET /fapi/v1/exchangeInfo` berbobot 1 dan mengembalikan daftar `symbols`; tiap simbol punya daftar
  `filters` yang masing-masing bertanda `filterType`.
- `pricePrecision` dan `quantityPrecision` **bukan** `tickSize` dan `stepSize`; yang dipakai adalah nilai di
  dalam filter.

| Filter | Isi | Aturan |
|---|---|---|
| `PRICE_FILTER` | `minPrice`, `maxPrice`, `tickSize` | `(price - minPrice) % tickSize == 0`; nilai 0 = aturan itu mati |
| `LOT_SIZE` | `minQty`, `maxQty`, `stepSize` | `(quantity - minQty) % stepSize == 0` |
| `MARKET_LOT_SIZE` | sama dengan `LOT_SIZE` | berlaku untuk order `MARKET` |
| `MIN_NOTIONAL` | `notional` | nilai order = `price x quantity`; order `MARKET` memakai mark price |
| `PERCENT_PRICE` | `multiplierUp`, `multiplierDown` | batas harga terhadap mark price (belum dipakai kode) |

Angka per simbol (step, minimum qty, minimum notional) sengaja tidak dicatat di sini maupun di kode: ambil
dari `exchangeInfo` saat dibutuhkan lewat `fetch_symbol_filters` atau `python scripts/risk_check.py`.

Dari sandbox tidak terjangkau: `fapi.binance.com` menjawab HTTP 451, dan `data-api.binance.vision` menjawab
HTTP 418 (alamat IP sandbox sedang diblokir Binance) pada 29 Des 2026; tidak dicoba ulang. Terverifikasi di mesin
pemilik pada 29 Des 2026: `exchangeInfo` futures untuk BTCUSDT (order MARKET) terbaca step 0,001, minimum qty
0,001, minimum notional 50. Angka itu bisa berubah; selalu ambil ulang, jangan ditulis di kode. Spot, testnet,
dan order LIMIT baru diuji dengan jawaban tiruan yang bentuknya mengikuti dokumentasi.

Spot berbeda di dua hal: minimum notional ada di `MIN_NOTIONAL.minNotional` atau `NOTIONAL.minNotional`, dan
aturan kelipatannya `quantity % stepSize == 0` (tanpa dikurangi `minQty`). Pembaca filter mendukung kedua
bentuk; pembulatan qty memakai aturan futures, yang hasilnya sama selama `minQty` kelipatan `stepSize`.

Sumber: [Exchange Information](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Exchange-Information),
[Common Definition](https://developers.binance.com/docs/derivatives/usds-margined-futures/common-definition),
[Spot Filters](https://developers.binance.com/docs/binance-spot-api-docs/filters).

## Order bertanda tangan ke testnet (M6 bagian 2)

Dicek 30 Des 2026. Dipakai `io/binance_signed.py` dan `_4_execution_n_paper_trade/exchange_mirror.py`.
Panduan pemakaian: `docs/TESTNET.md`.

| Hal | Fakta | Dipakai untuk |
|---|---|---|
| Alamat REST testnet | `https://demo-fapi.binance.com` | Satu-satunya tujuan permintaan bertanda tangan; ditulis tetap di kode |
| Kunci | Dibuat di Binance Demo Trading, menu API Management; terpisah dari kunci akun asli | `load_credentials` |
| Tanda tangan | HMAC SHA256 atas seluruh parameter; `signature` di ujung; header `X-MBX-APIKEY` | `sign`, `_url` |
| Waktu | `timestamp` wajib; `recvWindow` bawaan 5000 ms, paling besar 60000; kode -1021 = jam terlalu jauh | `sync_time`, sinkron ulang sekali |
| Kirim order | `POST /fapi/v1/order`, `type=MARKET`, `quantity`, `newClientOrderId` (pola `^[\.A-Z\:/a-z0-9_-]{1,36}$`), `reduceOnly`, `newOrderRespType=RESULT` | `market_order` |
| Jawaban kirim order | Tidak lagi memuat `avgPrice` dan `cumQuote` (berlaku penuh 30 Jun 2026) | Harga rata-rata dibaca lewat `GET /fapi/v1/order` |
| Cari order | `GET /fapi/v1/order` dengan `origClientOrderId`; kode -2013 = order tidak ada | `find_order` |
| Posisi | `GET /fapi/v3/positionRisk`; hanya mengembalikan simbol yang punya posisi atau order terbuka | `position_amount` |
| Saldo | `GET /fapi/v3/balance`, kolom `availableBalance` | `available_balance` |
| Mode posisi | `GET /fapi/v1/positionSide/dual`; `true` = hedge | Sesi ditolak bila hedge |
| Order terbuka | `GET /fapi/v1/openOrders` (order biasa) dan `GET /fapi/v1/openAlgoOrders` (order bersyarat) | `open_order_count`, `open_stop_ids` |
| Order bersyarat | STOP_MARKET dan sejenisnya pindah ke Algo Order API sejak 9 Des 2025 (kode -4120 di endpoint lama) | Lihat "Order stop lewat Algo Order API" |
| Batas order | 300 per 10 detik dan 1200 per menit, dibagi bersama; header `X-MBX-ORDER-COUNT-*` | Hanya dicatat (`order_count_10s`, `order_count_1m`) |
| HTTP 503, tiga macam | "Unknown error, please check your request or try again later." = nasib TIDAK DIKETAHUI; "Service Unavailable." = pasti gagal; kode -1008 = pasti gagal | Yang pertama tidak dikirim ulang; dua lainnya dicoba lagi |
| Kode -1007 | Timeout dari mesin order; status tidak diketahui | Tidak dikirim ulang, ditanyakan |
| Kode -1008 | Permintaan ditolak karena beban; pasti tidak dijalankan | Dicoba lagi |
| HTTP 429 dan 418 | 429 = batas laju (header `Retry-After`); 418 = IP diblokir | 429 pada order tidak dikirim ulang; 418 berhenti |
| `MIN_NOTIONAL` futures | Dihitung dengan mark price, bukan harga order | Order bisa ditolak bursa (kode -4164) walau lolos risk engine; cermin berhenti |

Keputusan kode yang lebih ketat dari dokumentasi: semua HTTP 5xx dan 408 pada pengiriman order yang bukan
"pasti gagal" di atas (termasuk halaman gateway yang bukan JSON, dan kode -1001 "Internal error") serta kode
-1006 diperlakukan sebagai nasib tidak diketahui.

Belum bisa dipastikan dari dokumentasi (perlu uji di mesin pemilik): apakah Algo Order API berlaku di Demo
Trading, nilai filter BTCUSDT di Demo Trading, dan kode error bila kunci akun asli dipakai di alamat testnet.
Binance menyatakan harga dan eksekusi Demo Trading bisa berbeda dari pasar asli, dan saldo virtualnya bisa
direset.

### Order penutup `reduceOnly` (`--on-reject close`)

Dicek 30 Des 2026. Dipakai `_flatten` di `_4_execution_n_paper_trade/exchange_mirror.py`.

| Hal | Fakta | Dipakai untuk |
|---|---|---|
| `reduceOnly` di `POST /fapi/v1/order` | `"true"` atau `"false"`, bawaan `false`; tidak boleh dikirim di Hedge Mode; tidak boleh bersama `closePosition=true` | Order penutup = MARKET `reduceOnly=true`, sisi yang mengurangi posisi bursa yang baru dicek; sesi hedge sudah ditolak saat mulai |
| Kode -2022 `REDUCE_ONLY_REJECT` | "ReduceOnly Order is rejected." Order reduce-only baru bertabrakan dengan order terbuka yang ada; batalkan order itu lalu kirim ulang | Sekali ditolak -2022: take profit sesi dibatalkan sebelum percobaan berikutnya. Ditolak -2022 lagi, atau take profit tidak ada: order stop dibatalkan tepat sebelum order penutup berikutnya (keputusan pemilik 30 Des 2026). Kode lain: order stop tidak dibatalkan sebelum posisi nol |
| Kode -1008 | Order reduce-only dan close-position dikecualikan dari penolakan karena beban sistem | Tidak mengubah kode (-1008 tetap dicoba lagi bila muncul) |
| Kode -4105 `SYMBOL_REDUCE_ONLY` | Saat simbol dalam kendali risiko `BOTH`, hanya order yang mengurangi posisi (`reduceOnly=true` di One-way Mode) yang diterima | Order penutup tetap bisa dikirim dalam keadaan itu |

Belum bisa dipastikan dari dokumentasi: apakah order stop/take profit `closePosition` di Algo Order API
termasuk "order terbuka" yang membuat MARKET `reduceOnly` ditolak -2022; kode error bila `reduceOnly` dikirim
saat posisi sudah nol; dan perilaku Demo Trading untuk semua ini.

Sumber: [REST API Trade, New Order](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/trade#new-order),
[Error Code](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/error-code),
[General Info USD-M (-1008)](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/general-info),
[Common Definition (POSITION_RISK_CONTROL)](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/common-definition).

### Order stop lewat Algo Order API (M6 bagian 3)

Dicek 30 Des 2026. Dipakai `place_stop`, `find_stop`, `cancel_stop`, `open_stop_ids` di `io/binance_signed.py`.

| Hal | Fakta | Dipakai untuk |
|---|---|---|
| Pasang | `POST /fapi/v1/algoOrder`; wajib `algoType=CONDITIONAL`, `symbol`, `side`, `type` | `place_stop` dengan `type=STOP_MARKET` |
| Harga pemicu | Parameter `triggerPrice`; `workingType` bawaan `CONTRACT_PRICE` (pilihan lain `MARK_PRICE`) | Pemicu = harga stop akun paper; `CONTRACT_PRICE` ditulis eksplisit |
| `closePosition=true` | Menutup seluruh posisi saat terpicu; tidak boleh bersama `quantity` atau `reduceOnly` | Stop tidak perlu tahu ukuran posisi dan tidak bisa membuka posisi |
| Nomor klien | `clientAlgoId`, pola `^[\.A-Z\:/a-z0-9_-]{1,36}$` | `nq-<sid>-<waktu>-s` |
| Status (`algoStatus`) | NEW, TRIGGERING, TRIGGERED, FINISHED, CANCELED, REJECTED, EXPIRED | NEW = menunggu; tiga berikutnya = terpicu; tiga terakhir = tidak aktif |
| Tanya | `GET /fapi/v1/algoOrder` dengan `algoId` atau `clientAlgoId`, tanpa `symbol` | `find_stop` |
| Batal | `DELETE /fapi/v1/algoOrder`; jawaban sukses memuat `code: "200"` (teks) | `cancel_stop`; jawaban lain dianggap tidak pasti |
| Setelah terpicu | `actualOrderId` dan `actualPrice` terisi | Baris `stop_filled` |
| Daftar terbuka | `GET /fapi/v1/openAlgoOrders` mengembalikan daftar langsung | `open_stop_ids` |
| Kode error | -2021 = order akan langsung terpicu; -4142 = ditolak karena akan langsung terpicu; -4117 = sedang terpicu; -4120 = jenis order ini harus lewat Algo Order | -2021 dan -4142: posisi ditutup sekarang |
| Batas | Paling banyak 200 order bersyarat terbuka lintas simbol; `POST` berbobot 0 IP dan 1 hitungan order | Sesi ini memegang paling banyak satu |
| Ubah | Tidak didukung; batal lalu pasang baru | Stop yang harganya salah saat `--resume` diganti |

Tidak dijelaskan dokumentasi, jadi tidak diandalkan kode: kode error untuk nomor yang tidak dikenal, sudah
batal, atau sudah terpicu pada `GET` dan `DELETE` (kode umum -2013 dianggap "tidak dikenal"; selain itu
hasilnya selalu dipastikan lewat `GET`); apakah order `closePosition` batal sendiri saat posisi ditutup dengan
cara lain; perilakunya saat terpicu tanpa posisi; nomor klien order hasil pemicuan; dan apakah Algo Order API
tersedia di `demo-fapi.binance.com`.

Sumber: [General Info USD-M](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/general-info),
[REST API Trade](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/trade),
[REST API Account](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/account),
[Important CM-UM Integration Notice](https://developers.binance.com/en/docs/products/derivatives-trading-coin-futures/Important-CM-UM-Integration-Notice),
[Change Log](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/change-log),
[Error Code](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/error-code),
[Common Definition](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/common-definition),
[User Data Streams](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/user-data-streams),
[schema.yaml REST API](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/1.0.0/schema.yaml),
[Quick Start](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/quick-start),
[FAQ Demo Trading](https://www.binance.com/en/support/faq/detail/9be58f73e5e14338809e3b705b9687dd),
[FAQ kunci API Demo Trading](https://www.binance.com/en/support/faq/detail/ab78f9a1b8824cf0a106b4229c76496d).

## Order manual dan akun asli (diperiksa 2 Januari 2027)

Dipakai tiket order manual di halaman Execution (`manual_orders.py`, `binance_real.py`). Alamat produksi
`https://fapi.binance.com`
([General Info](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/general-info));
Demo Trading tetap `https://demo-fapi.binance.com`. Jalur dan parameternya sama di kedua alamat.

| Keperluan | Jalur | Catatan |
| --- | --- | --- |
| Kirim order | `POST /fapi/v1/order` | MARKET wajib `quantity`; LIMIT wajib `timeInForce`, `quantity`, `price`. `timeInForce` yang dipakai: `GTC`, `GTX` (post only). `newClientOrderId` pola `^[\.A-Z\:/a-z0-9_-]{1,36}$`. `reduceOnly` tidak boleh di Hedge Mode. [New Order](https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/New-Order) |
| Batal order | `DELETE /fapi/v1/order` | Bobot 1; `orderId` atau `origClientOrderId`. [Cancel Order](https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/Cancel-Order) |
| Order terbuka | `GET /fapi/v1/openOrders` | Bobot 1 dengan simbol, 40 tanpa simbol; selalu dipanggil dengan simbol. [Current All Open Orders](https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/Current-All-Open-Orders) |
| Posisi | `GET /fapi/v3/positionRisk` | Bobot 5; kolom `positionAmt`, `entryPrice`, `markPrice`, `unRealizedProfit`, `liquidationPrice`, `notional`. [Position Information V3](https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/Position-Information-V3) |
| Stop loss dan take profit | `POST /fapi/v1/algoOrder` | `algoType=CONDITIONAL`, `type` `STOP_MARKET` atau `TAKE_PROFIT_MARKET`, `triggerPrice`, `closePosition=true` (tanpa `quantity` dan `reduceOnly`), `workingType=CONTRACT_PRICE`, `clientAlgoId`. Rincian di bagian Algo Order di atas |
| Batal stop loss atau take profit | `DELETE /fapi/v1/algoOrder` | Lewat `clientAlgoId` |
| Order bersyarat terbuka | `GET /fapi/v1/openAlgoOrders` | Bobot 1 dengan simbol, 40 tanpa simbol; selalu dipanggil dengan simbol. Kolom yang dipakai: `clientAlgoId`, `orderType`, `side`, `triggerPrice`, `closePosition`, `quantity`, `createTime`. [Current All Algo Open Orders](https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/Current-All-Algo-Open-Orders) |
| Harga acuan | `GET /fapi/v1/premiumIndex` | Publik, bobot 1 dengan simbol. [Mark Price](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Mark-Price) |

Pagar kode: `SignedClient` hanya menerima testnet futures. `RealMoneyClient` kelas terpisah, hanya pasar
`futures`, dan menolak dibuat kecuali `NUMORA_REAL_MONEY` bernilai persis `1`. Engine sesi (`scripts/run_live.py`)
tidak memakai `RealMoneyClient`.

Asumsi yang belum dipastikan dari dokumentasi: apakah order `reduceOnly` dikecualikan dari nilai minimum
(`MIN_NOTIONAL`). Numora tidak menolaknya di sisi sendiri dan menyerahkan keputusan ke bursa; penolakan bursa
ditampilkan apa adanya. Belum diverifikasi terhadap server asli (sandbox ditolak HTTP 451).

Untuk stop loss dan take profit tiket manual, dokumentasi tidak menyebut: apakah order `closePosition` batal
sendiri saat posisi ditutup dengan cara lain, apa yang terjadi bila terpicu tanpa posisi, dan apakah dua order
`closePosition` sejenis ditolak. Karena itu `manual_orders.py` membatalkan order lama sebelum memasang yang baru,
membatalkan sisa order setelah "Tutup posisi", dan menampilkan order yang tertinggal di tab SL / TP.

## Pipeline data

```
BinanceRestClient / binance_vision  ->  rows_to_frame  ->  buang candle belum tutup
    ->  check_klines (rusak = ditolak)  ->  write_klines (atomik, tanpa dobel)  ->  laporan kualitas JSON
```

Perintah (sekali jalan, bukan proses 24/7):

```bash
python scripts/sync_binance.py --market futures --tf 1m                 # lanjut dari candle terakhir sampai sekarang
python scripts/sync_binance.py --market futures --tf 1m --start 2026-12-27 --source vision   # dari arsip bulk
python scripts/sync_binance.py --market futures --tf 1m --check         # periksa data tersimpan, tidak mengunduh
python scripts/sync_binance.py --market spot --tf 1m --data-only-host   # spot lewat data-api.binance.vision
```

Kode keluar: 0 bersih, 1 gagal, 2 selesai tetapi ada temuan (gap, duplikat, urutan). Laporan terakhir
disimpan di `{data_dir}/{SIMBOL}/analysis/quality/{pasar}_{tf}.json`.

Cara membaca laporan kualitas:

| Temuan | Arti | Akibat |
|---|---|---|
| `missing_candles`, `gaps` | candle yang seharusnya ada tetapi tidak ada | dilaporkan, tetap ditulis |
| `duplicates`, `out_of_order` | waktu buka dobel atau mundur | dirapikan saat menulis |
| `misaligned` | waktu buka tidak di kelipatan timeframe | data dianggap rusak, tidak ditulis |
| `bad_ohlc`, `negative_volume`, `taker_gt_volume`, `nan_rows` | isi candle tidak masuk akal | data dianggap rusak, tidak ditulis |
| `zero_volume` | candle tanpa transaksi | informasi saja |

### Tombol Data Downloader di aplikasi

Tombol di tab Data (`Binance_Downloader_cmp.py`) mengirim permintaan ke `POST /fast_api/download_vision`.

| Yang diminta | Dikerjakan oleh | Hasil terlihat di |
|---|---|---|
| klines sampai 1d | `io/sync_service.run_download_job` (membungkus `sync_klines`, sumber arsip bulk) | pesan status di bawah tombol |
| aggTrades (transaksi) | `io/sync_service.run_trades_job` (membungkus `io/trade_sync.sync_trades`, arsip harian) | pesan status di bawah tombol |
| openInterest | `io/sync_service.run_metrics_job` (membungkus `io/metrics_store.sync_metrics`) | pesan status di bawah tombol |
| klines di atas 1d | fungsi lama `parquete_manager.download_and_process_binance_vision*` (tidak diubah) | terminal backend |

Untuk klines: rentang dikerjakan per bulan kalender, kegagalan satu bulan tidak membatalkan bulan lain,
dan `GET /fast_api/download_status?job=SIMBOL:pasar:tf` mengembalikan `running`, `done`, atau `failed`
beserta ringkasannya. Warna pesan: kuning berjalan, hijau lengkap, oranye selesai dengan catatan (mis. arsip
hari ini belum terbit), merah gagal. Satu rangkaian (simbol, pasar, timeframe) hanya boleh punya satu unduhan
berjalan. Papan tugas disimpan di memori proses backend: hilang saat backend dinyalakan ulang, dan tidak
dibagi antar proses bila backend dijalankan dengan lebih dari satu worker.

Tombol ini hanya memakai arsip bulk, jadi candle hari berjalan belum ada. Untuk itu pakai
`python scripts/sync_binance.py` (sumber REST).

Transaksi dan open interest dikerjakan per hari UTC: checksum arsip dicocokkan, hari yang berkasnya sudah ada
dilewati, dan hari yang arsipnya belum terbit dilaporkan (pesan oranye). Baris Monthly memecah bulan menjadi
hari; arsip bulanan aggTrades tidak dipakai lagi (satu bulan BTCUSDT berukuran gigabyte). Berkas transaksi
bentuknya sama dengan hasil pengunduh lama (kolom, `is_buyer_maker` berupa teks, `datetime` zona
Asia/Makassar), jadi TPO, Volume Profile, Aggression, dan Footprint membacanya tanpa perubahan. Open interest
hanya ada di futures, dan rentang yang menyentuh holdout ditolak sebelum unduhan dimulai. Transaksi dan candle
tidak dikunci saat diunduh; yang dibatasi adalah pembacaannya oleh Simulasi dan backtest.

### Riwayat unduhan

Kartu "Riwayat unduhan" di sebelah Data Downloader menjawab tanggal mana yang berkasnya sudah ada dan mana yang
belum, untuk candle 1 menit, transaksi, dan open interest (`io/data_coverage.coverage_all`). Hitungannya dari
nama berkas per hari UTC saja, dari berkas pertama sampai kemarin (arsip harian terbit sehari sesudahnya).

| Bagian | Isi |
|---|---|
| Tabel ringkas | tanggal pertama dan terakhir, hari ada, hari belum, persen terisi, ukuran di disk. Klik baris untuk memilih jenis data |
| Kalender | satu baris per tahun, satu sel per bulan; angka = hari yang ada, sel makin terang = makin lengkap |
| Belum ada | rentang tanggal kosong dengan tombol Unduh; bagian open interest di dalam holdout bertulisan terkunci |
| Sudah ada | rentang tanggal yang berkasnya ada |

Batasnya: berkas yang ada belum tentu lengkap isinya (kelengkapan diperiksa saat mengunduh), candle harian
(Monthly 1D) dan funding tidak dihitung, dan daftar rentang dibatasi 60 yang terbaru.

Format file tidak berubah: sama dengan yang ditulis pengunduh di UI (kolom, tipe, nama file tanggal UTC,
file harian untuk timeframe di bawah 1d, file bulanan untuk 1d), sehingga `ParquetStore`, TPO, dan Volume
Profile membacanya tanpa perubahan.

## Keterbatasan yang diketahui

- **HTTP 451 di lingkungan pengembangan.** `fapi.binance.com`, `demo-fapi.binance.com`, dan `api.binance.com`
  menolak permintaan dari sandbox tempat kode ini ditulis ("Service unavailable from a restricted location").
  Jadi REST futures, testnet futures, dan REST spot utama **belum pernah diuji terhadap server asli**; hanya
  lewat sesi tiruan. Yang sudah diuji terhadap server asli: arsip `data.binance.vision` (futures dan spot) dan
  REST `data-api.binance.vision` (spot). Verifikasi sisanya harus dijalankan di mesin pemilik.
  Koreksi 1 Jan 2027: dari mesin pemilik, testnet futures (Demo Trading) sudah terbukti untuk order MARKET dan
  order stop lewat Algo Order API (sesi `tn2`, 30 sampai 31 Des 2026). REST opsi (`eapi`) dan REST funding
  sesudah holdout belum. Rincian: `docs/PROGRESS.md` bagian "Audit gap penyelesaian" dan
  `docs/OWNER_VERIFICATION.md`.
- Jalur `/market` untuk WebSocket testnet futures tidak disebut di dokumentasi; alamat testnet di
  `stream_url` adalah asumsi sampai diuji di M6.
- Arsip harian biasanya baru terbit keesokan harinya. Arsip yang belum terbit dilaporkan sebagai
  "arsip belum terbit" dan candle-nya dihitung sebagai gap; ambil sisanya lewat `--source rest`.
- Timeframe di atas 1d belum didukung penulisnya.

## Riwayat funding USD-M (diperiksa 30 Desember 2026)

- [Get Funding Rate History](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data#get-funding-rate-history):
  `GET /fapi/v1/fundingRate` publik, parameter `symbol`, `startTime`, `endTime` (ms UTC, kedua batas termasuk),
  `limit` (bawaan 100, maksimum 1000). Tanpa kedua batas waktu, dokumentasi menyebut 200 terakhir.
  Urutan naik. Bobot IP dinyatakan sebagai kuota: sampai 200 baris berbagi 500 permintaan per 5 menit per IP
  dengan `/fapi/v1/fundingInfo`; di atas 200 dibatasi 100 per 5 menit per IP. Pengunduh memakai 200 baris dan
  jeda 0,8 detik antarhalaman, di samping pembatasan klien REST. Permintaan sampel dari sandbox ditolak HTTP 451.
- [Arsip resmi bulanan](https://data.binance.vision/?prefix=data/futures/um/monthly/fundingRate/BTCUSDT/):
  [ZIP April 2026](https://data.binance.vision/data/futures/um/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-2026-04.zip)
  dapat diakses. CSV berisi `calc_time`, `funding_interval_hours`, `last_funding_rate`, tanpa harga mark.
  Pengunduh memeriksa SHA-256 terhadap berkas pendamping `.CHECKSUM`. Lihat [panduan funding](DATA_FUNDING.md).

## Open interest futures USD-M (diperiksa 31 Desember 2026)

- [Open Interest Statistics](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data):
  `GET /futures/data/openInterestHist` publik, tetapi dokumentasi menyebut hanya data satu bulan terakhir yang
  tersedia. Tidak dipakai untuk riwayat.
- [Arsip resmi harian "metrics"](https://data.binance.vision/?prefix=data/futures/um/daily/metrics/BTCUSDT/):
  satu ZIP per hari UTC sejak 2020-09-01, potret tiap 5 menit, dengan berkas pendamping `.CHECKSUM` (SHA-256).
  Kolom CSV: `create_time, symbol, sum_open_interest, sum_open_interest_value,
  count_toptrader_long_short_ratio, sum_toptrader_long_short_ratio, count_long_short_ratio,
  sum_taker_long_short_vol_ratio`. Tidak ada kamus kolom resmi untuk arsip ini. Dapat diakses dari sandbox.
  Lihat [panduan open interest](DATA_OPEN_INTEREST.md).
- Arti empat kolom rasio dicocokkan 31 Des 2026 dengan REST publik (jaringan pemilik, tanpa API key, hanya 30 hari
  terakhir tersedia): `GET /futures/data/topLongShortAccountRatio`, `/futures/data/topLongShortPositionRatio`,
  `/futures/data/globalLongShortAccountRatio`, `/futures/data/takerlongshortRatio` dengan `period=5m`. REST memberi
  cap waktu awal jendela untuk rasio taker; arsip memberi cap waktu akhir jendela.

## REST opsi untuk potret maju (diperiksa 31 Desember 2026)

Publik, tanpa API key, basis `https://eapi.binance.com`
([dokumentasi](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-options/api/rest-api/market-data)).
Dari sandbox ditolak HTTP 451; bentuk jawaban diperiksa dari jaringan pemilik.

- `GET /eapi/v1/exchangeInfo` (bobot 1): `optionSymbols[]` dengan `symbol` (`BTC-270101-51250-P`), `underlying`
  (`BTCUSDT`), `side` (`CALL`/`PUT`), `strikePrice`, `unit` (1 untuk BTC), `expiryDate` (ms, tepat 08.00 UTC).
  `rateLimits` melaporkan `REQUEST_WEIGHT` 400 per menit; halaman dokumentasi menulis 2400. Yang dipakai kode: 400.
- `GET /eapi/v1/mark` (bobot 5): semua kontrak semua underlying; `markPrice`, `markIV`, `delta`, `gamma`, `vega`,
  `theta`, `bidIV`, `askIV` sebagai teks (`bidIV` bisa `"-1.0"`). Tanpa cap waktu.
- `GET /eapi/v1/openInterest?underlyingAsset=BTC&expiration=YYMMDD` (bobot 0): `symbol`, `sumOpenInterest`,
  `sumOpenInterestUsd`, `timestamp` (teks, kelipatan 5 menit, sama untuk semua kontrak). Wajib satu tanggal
  kedaluwarsa per panggilan. `sumOpenInterestUsd / sumOpenInterest` = harga indeks.
- Tidak ada endpoint riwayat. Dipakai hanya oleh `io/option_store.fetch_snapshot`.

## Arsip opsi untuk gamma exposure (diperiksa 31 Desember 2026)

- [Arsip resmi harian "EOHSummary"](https://data.binance.vision/?prefix=data/option/daily/EOHSummary/BTCUSDT/):
  satu ZIP per hari UTC dengan `.CHECKSUM`, satu baris per kontrak per jam. HANYA 147 berkas, 2023-05-18 sampai
  2023-10-23; tanpa berkas untuk 8 sampai 18 Sep dan 25 Sep 2023. Underlying lain yang ada: BNB, DOGE, ETH, XRP.
  Kolom CSV: `date, hour, symbol, underlying, type, strike, open, high, low, close, volume_contracts, volume_usdt,
  best_bid_price, best_ask_price, best_bid_qty, best_ask_qty, best_buy_iv, best_sell_iv, mark_price, mark_iv, delta,
  gamma, vega, theta, openinterest_contracts, openinterest_usdt`. Kolom `strike` berisi `YYMMDD-STRIKE`. Tidak ada
  kamus kolom resmi; baris jam `h` terukur sebagai potret akhir jam itu. Dapat diakses dari sandbox.
- [Spesifikasi kontrak opsi](https://www.binance.com/en-AE/support/faq/detail/cdee5d43b70d4d2386980d41786a8533):
  satu kontrak BTC = 1 BTC, gaya Eropa, penyelesaian tunai USDT.
  [Aturan pencatatan](https://www.binance.com/en-AE/support/faq/detail/28b922eef0ce41189583dc184cdbd48f): kontrak
  berakhir 08.00 UTC pada tanggal kedaluwarsa.
- [REST opsi (`eapi`)](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-options/api/rest-api/market-data):
  hanya keadaan saat ini (mark, greeks, open interest per kedaluwarsa), tanpa riwayat. Dari sandbox ditolak
  (HTTP 451), jadi belum dipakai dan belum diuji.
- Lihat [panduan gamma exposure](DATA_GAMMA_EXPOSURE.md).
