/*
 * Numora Live Chart: pembungkus tipis TradingView Lightweight Charts untuk halaman Execution.
 *
 * Dipanggil dari Python lewat rx.call_script:
 *   NumoraLive.setData(id, payload)  data penuh (ganti sesi, timeframe, atau pilihan tampilan)
 *   NumoraLive.update(id, payload)   selisih: beberapa candle terakhir, penanda, garis harga
 *   NumoraLive.zoom(id, faktor) / latest(id) / fit(id)   tombol di pojok chart
 *
 * Keduanya mengembalikan "ok" atau "need_full". "need_full" artinya chart belum memegang data untuk
 * kunci (sesi + timeframe + pilihan) itu, mis. setelah pindah halaman, sehingga Python mengirim data penuh.
 *
 * Volume Profile dan TPO harian digambar di kanvas chart lewat primitive (series.attachPrimitive), di belakang
 * candle. Angkanya dihitung di Python (rumus TPO dan Volume Profile yang sama dengan tab Research); file ini
 * hanya menggambar. Volume delta digambar sebagai batang di panel sendiri.
 *
 * Footprint per candle digambar di depan candle lewat primitive kedua: jual agresif di kiri, beli agresif di
 * kanan, satu sel per baris harga. Besar volume ditunjukkan kepekatan warna. Angkanya (termasuk tanda imbalance)
 * dihitung di Python dari tiap transaksi. Footprint butuh candle yang lebar: di bawah FP_MIN_SPACING piksel per
 * candle ia tidak digambar, dan angka baru muncul bila selnya cukup besar.
 *
 * Kotak posisi terbuka (gaya alat posisi TradingView) digambar lewat primitive ketiga: area merah dari harga
 * masuk ke stop, area hijau dari harga masuk ke take profit (bila ada), dan label PnL berjalan di garis masuk.
 * Semua angka dan teks label dihitung di Python (session_view._position_box); file ini hanya menggambar.
 *
 * Roda mouse men-zoom sumbu waktu hanya bila options.wheel menyala (saklar "Zoom roda mouse" di Setting chart).
 * Bila mati, chart tidak menangkap roda mouse sama sekali dan halaman tetap bisa digulir.
 * Geser chart dengan menyeret; zoom dengan tombol + dan - atau menyeret sumbu waktu.
 *
 * Chart simulasi (sub-tab Simulasi di halaman Strategy) memakai file yang sama dengan tambahan:
 *   payload.overlays  garis indikator (di atas candle atau di panel sendiri); nilainya dihitung Python
 *   payload.drawings  gambar skrip indikator (latar, isi, kotak, garis, label, polyline, tanda); lihat
 *                     docs/INDICATOR_MANUAL.md
 *   payload.trades    kotak tiap trade arsip: area risiko (masuk ke stop), area hasil (masuk ke keluar)
 *   payload.ranges    profil rentang (Volume Profile/TPO untuk rentang yang ditarik dengan mouse)
 *   payload.strikes   profil gamma per strike (batang mendatar di harga strike, potret opsi per candle)
 *   NumoraLive.setTool(id, "range")   berikutnya, menyeret di chart membuat rentang baru
 *   NumoraLive.setRanges(id, payload) ganti profil rentang tanpa membangun ulang chart
 *   NumoraLive.takeRange(id)          rentang yang baru selesai ditarik (dibaca Python setelah tombol tersembunyi
 *                                     ber-id "<id>-range-event" diklik oleh file ini)
 * Chart live Execution memakai payload.overlays, payload.drawings, dan payload.ranges yang sama (tombol Indikator),
 * ditambah di NumoraLive.update: payload.overlay_tail = [{id, data}] (ekor tiap garis untuk candle berjalan) dan
 * payload.ranges (profil session, dikirim saat candle dasar bertambah).
 * Hitung mundur candle (seperti TradingView): payload.countdown = true menyalakan label sisa waktu sampai candle
 * berjalan tutup, di sumbu harga tepat di bawah label harga terakhir. Waktunya dihitung dari jam browser dan
 * timeframe chart (payload.chart_seconds); label hilang bila candle terakhir bukan candle saat ini.
 * Rentang yang sudah ada bisa diubah dengan menyeret tepi kiri atau kanannya, dan dipindah dengan menyeret batang
 * judul di atasnya. Selama diseret hanya kotaknya yang bergerak; profilnya dihitung ulang Python saat mouse dilepas.
 */
(function () {
  "use strict";
  var UP = "#26a69a";
  var DOWN = "#ef5350";
  var GRID = "rgba(255,255,255,0.06)";
  var TEXT = "#b2b5be";
  var UP_RGB = "38,166,154";
  var DOWN_RGB = "239,83,80";
  var TPO_RGB = "245,166,35";
  var VP_LINE = "#e0e3eb";
  var DAY_SECONDS = 86400;
  var BG = "#131722";
  var POC_RGB = "242,255,56"; // sama dengan warna POC Footprint di tab Research
  var COUNTDOWN_SKEW = 5; // detik; selisih jam komputer dan bursa yang masih ditoleransi
  var COUNTDOWN_FONT = "11px -apple-system, BlinkMacSystemFont, 'Trebuchet MS', Roboto, Ubuntu, sans-serif"; // huruf sumbu
  var COUNTDOWN_OFFSET = 16; // piksel; tinggi satu label sumbu harga pada huruf 11px
  var FP_MIN_SPACING = 14; // piksel per candle; di bawah ini footprint tidak digambar
  var FP_TEXT_WIDTH = 26; // lebar sel minimal supaya angka ditulis
  var FP_DELTA_SPACING = 48; // piksel per candle minimal supaya delta ditulis di bawah candle
  var FP_TEXT_HEIGHT = 10; // tinggi sel minimal supaya angka ditulis
  var BOX_FILL = 0.16; // kepekatan area kotak posisi; candle di depannya tetap terbaca
  var BOX_LABEL_FONT = "600 12px sans-serif";
  var BOX_LABEL_HEIGHT = 20;
  var BOX_LABEL_PAD = 8;
  var BOX_TITLE_GAP = 96; // ruang di kanan untuk tulisan "Masuk", "Stop", "TP" milik garis harga
  var RANGE_RGB = "76,154,255";
  var RANGE_GRIP = 7; // piksel di kiri-kanan tepi rentang yang masih dihitung "kena tepi"
  // Warna profil rentang = warna VP_Segment_Figure di tab Research.
  var RANGE_TOTAL = "rgba(120,130,160,0.35)"; // volume total di luar value area
  var RANGE_AREA = "rgba(46,139,87,0.45)"; // volume total di dalam value area
  var RANGE_POC = "rgba(242,255,56,0.60)";
  var RANGE_BULL = "rgba(38,166,154,0.60)"; // delta positif
  var RANGE_BEAR = "rgba(229,57,53,0.60)"; // delta negatif
  var RANGE_AXIS = "rgba(255,255,255,0.35)";
  var RANGE_POC_LINE = "rgba(242,255,56,0.9)";
  var RANGE_VAH = "rgba(224,137,237,0.7)";
  var RANGE_VAL = "rgba(150,237,137,0.7)";
  var FP_SESSION_CELL = 54; // lebar satu sel footprint session (Bear atau Bull), piksel
  var GAP_SHARE = { fp: 2 }; // bagian ruang kosong tiap bagian profil session (bawaan 1)
  var GAP_ZONE_MAX = 400; // slot kosong paling banyak untuk satu ruang (awal atau akhir session)
  var GAP_PIN_PART = 110; // lebar paling kecil tiap bagian saat ruang awal ditempel di tepi kiri layar, piksel
  var GAP_PIN_SHARE = 0.45; // ruang awal yang ditempel paling lebar segini dari lebar chart
  var FP_SESSION_CELL_WIDE = 84; // lebar sel footprint session paling besar di mode berjarak, piksel
  var FP_SESSION_TEXT = 34; // lebar sel minimal supaya angka footprint session ditulis (mode berjarak bisa lebih sempit)
  var FP_DYNAMIC_POC = "rgba(255,255,255,0.92)"; // baris POC footprint dinamis, sama dengan tab Research
  var GAP_MAX = 59; // slot kosong antar session paling banyak; waktunya palsu (detik 1-59), jadi harus di bawah 60
  var RANGE_MEDIAN = "rgba(79,195,247,0.9)"; // garis median dan developing median
  var ZONE_FILL = { bear: "rgba(239,83,80,0.22)", bull: "rgba(38,166,154,0.22)" }; // sama dengan tab Research
  var ZONE_EDGE = { bear: "rgba(239,83,80,0.6)", bull: "rgba(38,166,154,0.6)" };
  // Garis developing: [nama, warna, pola garis, digeser setengah baris (level baris harga) atau tidak (median)].
  var DEV_LINES = [
    ["vp_poc", RANGE_POC_LINE, [], true],
    ["vp_vah", RANGE_VAH, [2, 2], true],
    ["vp_val", RANGE_VAL, [2, 2], true],
    // Developing sisi Bull dan Bear: warna = garis Developing Bullish dan Bearish di tab Research.
    ["vpbull_poc", "rgba(255,167,38,0.95)", [], true],
    ["vpbull_vah", "rgba(38,166,154,0.95)", [2, 2], true],
    ["vpbull_val", "rgba(171,71,188,0.95)", [2, 2], true],
    ["vpbear_poc", "rgba(255,167,38,0.95)", [6, 3], true],
    ["vpbear_vah", "rgba(239,83,80,0.95)", [2, 2], true],
    ["vpbear_val", "rgba(171,71,188,0.95)", [6, 3], true],
    ["tpo_poc", "rgb(" + TPO_RGB + ")", [], true],
    ["tpo_vah", "rgba(" + TPO_RGB + ",0.8)", [5, 3], true],
    ["tpo_val", "rgba(" + TPO_RGB + ",0.8)", [5, 3], true],
    ["tpo_median", RANGE_MEDIAN, [], false],
  ];
  var RANGE_BAR = 16; // tinggi batang judul rentang (pegangan untuk memindah)
  var RANGE_STRIP = 3; // tinggi garis di dasar panel saat rentang tidak disentuh (batang judul muncul saat disentuh)
  var RANGE_PAD = 10; // piksel di atas dan di bawah profil yang masih dihitung bagian dari tepi rentang
  var STRIKE_PAD = 6; // jarak kolom gamma per strike dari tepi kanan panel harga
  var STRIKE_THICK = 9; // tebal batang paling besar, piksel
  var STRIKE_FILL = 0.55;
  var STRIKE_TITLE_Y = 12;
  var TRADE_RISK_FILL = 0.1;
  var TRADE_RESULT_FILL = 0.26;
  var charts = {};
  var tools = {}; // id chart -> alat gambar yang sedang aktif ("range" atau "")
  var pending = {}; // id chart -> rentang yang baru selesai ditarik dan belum dibaca Python

  function lib() {
    return window.LightweightCharts;
  }

  function shift(seconds, payload) {
    return seconds + (payload.tz_offset_seconds || 0);
  }

  // Kiriman Python -> kotak trade dengan waktu yang sudah digeser ke WITA.
  function toTrades(payload) {
    return (payload.trades || []).map(function (box) {
      var copy = {};
      Object.keys(box).forEach(function (name) {
        copy[name] = box[name];
      });
      copy.from = shift(box.from, payload);
      copy.to = shift(box.to, payload);
      return copy;
    });
  }

  function destroy(id) {
    var held = charts[id];
    if (!held) return;
    if (held.removeTool) held.removeTool();
    if (held.countdownTimer) window.clearInterval(held.countdownTimer);
    held.countdownTimer = null;
    try {
      held.chart.remove();
    } catch (error) {
      /* elemen sudah dilepas React */
    }
    delete charts[id];
  }

  function pad(value) {
    return value < 10 ? "0" + value : "" + value;
  }

  function stamp(seconds) {
    var d = new Date(seconds * 1000);
    return (
      d.getUTCFullYear() + "-" + pad(d.getUTCMonth() + 1) + "-" + pad(d.getUTCDate()) + " " +
      pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes())
    );
  }

  function money(value) {
    return value.toLocaleString("id-ID", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  // Baris OHLC di kiri atas chart, dalam potongan: `tone` "up"/"down" = diwarnai mengikuti candle itu.
  function legendParts(held, time) {
    var bar = null;
    if (time !== undefined && time !== null) bar = held.byTime[time];
    if (!bar && held.candles.length) bar = held.candles[held.candles.length - 1];
    if (!bar) return [];
    var tone = bar.close >= bar.open ? "up" : "down"; // aturan yang sama dengan warna candle
    var parts = [
      { text: stamp(bar.time) + " WITA" },
      { text: "O " + money(bar.open), tone: tone },
      { text: "H " + money(bar.high), tone: tone },
      { text: "L " + money(bar.low), tone: tone },
      { text: "C " + money(bar.close), tone: tone },
    ];
    if (bar.volume !== undefined && bar.volume !== null) parts.push({ text: "Vol " + money(bar.volume) });
    if (held.delta && bar.delta !== undefined && bar.delta !== null) {
      parts.push({ text: "Delta " + (bar.delta > 0 ? "+" : "") + money(bar.delta) });
    }
    if (bar.equity !== undefined && bar.equity !== null) parts.push({ text: "Ekuitas " + money(bar.equity) });
    return parts;
  }

  // Menulis baris OHLC ke `node`: angka O H L C hijau bila candle naik, merah bila turun; sisanya warna teks biasa.
  function fillLegend(node, held, time) {
    var parts = legendParts(held, time);
    while (node.firstChild) node.removeChild(node.firstChild);
    parts.forEach(function (part, index) {
      if (index) node.appendChild(document.createTextNode(" \u00a0"));
      if (!part.tone) {
        node.appendChild(document.createTextNode(part.text));
        return;
      }
      var piece = document.createElement("span");
      piece.style.color = "rgb(" + (part.tone === "up" ? UP_RGB : DOWN_RGB) + ")";
      piece.setAttribute("data-tone", part.tone);
      piece.textContent = part.text;
      node.appendChild(piece);
    });
  }

  function dayOf(held, time) {
    if (time === undefined || time === null) return held.profiles.length ? held.profiles[held.profiles.length - 1] : null;
    for (var i = held.profiles.length - 1; i >= 0; i--) {
      var day = held.profiles[i];
      if (time >= day.from && time <= day.to) return day;
    }
    return null;
  }

  // Yang digambar untuk satu profil: pilihan chart, kecuali profil itu membawa pilihannya sendiri (`show`).
  function showOf(held, day) {
    return day.show || held.options;
  }

  function profileText(held, time) {
    var bar = time !== undefined && time !== null ? held.byTime[time] : null;
    var day = dayOf(held, bar ? bar.time : null);
    if (!day) return "";
    var parts = [stamp(day.from).slice(0, 10) + (day.partial ? " (sebagian)" : "") + (day.developing ? " (berjalan)" : "")];
    // Chart simulasi bisa memegang dua profil untuk hari yang sama (VP dan TPO dengan angka berbeda).
    held.profiles.forEach(function (other) {
      if (other.from !== day.from) return;
      var show = showOf(held, other);
      if (show.vp) {
        parts.push("VP  POC " + money(other.vp_poc) + "  VAH " + money(other.vp_vah) + "  VAL " + money(other.vp_val));
      }
      if (show.tpo) {
        parts.push("TPO  POC " + money(other.tpo_poc) + "  VAH " + money(other.tpo_vah) + "  VAL " + money(other.tpo_val));
      }
    });
    return parts.length > 1 ? parts.join("   ") : "";
  }

  function amount(value) {
    var size = Math.abs(value);
    if (size >= 1000) return (value / 1000).toFixed(1) + "K";
    if (size >= 100) return value.toFixed(0);
    if (size >= 10) return value.toFixed(1);
    return value.toFixed(2);
  }

  function footprintText(held, time) {
    if (!held.options.footprint) return "";
    var bar = time !== undefined && time !== null ? held.byTime[time] : null;
    if (!bar && held.candles.length) bar = held.candles[held.candles.length - 1];
    var print = bar ? held.footprints[bar.time] : null;
    if (!print) return bar ? "Footprint: candle ini tidak punya transaksi tersimpan" : "";
    var spacing = held.chart.timeScale().options().barSpacing;
    var text =
      "Footprint   Beli " + amount(print.buy_total) + "   Jual " + amount(print.sell_total) +
      "   Delta " + (print.delta > 0 ? "+" : "") + amount(print.delta) +
      "   Imbalance beli " + print.buy_marks.length + " (beruntun " + print.stacked_buy + ")" +
      "   jual " + print.sell_marks.length + " (beruntun " + print.stacked_sell + ")";
    if (print.coverage !== null && print.coverage !== undefined) {
      text += "   Cakupan " + (print.coverage * 100).toFixed(1) + "%";
    }
    if (print.partial) text += "   (sebagian)";
    return text + footprintHint(held, spacing);
  }

  // Angka "bagus" terdekat di atas nilai (1, 2, 2.5, 5 kali pangkat sepuluh), untuk saran tick per baris.
  function niceUp(value) {
    var power = Math.pow(10, Math.floor(Math.log(value) / Math.LN10));
    var steps = [1, 2, 2.5, 5, 10];
    for (var i = 0; i < steps.length; i++) {
      if (steps[i] * power >= value) return steps[i] * power;
    }
    return 10 * power;
  }

  // Mengapa sel atau angkanya belum terlihat, dan apa yang perlu diubah.
  function footprintHint(held, spacing) {
    if (spacing < FP_MIN_SPACING) return "   | candle terlalu rapat: perbesar chart (tombol +) untuk melihat selnya";
    var stats = held.printed;
    if (!stats.candles || stats.text) return "";
    if (stats.rowPx < FP_TEXT_HEIGHT) {
      var ticks = Number(held.options.footprint_ticks) || 0;
      var hint = "   | baris terlalu tipis untuk angka";
      if (ticks > 0 && stats.rowPx > 0) {
        // Cadangan 25%: skala harga ikut bergeser saat candle baru masuk.
        hint += ": isi Tick per baris " + niceUp((ticks * FP_TEXT_HEIGHT * 1.25) / stats.rowPx) + " atau lebih";
      }
      return hint + ", atau seret sumbu harga untuk meregangkan";
    }
    return "   | sel terlalu sempit untuk angka: perbesar chart (tombol +)";
  }

  function paintLegend(held, time) {
    var node = document.getElementById(held.id + "-legend");
    if (node) fillLegend(node, held, time);
    var second = document.getElementById(held.id + "-profile");
    if (second) second.textContent = profileText(held, time);
    var third = document.getElementById(held.id + "-footprint");
    if (third) third.textContent = footprintText(held, time);
    var fourth = document.getElementById(held.id + "-trade");
    if (fourth) fourth.textContent = tradeText(held, time);
    paintOverlayValues(held, time);
  }

  // Trade yang memuat candle di bawah kursor; tanpa kursor: trade yang sedang dipilih.
  function tradeText(held, time) {
    if (!held.trades || !held.trades.length) return "";
    var found = null;
    var i;
    if (time !== undefined && time !== null) {
      for (i = 0; i < held.trades.length; i++) {
        if (time >= held.trades[i].from && time <= held.trades[i].to) found = held.trades[i];
      }
    } else {
      for (i = 0; i < held.trades.length; i++) {
        if (held.trades[i].no === held.focus) found = held.trades[i];
      }
    }
    return found ? found.info : "";
  }

  // Nilai tiap garis indikator di candle bawah kursor, ditulis ke elemen ber-id "<id>-v-<nomor indikator>".
  function paintOverlayValues(held, time) {
    var texts = {};
    if (held.overlays && held.overlays.length) {
      var at = time;
      if (at === undefined || at === null || !held.byTime[at]) {
        at = held.candles.length ? held.candles[held.candles.length - 1].time : null;
      }
      held.overlays.forEach(function (line) {
        var value = at === null ? undefined : line.values[at];
        var shown = value === undefined ? "-" : money(value);
        var piece = (line.name ? line.name + " " : "") + shown;
        texts[line.group] = texts[line.group] ? texts[line.group] + "   " + piece : piece;
      });
    }
    // Semua kotak nilai di legenda ditulis, termasuk yang indikatornya tidak punya garis: tanpa ini angka garis
    // yang sudah dilepas (mis. garis strategi saat pindah catatan atau pindah ke chart bebas) tertinggal di baris
    // indikator lain yang menempati tempatnya.
    var prefix = held.id + "-v-";
    var nodes = document.querySelectorAll('[id^="' + prefix + '"]');
    for (var i = 0; i < nodes.length; i++) {
      var text = texts[nodes[i].id.slice(prefix.length)] || "";
      if (nodes[i].textContent !== text) nodes[i].textContent = text;
    }
  }

  // ---------------------------------------------------------------- Volume Profile dan TPO (kanvas)
  function inArea(price, low, high) {
    return price >= low && price <= high;
  }

  function levelLine(ctx, y, left, right, color, dashed, label, inset) {
    if (y === null || right - left < 4) return;
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = dashed ? 1 : 1.5;
    ctx.setLineDash(dashed ? [4, 3] : []);
    ctx.beginPath();
    ctx.moveTo(left, Math.round(y) + 0.5);
    ctx.lineTo(right, Math.round(y) + 0.5);
    ctx.stroke();
    if (right - left > 110) {
      ctx.setLineDash([]);
      ctx.fillStyle = color;
      ctx.font = "10px sans-serif";
      ctx.textAlign = "right";
      ctx.textBaseline = "bottom";
      ctx.fillText(label, right - 3 - (inset || 0), Math.round(y) - 1); // inset: label TPO digeser agar tidak menimpa label VP
    }
    ctx.restore();
  }

  function drawDay(held, ctx, size, day, spacing) {
    var width = size.width;
    var options = showOf(held, day);
    var scale = held.chart.timeScale();
    var first = scale.timeToCoordinate(day.from);
    var last = scale.timeToCoordinate(day.to);
    if (first === null || last === null) return 0;
    var start = first - spacing / 2; // tepi kiri hari yang sebenarnya
    var right = last + spacing / 2;
    if (right < 0 || start > width) return 0;
    // Bila awal hari sudah tergulir keluar layar, profil ditempel di tepi kiri layar supaya tetap terbaca.
    var left = Math.max(start, 0);
    // `both`: jalur dibagi dua (TPO kiri, VP kanan), juga bila VP dan TPO hari itu dikirim sebagai dua profil.
    var both = day.show ? !!day.show.both : options.vp && options.tpo;
    // Lebar jalur: sebagian lebar satu hari, tetapi tidak lebih dari sebagian lebar layar supaya candle
    // tidak tertutup saat chart di-zoom dekat.
    var full = ((day.span || DAY_SECONDS) / held.chartSeconds) * spacing;
    var room = day.developing ? width - 2 - left : right - left;
    var lane = Math.max(Math.min(full * (both ? 0.6 : 0.45), width * (both ? 0.36 : 0.24), room), 0);
    var tpoLane = options.tpo ? (both ? lane * 0.38 : lane) : 0;
    var vpStart = left + (both ? lane * 0.42 : 0);
    var vpLane = options.vp ? (both ? lane * 0.58 : lane) : 0;
    var maxTpo = 0;
    var maxVp = 0;
    var i;
    for (i = 0; i < day.prices.length; i++) {
      if (day.tpo[i] > maxTpo) maxTpo = day.tpo[i];
      if (day.vp[i] > maxVp) maxVp = day.vp[i];
    }
    var rows = 0;
    for (i = 0; i < day.prices.length; i++) {
      var price = day.prices[i];
      // Baris harga mencakup (price - row_size, price]: `price` adalah batas atasnya.
      var top = held.candle.priceToCoordinate(price);
      var bottom = held.candle.priceToCoordinate(price - day.row_size);
      if (top === null || bottom === null) continue;
      var height = Math.max(bottom - top, 1);
      var gap = height >= 4 ? 1 : 0;
      if (options.tpo && maxTpo > 0 && day.tpo[i] > 0) {
        var alpha = price === day.tpo_poc ? 0.85 : inArea(price, day.tpo_val, day.tpo_vah) ? 0.5 : 0.22;
        ctx.fillStyle = "rgba(" + TPO_RGB + "," + alpha + ")";
        ctx.fillRect(left, top + gap, Math.max((day.tpo[i] / maxTpo) * tpoLane, 1), height - gap);
        rows++;
      }
      if (options.vp && maxVp > 0 && day.vp[i] > 0) {
        var strong = price === day.vp_poc ? 0.85 : inArea(price, day.vp_val, day.vp_vah) ? 0.5 : 0.22;
        var bull = (day.vp_bull[i] / maxVp) * vpLane;
        var bear = (day.vp_bear[i] / maxVp) * vpLane;
        ctx.fillStyle = "rgba(" + UP_RGB + "," + strong + ")";
        ctx.fillRect(vpStart, top + gap, bull, height - gap);
        ctx.fillStyle = "rgba(" + DOWN_RGB + "," + strong + ")";
        ctx.fillRect(vpStart + bull, top + gap, Math.max(bear, bull > 0 ? 0 : 1), height - gap);
        rows++;
      }
    }
    if (options.levels) {
      var end = day.developing ? Math.max(right, left + lane) : right;
      var half = day.row_size / 2;
      var y = function (value) {
        return held.candle.priceToCoordinate(value - half); // garis lewat tengah barisnya
      };
      if (options.vp) {
        levelLine(ctx, y(day.vp_poc), left, end, VP_LINE, false, "VP POC");
        levelLine(ctx, y(day.vp_vah), left, end, VP_LINE, true, "VP VAH");
        levelLine(ctx, y(day.vp_val), left, end, VP_LINE, true, "VP VAL");
      }
      if (options.tpo) {
        var amber = "rgb(" + TPO_RGB + ")";
        var inset = options.vp ? 52 : 0;
        levelLine(ctx, y(day.tpo_poc), left, end, amber, false, "TPO POC", inset);
        levelLine(ctx, y(day.tpo_vah), left, end, amber, true, "TPO VAH", inset);
        levelLine(ctx, y(day.tpo_val), left, end, amber, true, "TPO VAL", inset);
      }
    }
    // Batas hari: garis tegak tipis di tepi kiri. Profil rentang punya tepinya sendiri (lihat drawRanges).
    if (!day.range) {
      ctx.fillStyle = "rgba(255,255,255,0.18)";
      ctx.fillRect(Math.round(start), 0, 1, size.height);
    }
    if (day.partial) {
      ctx.fillStyle = "rgba(255,255,255,0.55)";
      ctx.font = "10px sans-serif";
      ctx.textAlign = "left";
      ctx.textBaseline = "bottom";
      ctx.fillText("sebagian", left + 3, size.height - 4);
    }
    return rows;
  }

  function drawProfiles(held, ctx, size) {
    var stats = { days: 0, rows: 0, ranges: 0 };
    held.drawn = stats;
    var options = held.options;
    var spacing = held.chart.timeScale().options().barSpacing;
    if (held.profiles.length && (options.vp || options.tpo)) {
      held.profiles.forEach(function (day) {
        var rows = drawDay(held, ctx, size, day, spacing);
        if (rows) {
          stats.days++;
          stats.rows += rows;
        }
      });
    }
    (held.ranges || []).forEach(function (range) {
      if (range.empty || !range.prices) return;
      // Saat footprint per candle tampil, jalur delta dan volume digambar di depan (lihat drawRangePrints).
      if (drawRange(held, ctx, size, range, spacing, printsShown(range, spacing) ? "rest" : "all")) stats.ranges++;
    });
  }

  // ---------------------------------------------------------------- Profil rentang (tata letak tab Research)
  // Dari garis tegak (sumbu) di kiri rentang: batang delta ke KIRI, batang volume total ke KANAN. TPO di sisi
  // kanan rentang. Warnanya sama dengan VP_Segment_Figure di tab Research.
  // True bila footprint per candle rentang ini sedang digambar (candle cukup lebar).
  function printsShown(range, spacing) {
    return !!range.printMap && spacing >= FP_MIN_SPACING;
  }

  // `outside`: jalur delta dan volume ditaruh di KIRI LUAR rentang (dipakai saat footprint per candle tampil,
  // supaya footprint candle pertama tidak tertutup), seperti "VP dan Delta di kiri candle" di tab Research.
  function rangeLanes(held, size, range, spacing, outside) {
    var scale = held.chart.timeScale();
    var first = scale.timeToCoordinate(range.from);
    var last = scale.timeToCoordinate(range.to);
    if (first === null || last === null) return null;
    var start = first - spacing / 2;
    var right = last + spacing / 2;
    var area = gapArea(held, range, spacing, size.width);
    if (start > size.width && !(area && area.left <= size.width)) return null;
    if (right < 0 && !area) return null;
    // Bila awal rentang sudah tergulir keluar layar, profil ditempel di tepi kiri layar supaya tetap terbaca.
    var left = Math.max(start, 0);
    var full = right - start;
    var show = range.show || {};
    if (area) {
      // Mode berjarak: jalur delta dan volume serta TPO pindah ke ruang kosong di awal atau di akhir session.
      if (area.right < 0) return null;
      var lanesAt = area.lanes;
      var tpoAt = area.tpo;
      var wide = lanesAt && (show.vp || show.delta) ? lanesAt.width : 0;
      var laneLeft = lanesAt ? lanesAt.left : area.left;
      var pivot = laneLeft + (show.delta ? (show.vp ? wide * 0.43 : wide) : 0);
      return {
        start: start,
        left: left,
        right: right,
        lane: wide,
        axis: pivot,
        deltaLane: pivot - laneLeft,
        vpLane: show.vp ? laneLeft + wide - pivot : 0,
        tpoLane: show.tpo && tpoAt ? tpoAt.width : 0,
        tpoStart: tpoAt ? tpoAt.left : area.left,
        gap: true,
        lineStart: area.left, // garis level diperpanjang dari awal ruang kosong di awal session ...
        lineEnd: area.right, // ... sampai ujung ruang kosong di akhir session
        pinned: area.pinned, // ruang awal sedang ditempel di tepi kiri layar (digambar di depan candle)
        pinLeft: area.left,
        pinRight: area.startRight,
        lanesFront: !!area.front.lanes,
        tpoFront: !!area.front.tpo,
      };
    }
    var lane = show.vp || show.delta ? Math.max(Math.min(full * 0.35, size.width * 0.3, right - left), 0) : 0;
    if (outside) {
      // Bila awal rentang di luar layar, jalur menempel di tepi kiri layar; dipersempit agar candle tetap terbaca.
      lane = Math.min(lane, 200);
      left = Math.max(start - lane - 2, 0);
    }
    var axis = left + (show.delta ? (show.vp ? lane * 0.43 : lane) : 0);
    var tpoLane = show.tpo ? Math.max(Math.min(full * 0.34, size.width * 0.24, right - left - lane), 0) : 0;
    return {
      start: start,
      left: left,
      right: right,
      lane: lane,
      axis: axis,
      deltaLane: axis - left,
      vpLane: show.vp ? left + lane - axis : 0,
      tpoLane: tpoLane,
      tpoStart: right - tpoLane - Math.min(full * 0.01, 4),
    };
  }

  // `mode`: "all" = semuanya; "lanes" = hanya jalur delta dan volume, di kiri luar rentang di atas latar gelap
  // (dipakai saat footprint per candle tampil); "rest" = sisanya (TPO, garis level) tanpa jalur itu.
  // "front" = bagian yang ruang awalnya sedang ditempel di tepi kiri layar (mode berjarak), di atas latar gelap
  // dan di depan candle; bagian itu dilewati oleh mode lain supaya tidak tergambar dua kali.
  function drawRange(held, ctx, size, range, spacing, mode) {
    var front = mode === "front";
    var lanesOnly = mode === "lanes" || front;
    var at = rangeLanes(held, size, range, spacing, mode === "lanes");
    if (!at) return 0;
    if (front && !at.pinned) return 0;
    var lanes = front ? !!at.lanesFront : mode === "lanes" ? !at.lanesFront : mode !== "rest" && !at.lanesFront;
    var tpoOn = front ? !!at.tpoFront : mode !== "lanes" && !at.tpoFront;
    var show = range.show || {};
    var count = range.prices.length;
    var maxTpo = 0;
    var maxVp = 0;
    var maxDelta = 0;
    var i;
    for (i = 0; i < count; i++) {
      if (range.tpo[i] > maxTpo) maxTpo = range.tpo[i];
      if (range.vp[i] > maxVp) maxVp = range.vp[i];
      var spread = Math.abs(range.vp_bull[i] - range.vp_bear[i]);
      if (spread > maxDelta) maxDelta = spread;
    }
    var first = held.candle.priceToCoordinate(range.prices[count - 1]);
    var floor = held.candle.priceToCoordinate(range.prices[0] - range.row_size);
    if (lanesOnly && !at.gap && first !== null && floor !== null && at.lane > 0) {
      ctx.fillStyle = "rgba(19,23,34,0.92)";
      ctx.fillRect(at.left, first - 2, at.lane + 2, floor - first + 4);
    }
    if (front && first !== null && floor !== null) {
      ctx.fillStyle = "rgba(19,23,34,0.96)"; // latar gelap ruang awal yang ditempel: candle di belakangnya tertutup
      ctx.fillRect(at.pinLeft, first - 18, at.pinRight - at.pinLeft, floor - first + 36);
    }
    var rows = 0;
    for (i = 0; i < count; i++) {
      var price = range.prices[i];
      // Baris harga mencakup (price - row_size, price]: `price` adalah batas atasnya.
      var top = held.candle.priceToCoordinate(price);
      var bottom = held.candle.priceToCoordinate(price - range.row_size);
      if (top === null || bottom === null) continue;
      var height = Math.max(bottom - top, 1);
      var gap = height >= 4 ? 1 : 0;
      if (lanes && show.vp && maxVp > 0 && range.vp[i] > 0) {
        ctx.fillStyle =
          price === range.vp_poc ? RANGE_POC : inArea(price, range.vp_val, range.vp_vah) ? RANGE_AREA : RANGE_TOTAL;
        ctx.fillRect(at.axis, top + gap, Math.max((range.vp[i] / maxVp) * at.vpLane, 1), height - gap);
        rows++;
      }
      if (lanes && show.delta && maxDelta > 0) {
        var delta = range.vp_bull[i] - range.vp_bear[i];
        if (delta !== 0) {
          var wide = Math.max((Math.abs(delta) / maxDelta) * at.deltaLane, 1);
          ctx.fillStyle = delta >= 0 ? RANGE_BULL : RANGE_BEAR;
          ctx.fillRect(at.axis - wide, top + gap, wide, height - gap);
          if (!show.vp) rows++;
        }
      }
      if (tpoOn && show.tpo && maxTpo > 0 && range.tpo[i] > 0) {
        var alpha = price === range.tpo_poc ? 0.85 : inArea(price, range.tpo_val, range.tpo_vah) ? 0.5 : 0.22;
        ctx.fillStyle = "rgba(" + TPO_RGB + "," + alpha + ")";
        ctx.fillRect(at.tpoStart, top + gap, Math.max((range.tpo[i] / maxTpo) * at.tpoLane, 1), height - gap);
        if (!lanes || (!show.vp && !show.delta)) rows++;
      }
    }
    if (lanes && (show.vp || show.delta) && first !== null && floor !== null) {
      ctx.fillStyle = RANGE_AXIS;
      ctx.fillRect(Math.round(at.axis), first, 1, floor - first);
    }
    if (lanesOnly && !front) return rows;
    if (show.levels) {
      var half = range.row_size / 2;
      var y = function (value) {
        return held.candle.priceToCoordinate(value - half); // garis lewat tengah barisnya
      };
      // Mode berjarak: label tetap di ujung candle session, garisnya diteruskan tanpa label sampai ujung ruang.
      var level = function (value, color, dashed, label, inset) {
        var lineY = y(value);
        if (front) {
          // Ruang awal yang ditempel: garisnya diteruskan di atas latar gelap, tanpa label.
          levelLine(ctx, lineY, Math.max(at.pinLeft, 0), at.pinRight, color, dashed, "", 0);
          return;
        }
        levelLine(ctx, lineY, at.left, Math.max(at.right, at.left), color, dashed, label, inset);
        if (at.gap) levelLine(ctx, lineY, Math.max(at.right, 0), at.lineEnd, color, dashed, "", 0);
        if (at.gap && !at.pinned && at.lineStart < at.start) {
          levelLine(ctx, lineY, Math.max(at.lineStart, 0), at.start, color, dashed, "", 0);
        }
      };
      if (show.vp) {
        level(range.vp_poc, RANGE_POC_LINE, false, "VP POC");
        level(range.vp_vah, RANGE_VAH, true, "VP VAH");
        level(range.vp_val, RANGE_VAL, true, "VP VAL");
      }
      if (show.tpo) {
        var amber = "rgb(" + TPO_RGB + ")";
        var inset = show.vp || show.both ? 52 : 0; // `both`: VP session yang sama digambar isi lain
        level(range.tpo_poc, amber, false, "TPO POC", inset);
        level(range.tpo_vah, amber, true, "TPO VAH", inset);
        level(range.tpo_val, amber, true, "TPO VAL", inset);
      }
    }
    if (front) return rows || 1;
    if (range.partial) {
      ctx.fillStyle = "rgba(255,255,255,0.55)";
      ctx.font = "10px sans-serif";
      ctx.textAlign = "left";
      ctx.textBaseline = "bottom";
      ctx.fillText("sebagian", at.left + 3, size.height - RANGE_BAR - 4);
    }
    return lanes ? rows : rows || 1; // "rest": rentang tetap dihitung tergambar walau tanpa TPO
  }

  function profilePrimitive(held) {
    var renderer = {
      draw: function (target) {
        target.useMediaCoordinateSpace(function (scope) {
          drawProfiles(held, scope.context, scope.mediaSize);
        });
      },
    };
    var view = {
      zOrder: function () {
        return "bottom"; // di belakang candle
      },
      renderer: function () {
        return renderer;
      },
    };
    return {
      attached: function (param) {
        held.redraw = param.requestUpdate;
      },
      detached: function () {
        held.redraw = null;
      },
      updateAllViews: function () {},
      paneViews: function () {
        return [view];
      },
    };
  }

  // ---------------------------------------------------------------- Jarak antar session
  // Mode "Berjarak": di tiap pergantian session disisipkan slot kosong (whitespace Lightweight Charts): ruang
  // AKHIR session lama lalu ruang AWAL session baru. Tiap bagian profil session (Volume Profile dan Delta, TPO,
  // tabel footprint) digambar di salah satu ruang itu sesuai pilihan pemilik, supaya tidak menutup candle. Slot
  // itu masuk ke `held.candles` sebagai `{time, gap: true, side}` supaya nomor candle (logical index) = nomor di
  // larik. Waktunya palsu: beberapa detik sesudah candle terakhir session lama atau sebelum candle pertama
  // session baru (timeframe chart minimal 1 menit, jadi tidak bentrok). Candle pertama chart juga diberi ruang
  // awal. Session terakhir tidak diberi ruang akhir (seri hanya bisa diperbarui di ujungnya); bagiannya memakai
  // ruang kosong di kanan chart.
  function sessionOf(time, offset) {
    return Math.floor((time - (offset || 0)) / 86400); // session = hari UTC = 08.00 WITA sampai 08.00 WITA
  }

  function gapCount(value) {
    var count = Math.floor(Number(value) || 0);
    return Math.max(0, Math.min(GAP_MAX, count));
  }

  function zoneCount(value) {
    var count = Math.floor(Number(value) || 0);
    return Math.max(0, Math.min(GAP_ZONE_MAX, count));
  }

  // Jumlah slot kosong di awal dan di akhir tiap session. Angka saja = hanya ruang akhir (bentuk lama).
  function gapPlan(gaps) {
    if (!gaps || typeof gaps === "number") return { start: 0, end: gapCount(gaps) };
    return { start: zoneCount(gaps.start), end: zoneCount(gaps.end) };
  }

  // Waktu palsu untuk `count` slot kosong, mulai `from` melangkah `step` (+1 atau -1) detik. Kelipatan 60 detik
  // dilewati supaya sumbu waktu tidak memberinya label (lihat gapTick).
  function fakeTimes(from, step, count) {
    var out = [];
    for (var time = from; out.length < count; time += step) {
      if (time % 60 !== 0) out.push(time);
    }
    return out;
  }

  // Larik candle dengan slot kosong di tiap pergantian session: ruang AKHIR session lama (`side: "end"`) lalu
  // ruang AWAL session baru (`side: "start"`). Candle pertama juga diberi ruang awal, dan session terakhir tidak
  // diberi ruang akhir (lihat catatan di atas). Slot lama dibuang dulu, jadi aman dipanggil berulang. `gaps` 0 =
  // hanya candle asli. Bila jarak waktu dua candle tidak cukup (timeframe 1 menit hanya muat 59 slot), kedua
  // ruang dikecilkan sebanding.
  function withGaps(candles, gaps, offset) {
    var plan = gapPlan(gaps);
    var out = [];
    var before = null;
    var push = function (side) {
      return function (time) {
        out.push({ time: time, gap: true, side: side });
      };
    };
    for (var i = 0; i < candles.length; i++) {
      var bar = candles[i];
      if (bar.gap) continue;
      if (!before) {
        fakeTimes(bar.time - 1, -1, plan.start).reverse().forEach(push("start"));
      } else if ((plan.start || plan.end) && sessionOf(bar.time, offset) !== sessionOf(before.time, offset)) {
        var room = bar.time - before.time - 1 - (Math.floor((bar.time - 1) / 60) - Math.floor(before.time / 60));
        var end = plan.end;
        var start = plan.start;
        if (start + end > room) {
          end = Math.floor((plan.end * room) / (plan.start + plan.end));
          start = Math.max(Math.min(plan.start, room - end), 0);
        }
        fakeTimes(before.time + 1, 1, end).forEach(push("end"));
        fakeTimes(bar.time - 1, -1, start).reverse().forEach(push("start"));
      }
      out.push(bar);
      before = bar;
    }
    return out;
  }

  // Berapa isi larik di depan yang dibuang supaya candle ASLI tinggal `maxBars` (0 = belum perlu; baru dibuang
  // setelah lebih 50 candle). Slot kosong mode berjarak tidak dihitung sebagai candle: dulu ikut dihitung, sehingga
  // candle asli terbuang lebih awal dan nomor candle di sumbu waktu tidak lagi cocok dengan garis indikator.
  function trimCount(candles, maxBars) {
    var limit = Math.floor(Number(maxBars) || 0);
    if (limit <= 0) return 0;
    var real = 0;
    candles.forEach(function (bar) {
      if (!bar.gap) real++;
    });
    if (real <= limit + 50) return 0;
    var cut = 0;
    for (var drop = real - limit; drop > 0 && cut < candles.length; cut++) {
      if (!candles[cut].gap) drop--;
    }
    return cut;
  }

  // Petak tiap bagian profil session di ruang kosong sesudah session itu, urut dari kiri. Tabel footprint mendapat
  // dua bagian (dua kolom berangka: Bear dan Bull), bagian lain satu bagian.
  // `left` = tepi kanan candle terakhir session. Mengembalikan {left, right, <bagian>: {left, width}}.
  function gapSlots(left, width, parts) {
    var out = { left: left, right: left + width };
    var total = 0;
    parts.forEach(function (name) {
      total += GAP_SHARE[name] || 1;
    });
    if (!total) return out;
    var at = left;
    parts.forEach(function (name) {
      var slot = (width * (GAP_SHARE[name] || 1)) / total;
      var pad = Math.min(4, slot * 0.08);
      out[name] = { left: at + pad, width: Math.max(slot - pad * 2, 1) };
      at += slot;
    });
    return out;
  }

  // Ruang kosong milik satu profil session, atau null bila chart tidak dalam mode berjarak. Ruang awal = slot
  // kosong sebelum candle pertama session, ruang akhir = slot kosong sesudah candle terakhirnya (session terakhir:
  // ruang kosong di kanan chart). Mengembalikan {left, right, startRight, endLeft, pinned, front, <bagian>}.
  // `pinned`: awal session sudah tergulir keluar layar, jadi ruang awal ditempel di tepi kiri layar (dan ikut
  // keluar bersama candle terakhir session); bagian di ruang itu ditandai di `front` supaya digambar di depan.
  function gapArea(held, range, spacing, width) {
    var show = range.show || {};
    if (!held.gapBars || !show.gap) return null;
    var scale = held.chart.timeScale();
    var first = scale.timeToCoordinate(range.from);
    var last = scale.timeToCoordinate(range.to);
    if (first === null || last === null) return null;
    var startParts = show.gap_start || [];
    var endParts = show.gap_end || show.gap_parts || [];
    var a = held.index[range.from];
    var b = held.index[range.to];
    var before = 0;
    var after = 0;
    var i;
    if (a !== undefined) {
      for (i = a - 1; i >= 0 && held.candles[i].gap && held.candles[i].side === "start"; i--) before++;
    }
    if (b !== undefined) {
      if (realIndex(held, held.candles.length - 1) === b) after = held.gapEnd;
      else {
        for (i = b + 1; i < held.candles.length && held.candles[i].gap && held.candles[i].side !== "start"; i++) {
          after++;
        }
      }
    }
    var sessionLeft = first - spacing / 2;
    var sessionRight = last + spacing / 2;
    var startWidth = startParts.length ? before * spacing : 0;
    var startLeft = sessionLeft - startWidth;
    var pinned = false;
    if (startParts.length && startLeft < 0 && sessionRight > 0) {
      var shares = 0;
      startParts.forEach(function (name) {
        shares += GAP_SHARE[name] || 1;
      });
      var chartWidth = width || held.el.clientWidth || 0;
      startWidth = Math.max(startWidth, Math.min(chartWidth * GAP_PIN_SHARE, shares * GAP_PIN_PART));
      startLeft = Math.min(startWidth, sessionRight) - startWidth;
      pinned = true;
    }
    var out = {
      left: startLeft,
      right: sessionRight + (endParts.length ? after * spacing : 0),
      startRight: startLeft + startWidth,
      endLeft: sessionRight,
      pinned: pinned,
      front: {},
    };
    var slots = gapSlots(startLeft, startWidth, startParts);
    startParts.forEach(function (name) {
      out[name] = slots[name];
      out.front[name] = pinned;
    });
    slots = gapSlots(sessionRight, after * spacing, endParts);
    endParts.forEach(function (name) {
      out[name] = slots[name];
    });
    return out;
  }

  // Slot kosong ruang awal ("start") atau akhir ("end") dari kiriman Python. Kiriman lama tanpa angka itu: semua
  // bagian di ruang akhir selebar `session_gap`.
  function gapZone(options, side) {
    var value = options["session_gap_" + side];
    if (value === undefined || value === null) return side === "end" ? gapCount(options.session_gap) : 0;
    return zoneCount(value);
  }

  function gapsOf(held) {
    return { start: held.gapStart, end: held.gapEnd };
  }

  // Ruang kosong di kanan candle terakhir (jumlah candle): 6 bawaan, atau selebar jarak antar session.
  function rightRoom(gapBars) {
    return Math.max(6, (gapBars || 0) + 0.5);
  }

  // Sumbu waktu: slot kosong tidak diberi label. null = pakai label bawaan pustaka.
  function gapTick(time) {
    return typeof time === "number" && time % 60 !== 0 ? "" : null;
  }

  // ---------------------------------------------------------------- Garis open session (kanvas)
  // Kiriman Python -> garis dengan waktu yang sudah digeser ke WITA.
  function toOpens(payload) {
    return (payload.opens || []).map(function (row) {
      return { from: shift(row.from, payload), to: shift(row.to, payload), price: row.price };
    });
  }

  // Candle terakhir yang waktunya sebelum `limit`, atau null. `candles` urut waktu.
  function lastCandleBefore(candles, limit) {
    var low = 0;
    var high = candles.length - 1;
    var found = -1;
    while (low <= high) {
      var mid = (low + high) >> 1;
      if (candles[mid].time < limit) {
        found = mid;
        low = mid + 1;
      } else high = mid - 1;
    }
    while (found >= 0 && candles[found].gap) found--; // slot kosong antar session bukan candle
    return found >= 0 ? candles[found] : null;
  }

  // Warna garis open session: hijau bila harga penutupan session (session berjalan: harga saat ini) di atas atau
  // sama dengan harga bukanya, merah bila di bawahnya.
  function openLineColor(close, open) {
    return close < open ? DOWN : UP;
  }

  // Garis putus-putus mendatar di harga buka tiap session, dari candle pertama sampai candle terakhir session itu.
  function drawOpens(held, ctx, size) {
    held.opensDrawn = [];
    var scale = held.chart.timeScale();
    var half = scale.options().barSpacing / 2;
    (held.opens || []).forEach(function (row) {
      var last = lastCandleBefore(held.candles, row.to);
      if (!last || last.time < row.from) return;
      var left = scale.timeToCoordinate(row.from);
      var right = scale.timeToCoordinate(last.time);
      var y = held.candle.priceToCoordinate(row.price);
      if (left === null || right === null || y === null) return;
      left -= half;
      right += half;
      if (right < 0 || left > size.width) return;
      var color = openLineColor(last.close, row.price);
      ctx.save();
      ctx.strokeStyle = color;
      ctx.lineWidth = 1;
      ctx.setLineDash([6, 4]);
      ctx.beginPath();
      ctx.moveTo(Math.max(left, 0), Math.round(y) + 0.5);
      ctx.lineTo(Math.min(right, size.width), Math.round(y) + 0.5);
      ctx.stroke();
      if (right - left > 90) {
        ctx.setLineDash([]);
        ctx.fillStyle = color;
        ctx.font = "10px sans-serif";
        ctx.textAlign = "right";
        ctx.textBaseline = "bottom";
        // Label di ujung kanan garis, supaya tidak menimpa legenda di pojok kiri atas chart.
        ctx.fillText("Open " + money(row.price), Math.min(right, size.width) - 3, Math.round(y) - 1);
      }
      ctx.restore();
      held.opensDrawn.push({ from: row.from, price: row.price, close: last.close, color: color });
    });
  }

  function opensPrimitive(held) {
    var renderer = {
      draw: function (target) {
        target.useMediaCoordinateSpace(function (scope) {
          drawOpens(held, scope.context, scope.mediaSize);
        });
      },
    };
    var view = {
      zOrder: function () {
        return "normal";
      },
      renderer: function () {
        return renderer;
      },
    };
    return {
      attached: function (param) {
        held.redrawOpens = param.requestUpdate;
      },
      detached: function () {
        held.redrawOpens = null;
      },
      updateAllViews: function () {},
      paneViews: function () {
        return [view];
      },
    };
  }

  // ---------------------------------------------------------------- Kotak posisi terbuka (kanvas)
  // Kiriman Python -> kotak dengan waktu yang sudah digeser ke WITA. null = tidak ada posisi.
  function toPosition(payload) {
    var box = payload.position;
    if (!box || typeof box.entry !== "number") return null;
    var has = box.time !== undefined && box.time !== null;
    return {
      side: box.side,
      time: has ? shift(box.time, payload) : null,
      entry: box.entry,
      stop: typeof box.stop === "number" ? box.stop : null,
      target: typeof box.take_profit === "number" ? box.take_profit : null,
      pnl: typeof box.pnl === "number" ? box.pnl : null,
      pnlText: box.pnl_text || "",
      stopText: box.stop_text || "",
      targetText: box.target_text || "",
    };
  }

  // Letak kotak dalam piksel panel harga. null = tidak ada yang bisa digambar.
  function positionGeometry(held, size) {
    var box = held.position;
    if (!box) return null;
    var yEntry = held.candle.priceToCoordinate(box.entry);
    if (yEntry === null) return null;
    var scale = held.chart.timeScale();
    var spacing = scale.options().barSpacing;
    var left = 0; // candle masuk sudah di luar data chart: mulai dari tepi kiri
    if (box.time !== null && held.byTime[box.time]) {
      var x = scale.timeToCoordinate(box.time);
      if (x !== null) left = x - spacing / 2;
    }
    left = Math.max(left, 0);
    var right = size.width;
    if (right - left < 2) return null;
    return {
      left: left,
      right: right,
      yEntry: yEntry,
      yStop: box.stop === null ? null : held.candle.priceToCoordinate(box.stop),
      yTarget: box.target === null ? null : held.candle.priceToCoordinate(box.target),
    };
  }

  function drawPositionAreas(held, ctx, size) {
    var at = positionGeometry(held, size);
    held.boxDrawn = { areas: 0, labels: [], left: null, right: null };
    if (!at) return;
    held.boxDrawn.left = at.left;
    held.boxDrawn.right = at.right;
    ctx.save();
    [
      [at.yStop, DOWN_RGB],
      [at.yTarget, UP_RGB],
    ].forEach(function (pair) {
      if (pair[0] === null) return;
      var top = Math.min(at.yEntry, pair[0]);
      var height = Math.abs(at.yEntry - pair[0]);
      if (height < 1) return;
      ctx.fillStyle = "rgba(" + pair[1] + "," + BOX_FILL + ")";
      ctx.fillRect(at.left, top, at.right - at.left, height);
      held.boxDrawn.areas++;
    });
    ctx.restore();
  }

  // Letak teks keterangan di pojok kiri atas chart (OHLC, profil, footprint), dalam piksel panel harga.
  function legendBlocks(held) {
    var host = document.getElementById(held.id);
    if (!host || !document.createRange) return [];
    var origin = host.getBoundingClientRect();
    var blocks = [];
    ["-legend", "-profile", "-footprint"].forEach(function (suffix) {
      var node = document.getElementById(held.id + suffix);
      if (!node || !node.textContent) return;
      var range = document.createRange();
      range.selectNodeContents(node);
      var rect = range.getBoundingClientRect();
      if (rect.width < 1 || rect.height < 1) return;
      blocks.push({
        left: rect.left - origin.left,
        right: rect.right - origin.left,
        top: rect.top - origin.top,
        bottom: rect.bottom - origin.top,
      });
    });
    return blocks;
  }

  // Label berlatar pekat, teks putih, di tengah kotak. `y` = garis tengah label.
  function boxLabel(held, ctx, size, at, text, y, rgb, legends) {
    if (!text || y === null) return;
    ctx.font = BOX_LABEL_FONT;
    var width = Math.ceil(ctx.measureText(text).width) + BOX_LABEL_PAD * 2;
    var limit = size.width - BOX_TITLE_GAP - width; // jangan menimpa tulisan garis harga di kanan
    var x = (at.left + at.right) / 2 - width / 2;
    x = Math.max(Math.min(x, limit), 4);
    var top = Math.min(Math.max(y - BOX_LABEL_HEIGHT / 2, 2), size.height - BOX_LABEL_HEIGHT - 2);
    // Teks keterangan di pojok kiri atas tetap terbaca: label digeser ke kanannya, atau ke bawahnya bila sempit.
    (legends || []).forEach(function (block) {
      var hit = x < block.right + 6 && x + width > block.left && top < block.bottom && top + BOX_LABEL_HEIGHT > block.top;
      if (!hit) return;
      if (block.right + 8 <= limit) x = block.right + 8;
      else top = block.bottom + 2;
    });
    ctx.fillStyle = "rgba(" + rgb + ",0.92)";
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(x, top, width, BOX_LABEL_HEIGHT, 4);
    else ctx.rect(x, top, width, BOX_LABEL_HEIGHT);
    ctx.fill();
    ctx.fillStyle = "#ffffff";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(text, x + width / 2, top + BOX_LABEL_HEIGHT / 2 + 0.5);
    held.boxDrawn.labels.push({ text: text, x: x, y: top, width: width, rgb: rgb });
  }

  function drawPositionLabels(held, ctx, size) {
    var at = positionGeometry(held, size);
    var box = held.position;
    if (!at || !box) return;
    if (!held.boxDrawn) held.boxDrawn = { areas: 0, labels: [], left: at.left, right: at.right };
    held.boxDrawn.labels = [];
    var legends = legendBlocks(held);
    var away = BOX_LABEL_HEIGHT / 2 + 3;
    // Label stop dan target menempel di tepi luar areanya, di sisi dalam. Area yang terlalu tipis (label akan
    // menimpa label PnL di garis masuk): label pindah ke sisi luar.
    function edge(yLevel) {
      var room = Math.abs(yLevel - at.yEntry) >= BOX_LABEL_HEIGHT * 1.5 + 6;
      var outward = yLevel >= at.yEntry ? 1 : -1;
      return yLevel + (room ? -outward : outward) * away;
    }
    ctx.save();
    if (at.yStop !== null) boxLabel(held, ctx, size, at, box.stopText, edge(at.yStop), DOWN_RGB, legends);
    if (at.yTarget !== null) boxLabel(held, ctx, size, at, box.targetText, edge(at.yTarget), UP_RGB, legends);
    // PnL berjalan di garis masuk: hijau bila untung atau impas, merah bila rugi.
    var tone = box.pnl !== null && box.pnl < 0 ? DOWN_RGB : UP_RGB;
    boxLabel(held, ctx, size, at, box.pnlText, at.yEntry, tone, legends);
    ctx.restore();
  }

  // ---------------------------------------------------------------- Hitung mundur candle (sumbu harga)
  // Sisa detik sampai candle berjalan tutup, atau null bila tidak layak ditampilkan. `lastOpen` = waktu buka candle
  // terakhir di chart dan `now` = jam sekarang, keduanya detik UTC. Candle terakhir harus candle saat ini atau
  // candle tepat sebelumnya (candle baru belum punya transaksi); selain itu datanya bukan data saat ini.
  function countdownSeconds(chartSeconds, lastOpen, now) {
    if (!(chartSeconds > 0) || lastOpen === null || lastOpen === undefined) return null;
    var elapsed = now - lastOpen;
    if (elapsed < 0 && elapsed > -COUNTDOWN_SKEW) elapsed = 0; // jam komputer sedikit tertinggal dari bursa
    if (elapsed < 0 || elapsed >= 2 * chartSeconds) return null;
    return Math.max(0, Math.ceil(chartSeconds - (elapsed % chartSeconds)));
  }

  // 75 -> "01:15"; 3725 -> "01:02:05" (jam hanya ditulis untuk timeframe satu jam ke atas).
  function countdownText(seconds, chartSeconds) {
    if (seconds === null) return "";
    var hours = Math.floor(seconds / 3600);
    var rest = pad(Math.floor((seconds % 3600) / 60)) + ":" + pad(seconds % 60);
    return chartSeconds > 3600 || hours ? pad(hours) + ":" + rest : rest;
  }

  function countdownNow(held) {
    var count = held.candles.length;
    if (!held.countdown || !count) return "";
    var lastOpen = held.candles[count - 1].time - held.tzOffset;
    return countdownText(countdownSeconds(held.chartSeconds, lastOpen, Date.now() / 1000), held.chartSeconds);
  }

  // Label sumbu harga selebar teksnya, jadi hitung mundur diberi spasi kiri dan kanan sampai selebar label harga
  // di atasnya: keduanya terlihat sebagai satu kotak. Lebar diukur seperti pustakanya (angka 2-9 dihitung "0").
  var measureCtx = null;
  function countdownPadded(text, priceText) {
    if (!text || !priceText) return text;
    if (!measureCtx) measureCtx = document.createElement("canvas").getContext("2d");
    if (!measureCtx) return text;
    measureCtx.font = COUNTDOWN_FONT;
    var width = function (value) {
      return measureCtx.measureText(value.replace(/[2-9]/g, "0")).width;
    };
    var space = width(" ");
    var spaces = space > 0 ? Math.round((width(priceText) - width(text)) / space) : 0;
    if (spaces <= 0) return text;
    var left = Math.floor(spaces / 2);
    return new Array(left + 1).join(" ") + text + new Array(spaces - left + 1).join(" ");
  }

  // Label di sumbu harga, menempel di bawah label harga terakhir dan sewarna dengannya.
  function countdownPrimitive(held) {
    var view = {
      coordinate: function () {
        var last = held.candles[held.candles.length - 1];
        var y = last ? held.candle.priceToCoordinate(last.close) : null;
        return y === null ? -1000 : y + COUNTDOWN_OFFSET;
      },
      text: function () {
        var last = held.candles[held.candles.length - 1];
        return countdownPadded(held.countdownShown || "", last ? held.candle.priceFormatter().format(last.close) : "");
      },
      textColor: function () {
        return "#ffffff";
      },
      backColor: function () {
        var last = held.candles[held.candles.length - 1];
        return last && last.close < last.open ? DOWN : UP;
      },
      visible: function () {
        return !!held.countdownShown;
      },
      tickVisible: function () {
        return false;
      },
    };
    var views = [view];
    function tick() {
      var text = countdownNow(held);
      if (text === held.countdownShown) return;
      held.countdownShown = text;
      if (held.redrawCountdown) held.redrawCountdown();
    }
    return {
      attached: function (param) {
        held.redrawCountdown = param.requestUpdate;
        held.countdownTimer = window.setInterval(tick, 250);
        held.countdownTick = tick;
      },
      detached: function () {
        held.redrawCountdown = null;
        if (held.countdownTimer) window.clearInterval(held.countdownTimer);
        held.countdownTimer = null;
      },
      updateAllViews: function () {},
      paneViews: function () {
        return [];
      },
      priceAxisViews: function () {
        return views;
      },
    };
  }

  function positionPrimitive(held) {
    function layer(draw, order) {
      var renderer = {
        draw: function (target) {
          target.useMediaCoordinateSpace(function (scope) {
            draw(held, scope.context, scope.mediaSize);
          });
        },
      };
      return {
        zOrder: function () {
          return order;
        },
        renderer: function () {
          return renderer;
        },
      };
    }
    var views = [layer(drawPositionAreas, "bottom"), layer(drawPositionLabels, "top")]; // area di belakang candle
    return {
      attached: function (param) {
        held.redrawBox = param.requestUpdate;
      },
      detached: function () {
        held.redrawBox = null;
      },
      updateAllViews: function () {},
      paneViews: function () {
        return views;
      },
      // Stop dan take profit ikut menentukan rentang sumbu harga, supaya areanya tidak terpotong.
      autoscaleInfo: function () {
        var box = held.position;
        if (!box) return null;
        var prices = [box.entry, box.stop, box.target].filter(function (price) {
          return price !== null;
        });
        return { priceRange: { minValue: Math.min.apply(null, prices), maxValue: Math.max.apply(null, prices) } };
      },
    };
  }

  // ---------------------------------------------------------------- Kotak trade arsip (chart simulasi, kanvas)
  function layered(held, pairs) {
    return pairs.map(function (pair) {
      var renderer = {
        draw: function (target) {
          target.useMediaCoordinateSpace(function (scope) {
            pair[0](held, scope.context, scope.mediaSize);
          });
        },
      };
      return {
        zOrder: function () {
          return pair[1];
        },
        renderer: function () {
          return renderer;
        },
      };
    });
  }

  // Letak satu kotak trade dalam piksel panel harga. null = di luar layar atau harganya tidak bisa dipetakan.
  function tradeGeometry(held, box, size, spacing) {
    if (typeof box.entry !== "number") return null;
    var scale = held.chart.timeScale();
    var first = scale.timeToCoordinate(box.from);
    var last = scale.timeToCoordinate(box.to);
    if (first === null || last === null) return null;
    var left = first - spacing / 2; // masuk di harga buka candle itu
    var right = last + spacing / 2;
    if (right < 0 || left > size.width) return null;
    var y = function (price) {
      return typeof price === "number" ? held.candle.priceToCoordinate(price) : null;
    };
    var yEntry = y(box.entry);
    if (yEntry === null) return null;
    return { left: left, right: right, yEntry: yEntry, yExit: y(box.exit), yStop: y(box.stop), yTarget: y(box.take_profit) };
  }

  function drawTradeAreas(held, ctx, size) {
    var spacing = held.chart.timeScale().options().barSpacing;
    var stats = { boxes: 0, labels: 0 };
    held.tradesDrawn = stats;
    ctx.save();
    held.trades.forEach(function (box) {
      var at = tradeGeometry(held, box, size, spacing);
      if (!at) return;
      var fill = function (yOther, rgb, alpha) {
        if (yOther === null) return;
        var height = Math.abs(at.yEntry - yOther);
        if (height < 1) return;
        ctx.fillStyle = "rgba(" + rgb + "," + alpha + ")";
        ctx.fillRect(at.left, Math.min(at.yEntry, yOther), at.right - at.left, height);
      };
      fill(at.yStop, DOWN_RGB, TRADE_RISK_FILL); // risiko: dari harga masuk ke stop
      fill(at.yTarget, UP_RGB, TRADE_RISK_FILL); // sasaran: dari harga masuk ke take profit (bila ada)
      fill(at.yExit, box.win ? UP_RGB : DOWN_RGB, TRADE_RESULT_FILL); // hasil: dari harga masuk ke harga keluar
      stats.boxes++;
    });
    ctx.restore();
  }

  function drawTradeLabels(held, ctx, size) {
    var spacing = held.chart.timeScale().options().barSpacing;
    var taken = legendBlocks(held);
    var stats = held.tradesDrawn || { boxes: 0, labels: 0 };
    stats.labels = 0;
    // Trade yang dipilih digambar lebih dulu supaya labelnya tidak kalah oleh label tetangganya.
    var order = held.trades.slice().sort(function (a, b) {
      return (b.no === held.focus ? 1 : 0) - (a.no === held.focus ? 1 : 0);
    });
    ctx.save();
    ctx.font = "600 11px sans-serif";
    order.forEach(function (box) {
      var at = tradeGeometry(held, box, size, spacing);
      if (!at) return;
      var focus = box.no === held.focus;
      ctx.setLineDash([]);
      ctx.strokeStyle = "rgba(224,227,235,0.85)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(at.left, Math.round(at.yEntry) + 0.5);
      ctx.lineTo(at.right, Math.round(at.yEntry) + 0.5);
      ctx.stroke();
      if (at.yExit !== null) {
        ctx.setLineDash([3, 3]);
        ctx.strokeStyle = box.win ? UP : DOWN;
        ctx.beginPath();
        ctx.moveTo(at.left, Math.round(at.yExit) + 0.5);
        ctx.lineTo(at.right, Math.round(at.yExit) + 0.5);
        ctx.stroke();
        ctx.setLineDash([]);
      }
      if (focus) {
        var ys = [at.yEntry, at.yExit, at.yStop, at.yTarget].filter(function (value) {
          return value !== null;
        });
        var top = Math.min.apply(null, ys);
        ctx.strokeStyle = "rgba(255,255,255,0.75)";
        ctx.strokeRect(Math.round(at.left) + 0.5, Math.round(top) + 0.5, at.right - at.left, Math.max.apply(null, ys) - top);
      }
      if (!box.text || at.yExit === null) return;
      var width = Math.ceil(ctx.measureText(box.text).width) + 12;
      if (!focus && at.right - at.left < width) return; // kotak sempit: rinciannya ada di baris keterangan
      var x = Math.max(4, Math.min((at.left + at.right) / 2 - width / 2, size.width - width - 4));
      // Label di luar area hasil, di sisi harga keluar.
      var y = at.yExit <= at.yEntry ? at.yExit - 20 : at.yExit + 2;
      y = Math.max(2, Math.min(y, size.height - 20));
      var hit = taken.some(function (block) {
        return x < block.right + 4 && x + width > block.left - 4 && y < block.bottom + 2 && y + 18 > block.top - 2;
      });
      if (hit) return;
      taken.push({ left: x, right: x + width, top: y, bottom: y + 18 });
      ctx.fillStyle = "rgba(" + (box.win ? UP_RGB : DOWN_RGB) + ",0.92)";
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(x, y, width, 18, 4);
      else ctx.rect(x, y, width, 18);
      ctx.fill();
      ctx.fillStyle = "#ffffff";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(box.text, x + width / 2, y + 9.5);
      stats.labels++;
    });
    ctx.restore();
  }

  function tradesPrimitive(held) {
    var views = layered(held, [
      [drawTradeAreas, "bottom"],
      [drawTradeLabels, "top"],
    ]);
    return {
      attached: function (param) {
        held.redrawTrades = param.requestUpdate;
      },
      detached: function () {
        held.redrawTrades = null;
      },
      updateAllViews: function () {},
      paneViews: function () {
        return views;
      },
      // Stop dan take profit trade yang terlihat ikut menentukan rentang sumbu harga, supaya areanya tidak terpotong.
      autoscaleInfo: function (from, to) {
        var low = Infinity;
        var high = -Infinity;
        held.trades.forEach(function (box) {
          var a = held.index[box.from];
          var b = held.index[box.to];
          if (a === undefined || b === undefined || b < from || a > to) return;
          [box.entry, box.exit, box.stop, box.take_profit].forEach(function (price) {
            if (typeof price !== "number") return;
            if (price < low) low = price;
            if (price > high) high = price;
          });
        });
        return high >= low ? { priceRange: { minValue: low, maxValue: high } } : null;
      },
    };
  }

  // ---------------------------------------------------------------- Gambar skrip indikator (kit indikator, kanvas)
  // Python (`features/kit`) mengirim payload.drawings: satu lapis per skrip per panel, berisi bgcolors, fills,
  // hlines, shapes, boxes, lines, labels, polylines. Semua waktu sudah digeser ke WITA oleh toDrawings.
  var TEXT_PX = { tiny: 9, small: 10, normal: 12, large: 14, huge: 18 };
  var SHAPE_PX = { tiny: 5, small: 7, normal: 9, large: 12, huge: 16 };

  function setDash(ctx, style, width) {
    ctx.setLineDash(style === "dashed" ? [6, 4] : style === "dotted" ? [width, width + 2] : []);
  }

  // Warna "#RRGGBB" atau "rgba(r,g,b,a)" dengan alpha dikalikan `factor`.
  function fade(color, factor) {
    var hex = /^#([0-9a-fA-F]{6})$/.exec(color || "");
    if (hex) {
      var digits = hex[1];
      var parts = [0, 2, 4].map(function (at) {
        return parseInt(digits.substr(at, 2), 16);
      });
      return "rgba(" + parts.join(",") + "," + factor + ")";
    }
    var rgba = /^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([0-9.]+)\s*)?\)$/.exec(color || "");
    if (!rgba) return color;
    var alpha = rgba[4] === undefined ? 1 : parseFloat(rgba[4]);
    return "rgba(" + rgba[1] + "," + rgba[2] + "," + rgba[3] + "," + Math.round(alpha * factor * 1000) / 1000 + ")";
  }

  // Waktu -> piksel mendatar. Waktu di luar candle (kiri, kanan, atau di lubang data) dihitung dari nomor candle
  // dengan jarak satu timeframe chart, supaya kotak dan garis boleh melewati candle terakhir.
  function xOf(held, time) {
    var count = held.candles.length;
    if (!count) return null;
    var position = held.index[time];
    if (position === undefined) {
      var firstAt = held.firstReal || 0; // slot kosong di depan candle pertama (mode berjarak) bukan candle
      var first = held.candles[firstAt].time;
      var last = held.candles[count - 1].time;
      if (time < first) position = firstAt + (time - first) / held.chartSeconds;
      else if (time > last) position = count - 1 + (time - last) / held.chartSeconds;
      else {
        var low = 0;
        var high = count - 1;
        while (high - low > 1) {
          var middle = (low + high) >> 1;
          if (held.candles[middle].time <= time) low = middle;
          else high = middle;
        }
        var span = held.candles[high].time - held.candles[low].time;
        position = low + (span > 0 ? (time - held.candles[low].time) / span : 0);
      }
    }
    // Pustaka chart mengembalikan 0 untuk nomor candle pecahan, jadi bagian pecahannya ditambahkan sendiri.
    var scale = held.chart.timeScale();
    var whole = Math.floor(position);
    var x = scale.logicalToCoordinate(whole);
    return x === null ? null : x + (position - whole) * scale.options().barSpacing;
  }

  function toDrawings(payload) {
    var move = function (time) {
      return shift(time, payload);
    };
    return (payload.drawings || []).map(function (layer) {
      return {
        group: layer.group,
        pane: layer.pane || 0,
        anchor: layer.anchor || "",
        stats: {},
        hlines: layer.hlines || [],
        bgcolors: (layer.bgcolors || []).map(function (item) {
          return { time: move(item.time), color: item.color };
        }),
        fills: (layer.fills || []).map(function (fill) {
          if (fill.band) return fill;
          return {
            points: fill.points.map(function (point) {
              return point ? { time: move(point.time), a: point.a, b: point.b, color: point.color } : null;
            }),
          };
        }),
        shapes: (layer.shapes || []).map(function (shape) {
          var copy = Object.assign({}, shape);
          copy.points = shape.points.map(function (point) {
            return { time: move(point.time), color: point.color, price: point.price };
          });
          return copy;
        }),
        boxes: (layer.boxes || []).map(function (box) {
          return Object.assign({}, box, { left: move(box.left), right: move(box.right) });
        }),
        lines: (layer.lines || []).map(function (line) {
          return Object.assign({}, line, { x1: move(line.x1), x2: move(line.x2) });
        }),
        labels: (layer.labels || []).map(function (label) {
          return Object.assign({}, label, { x: move(label.x) });
        }),
        polylines: (layer.polylines || []).map(function (poly) {
          return Object.assign({}, poly, {
            points: poly.points.map(function (point) {
              return [move(point[0]), point[1]];
            }),
          });
        }),
      };
    });
  }

  function scriptY(layer, price) {
    return typeof price === "number" ? layer.series.priceToCoordinate(price) : null;
  }

  // Lapis bawah (di belakang candle): latar, isi antar plot, pita antar hline, isi kotak dan polyline.
  function drawScriptBack(held, layer, ctx, size) {
    var stats = { bgcolors: 0, fills: 0, hlines: 0, shapes: 0, boxes: 0, lines: 0, labels: 0, polylines: 0 };
    layer.stats = stats;
    var spacing = held.chart.timeScale().options().barSpacing;
    ctx.save();
    layer.bgcolors.forEach(function (item) {
      var x = xOf(held, item.time);
      if (x === null || x < -spacing || x > size.width + spacing) return;
      ctx.fillStyle = item.color;
      ctx.fillRect(x - spacing / 2, 0, spacing, size.height);
      stats.bgcolors++;
    });
    layer.fills.forEach(function (fill) {
      if (fill.band) {
        var top = scriptY(layer, fill.band[1]);
        var bottom = scriptY(layer, fill.band[0]);
        if (top === null || bottom === null) return;
        ctx.fillStyle = fill.color;
        ctx.fillRect(0, Math.min(top, bottom), size.width, Math.abs(bottom - top));
        stats.fills++;
        return;
      }
      var before = null;
      var drawn = false;
      fill.points.forEach(function (point) {
        if (!point) {
          before = null;
          return;
        }
        var x = xOf(held, point.time);
        var ya = scriptY(layer, point.a);
        var yb = scriptY(layer, point.b);
        var now = x === null || ya === null || yb === null ? null : { x: x, ya: ya, yb: yb };
        if (now && before && now.x >= -spacing && before.x <= size.width + spacing) {
          ctx.fillStyle = point.color;
          ctx.beginPath();
          ctx.moveTo(before.x, before.ya);
          ctx.lineTo(now.x + 0.5, now.ya); // setengah piksel lebih: tanpa celah di antara potongan
          ctx.lineTo(now.x + 0.5, now.yb);
          ctx.lineTo(before.x, before.yb);
          ctx.closePath();
          ctx.fill();
          drawn = true;
        }
        before = now;
      });
      if (drawn) stats.fills++;
    });
    layer.boxes.forEach(function (box) {
      var at = boxGeometry(held, layer, box, size);
      if (!at) return;
      ctx.fillStyle = box.bgcolor;
      ctx.fillRect(at.left, at.top, at.right - at.left, at.bottom - at.top);
    });
    layer.polylines.forEach(function (poly) {
      if (!poly.fill_color) return;
      if (!polyPath(held, layer, poly, ctx, true)) return;
      ctx.fillStyle = poly.fill_color;
      ctx.fill();
    });
    ctx.restore();
  }

  function boxGeometry(held, layer, box, size) {
    var left = xOf(held, box.left);
    var right = xOf(held, box.right);
    var top = scriptY(layer, box.top);
    var bottom = scriptY(layer, box.bottom);
    if (left === null || right === null || top === null || bottom === null) return null;
    if (box.extend === "left" || box.extend === "both") left = 0;
    if (box.extend === "right" || box.extend === "both") right = size.width;
    if (right < 0 || left > size.width) return null;
    return { left: left, right: right, top: Math.min(top, bottom), bottom: Math.max(top, bottom) };
  }

  function polyPath(held, layer, poly, ctx, close) {
    var points = [];
    for (var index = 0; index < poly.points.length; index++) {
      var x = xOf(held, poly.points[index][0]);
      var y = scriptY(layer, poly.points[index][1]);
      if (x === null || y === null) return false;
      points.push([x, y]);
    }
    if (points.length < 2) return false;
    ctx.beginPath();
    ctx.moveTo(points[0][0], points[0][1]);
    if (poly.curved && points.length > 2) {
      for (var at = 1; at < points.length - 1; at++) {
        var midX = (points[at][0] + points[at + 1][0]) / 2;
        var midY = (points[at][1] + points[at + 1][1]) / 2;
        ctx.quadraticCurveTo(points[at][0], points[at][1], midX, midY);
      }
      ctx.lineTo(points[points.length - 1][0], points[points.length - 1][1]);
    } else {
      for (var next = 1; next < points.length; next++) ctx.lineTo(points[next][0], points[next][1]);
    }
    if (close || poly.closed) ctx.closePath();
    return true;
  }

  function drawShape(ctx, style, x, y, px, color) {
    var half = px / 2;
    ctx.fillStyle = color;
    ctx.strokeStyle = color;
    ctx.lineWidth = Math.max(1.5, px / 5);
    ctx.setLineDash([]);
    ctx.beginPath();
    if (style === "triangleup" || style === "triangledown") {
      var up = style === "triangleup" ? -1 : 1;
      ctx.moveTo(x, y + up * half);
      ctx.lineTo(x + half, y - up * half);
      ctx.lineTo(x - half, y - up * half);
      ctx.closePath();
      ctx.fill();
    } else if (style === "arrowup" || style === "arrowdown") {
      var dir = style === "arrowup" ? -1 : 1;
      ctx.moveTo(x, y + dir * half);
      ctx.lineTo(x + half, y);
      ctx.lineTo(x + half / 3, y);
      ctx.lineTo(x + half / 3, y - dir * half);
      ctx.lineTo(x - half / 3, y - dir * half);
      ctx.lineTo(x - half / 3, y);
      ctx.lineTo(x - half, y);
      ctx.closePath();
      ctx.fill();
    } else if (style === "circle") {
      ctx.arc(x, y, half, 0, Math.PI * 2);
      ctx.fill();
    } else if (style === "square") {
      ctx.fillRect(x - half, y - half, px, px);
    } else if (style === "diamond") {
      ctx.moveTo(x, y - half);
      ctx.lineTo(x + half, y);
      ctx.lineTo(x, y + half);
      ctx.lineTo(x - half, y);
      ctx.closePath();
      ctx.fill();
    } else if (style === "cross") {
      ctx.moveTo(x - half, y);
      ctx.lineTo(x + half, y);
      ctx.moveTo(x, y - half);
      ctx.lineTo(x, y + half);
      ctx.stroke();
    } else if (style === "xcross") {
      ctx.moveTo(x - half, y - half);
      ctx.lineTo(x + half, y + half);
      ctx.moveTo(x + half, y - half);
      ctx.lineTo(x - half, y + half);
      ctx.stroke();
    }
  }

  // Kotak tulisan dengan penunjuk ke titik (x, y). style: label_down, label_up, label_left, label_right,
  // label_center, none (tulisan saja).
  function drawTag(ctx, x, y, text, style, fontPx, fill, textColor) {
    var rows = String(text).split("\n");
    ctx.font = fontPx + "px sans-serif";
    var width = 0;
    rows.forEach(function (row) {
      width = Math.max(width, ctx.measureText(row).width);
    });
    var pad = style === "none" ? 0 : Math.max(3, Math.round(fontPx / 3));
    var lineHeight = fontPx + 2;
    var boxW = width + pad * 2;
    var boxH = rows.length * lineHeight + pad * 2 - 2;
    var tip = style === "none" || style === "label_center" ? 0 : Math.max(4, Math.round(fontPx / 2.4));
    var left = x - boxW / 2;
    var top = y - boxH / 2;
    if (style === "label_down") top = y - tip - boxH;
    else if (style === "label_up") top = y + tip;
    else if (style === "label_left") left = x + tip;
    else if (style === "label_right") left = x - tip - boxW;
    if (style !== "none") {
      ctx.fillStyle = fill;
      ctx.setLineDash([]);
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(left, top, boxW, boxH, 3);
      else ctx.rect(left, top, boxW, boxH);
      ctx.fill();
      if (tip) {
        ctx.beginPath();
        ctx.moveTo(x, y);
        if (style === "label_down") {
          ctx.lineTo(x - tip, top + boxH - 0.5);
          ctx.lineTo(x + tip, top + boxH - 0.5);
        } else if (style === "label_up") {
          ctx.lineTo(x - tip, top + 0.5);
          ctx.lineTo(x + tip, top + 0.5);
        } else if (style === "label_left") {
          ctx.lineTo(left + 0.5, y - tip);
          ctx.lineTo(left + 0.5, y + tip);
        } else {
          ctx.lineTo(left + boxW - 0.5, y - tip);
          ctx.lineTo(left + boxW - 0.5, y + tip);
        }
        ctx.closePath();
        ctx.fill();
      }
    }
    ctx.fillStyle = textColor;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    rows.forEach(function (row, index) {
      ctx.fillText(row, left + boxW / 2, top + pad + lineHeight * index + lineHeight / 2 - 1);
    });
  }

  // Lapis atas (di depan candle): garis mendatar, garis tepi kotak dan tulisannya, garis, polyline, tanda, label.
  function drawScriptFront(held, layer, ctx, size) {
    var stats = layer.stats;
    var spacing = held.chart.timeScale().options().barSpacing;
    ctx.save();
    layer.hlines.forEach(function (line) {
      var y = scriptY(layer, line.price);
      if (y === null || y < 0 || y > size.height) return;
      ctx.strokeStyle = line.color;
      ctx.lineWidth = line.width;
      setDash(ctx, line.style, line.width);
      ctx.beginPath();
      ctx.moveTo(0, Math.round(y) + 0.5);
      ctx.lineTo(size.width, Math.round(y) + 0.5);
      ctx.stroke();
      if (line.title) {
        ctx.font = "10px sans-serif";
        ctx.fillStyle = line.color;
        ctx.textAlign = "right";
        ctx.textBaseline = "bottom";
        ctx.fillText(line.title, size.width - 6, y - 2);
      }
      stats.hlines++;
    });
    layer.boxes.forEach(function (box) {
      var at = boxGeometry(held, layer, box, size);
      if (!at) return;
      ctx.strokeStyle = box.border_color;
      ctx.lineWidth = box.border_width;
      setDash(ctx, box.border_style, box.border_width);
      ctx.strokeRect(at.left, at.top, at.right - at.left, at.bottom - at.top);
      if (box.text) {
        var fontPx = TEXT_PX[box.text_size] || 12;
        ctx.font = fontPx + "px sans-serif";
        ctx.fillStyle = box.text_color;
        ctx.textAlign = box.text_halign;
        ctx.textBaseline = box.text_valign === "center" ? "middle" : box.text_valign;
        var tx = box.text_halign === "left" ? at.left + 4 : box.text_halign === "right" ? at.right - 4 : (at.left + at.right) / 2;
        var ty = box.text_valign === "top" ? at.top + 3 : box.text_valign === "bottom" ? at.bottom - 3 : (at.top + at.bottom) / 2;
        ctx.save();
        ctx.beginPath();
        ctx.rect(at.left, at.top, at.right - at.left, at.bottom - at.top);
        ctx.clip();
        ctx.fillText(box.text, tx, ty);
        ctx.restore();
      }
      stats.boxes++;
    });
    layer.lines.forEach(function (line) {
      var x1 = xOf(held, line.x1);
      var x2 = xOf(held, line.x2);
      var y1 = scriptY(layer, line.y1);
      var y2 = scriptY(layer, line.y2);
      if (x1 === null || x2 === null || y1 === null || y2 === null) return;
      if (x2 < x1) {
        var swapX = x1;
        var swapY = y1;
        x1 = x2;
        y1 = y2;
        x2 = swapX;
        y2 = swapY;
      }
      var slope = x2 === x1 ? 0 : (y2 - y1) / (x2 - x1);
      if ((line.extend === "left" || line.extend === "both") && x2 !== x1) {
        y1 = y1 - slope * x1;
        x1 = 0;
      }
      if ((line.extend === "right" || line.extend === "both") && x2 !== x1) {
        y2 = y2 + slope * (size.width - x2);
        x2 = size.width;
      }
      if (x2 < 0 || x1 > size.width) return;
      ctx.strokeStyle = line.color;
      ctx.lineWidth = line.width;
      setDash(ctx, line.style, line.width);
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
      stats.lines++;
    });
    layer.polylines.forEach(function (poly) {
      if (!polyPath(held, layer, poly, ctx, false)) return;
      ctx.strokeStyle = poly.line_color;
      ctx.lineWidth = poly.line_width;
      ctx.lineJoin = "round";
      setDash(ctx, poly.line_style, poly.line_width);
      ctx.stroke();
      stats.polylines++;
    });
    var stacked = { abovebar: 0, belowbar: 0, top: 0, bottom: 0 };
    layer.shapes.forEach(function (shape) {
      var px = SHAPE_PX[shape.size] || 7;
      var tagged = shape.style === "labelup" || shape.style === "labeldown";
      var step = (stacked[shape.location] || 0) * (px + 5);
      if (stacked[shape.location] !== undefined) stacked[shape.location]++;
      shape.points.forEach(function (point) {
        var x = xOf(held, point.time);
        if (x === null || x < -spacing || x > size.width + spacing) return;
        var bar = held.byTime[point.time];
        var y = null;
        var above = true; // tulisan ditaruh di sisi yang menjauhi candle
        if (shape.location === "abovebar") y = bar ? held.candle.priceToCoordinate(bar.high) - 5 - px / 2 - step : null;
        else if (shape.location === "belowbar") {
          y = bar ? held.candle.priceToCoordinate(bar.low) + 5 + px / 2 + step : null;
          above = false;
        } else if (shape.location === "top") {
          y = 6 + px / 2 + step;
          above = false;
        } else if (shape.location === "bottom") y = size.height - 6 - px / 2 - step;
        else y = scriptY(layer, point.price);
        if (y === null || isNaN(y)) return;
        if (tagged) {
          drawTag(ctx, x, y, shape.text || " ", shape.style === "labelup" ? "label_up" : "label_down", TEXT_PX[shape.size] || 10, point.color, shape.textcolor);
        } else {
          drawShape(ctx, shape.style, x, y, px, point.color);
          if (shape.text) {
            ctx.font = (TEXT_PX[shape.size] || 10) + "px sans-serif";
            ctx.fillStyle = shape.textcolor;
            ctx.textAlign = "center";
            ctx.textBaseline = above ? "bottom" : "top";
            ctx.fillText(shape.text, x, above ? y - px / 2 - 2 : y + px / 2 + 2);
          }
        }
        stats.shapes++;
      });
    });
    layer.labels.forEach(function (label) {
      var x = xOf(held, label.x);
      if (x === null || x < -200 || x > size.width + 200) return;
      var y;
      var style = label.style;
      if (label.yloc === "price") y = scriptY(layer, label.y);
      else {
        var bar = held.byTime[label.x];
        if (!bar) return;
        y = held.candle.priceToCoordinate(label.yloc === "abovebar" ? bar.high : bar.low);
        if (y !== null) y += label.yloc === "abovebar" ? -4 : 4;
      }
      if (y === null || isNaN(y)) return;
      drawTag(ctx, x, y, label.text, style, TEXT_PX[label.size] || 12, label.color, label.textcolor);
      stats.labels++;
    });
    ctx.restore();
  }

  function scriptPrimitive(held, layer) {
    var views = layered(held, [
      [
        function (state, ctx, size) {
          drawScriptBack(state, layer, ctx, size);
        },
        "bottom",
      ],
      [
        function (state, ctx, size) {
          drawScriptFront(state, layer, ctx, size);
        },
        "top",
      ],
    ]);
    return {
      updateAllViews: function () {},
      paneViews: function () {
        return views;
      },
    };
  }

  // Pasang tiap lapis gambar ke seri panelnya: candle untuk panel harga, plot pertama skrip untuk panel sendiri.
  function attachDrawings(held, payload) {
    held.drawings = [];
    toDrawings(payload).forEach(function (layer) {
      layer.series = layer.pane ? held.overlaySeries[layer.anchor] : held.candle;
      if (!layer.series) return;
      layer.series.attachPrimitive(scriptPrimitive(held, layer));
      held.drawings.push(layer);
    });
  }

  // ---------------------------------------------------------------- Profil rentang (chart simulasi)
  function redrawRanges(held) {
    if (held.redrawRanges) held.redrawRanges();
    if (held.redraw) held.redraw();
  }

  function rangeEdges(held, from, to) {
    var scale = held.chart.timeScale();
    var spacing = scale.options().barSpacing;
    var first = scale.timeToCoordinate(from);
    var last = scale.timeToCoordinate(to);
    if (first === null || last === null) return null;
    return { left: first - spacing / 2, right: last + spacing / 2 };
  }

  // Rentang yang sedang diseret, sebagai waktu candle. null bila tidak ada yang diseret.
  function dragSpan(held) {
    var drag = held.drag;
    if (!drag || !held.candles.length) return null;
    var low = Math.min(drag.a, drag.b);
    var high = Math.max(drag.a, drag.b);
    // Slot kosong antar session bukan candle: ujung rentang digeser ke candle asli terdekat di dalam rentang.
    while (low < high && held.candles[low].gap) low++;
    while (high > low && held.candles[high].gap) high--;
    if (held.candles[low].gap) low = high = realIndex(held, low);
    return { id: drag.id, from: held.candles[low].time, to: held.candles[high].time, low: low, high: high };
  }

  function drawRangeFill(held, ctx, size) {
    var live = dragSpan(held);
    ctx.save();
    held.ranges.forEach(function (range) {
      if (range.fixed) return; // profil session: tanpa latar, hanya garis batas (lihat drawRangeFrames)
      if (live && live.id === range.id) return; // sedang diseret: digambar sebagai pratinjau di bawah
      // Sesudah ditaruh, rentang TANPA latar supaya candle dan panel lain tidak tertutup. Latar tipis hanya
      // muncul saat kursor ada di pegangannya (tepi atau batang judul), sebagai tanda rentang mana yang kena.
      if (held.rangeHot !== range.id) return;
      var at = rangeEdges(held, range.from, range.to);
      if (!at) return;
      ctx.fillStyle = "rgba(" + RANGE_RGB + ",0.05)";
      ctx.fillRect(at.left, 0, at.right - at.left, size.height);
    });
    if (live) {
      var edge = rangeEdges(held, live.from, live.to);
      if (edge) {
        ctx.fillStyle = "rgba(" + RANGE_RGB + ",0.14)";
        ctx.fillRect(edge.left, 0, edge.right - edge.left, size.height);
      }
    }
    ctx.restore();
  }

  function rangeFrame(ctx, size, at, title, dashed) {
    ctx.strokeStyle = "rgba(" + RANGE_RGB + ",0.9)";
    ctx.lineWidth = 1;
    ctx.setLineDash(dashed ? [4, 3] : []);
    [at.left, at.right].forEach(function (x) {
      ctx.beginPath();
      ctx.moveTo(Math.round(x) + 0.5, 0);
      ctx.lineTo(Math.round(x) + 0.5, size.height);
      ctx.stroke();
    });
    ctx.setLineDash([]);
    // Pegangan di tengah tiap tepi (seret untuk mengubah rentang).
    ctx.fillStyle = "rgb(" + RANGE_RGB + ")";
    [at.left, at.right].forEach(function (x) {
      ctx.fillRect(Math.round(x) - 2, size.height / 2 - 12, 5, 24);
    });
    // Batang judul di dasar panel harga (seret untuk memindah).
    var top = size.height - RANGE_BAR;
    ctx.fillStyle = "rgba(" + RANGE_RGB + ",0.55)";
    ctx.fillRect(at.left, top, at.right - at.left, RANGE_BAR);
    if (at.right - at.left > 60) {
      ctx.save();
      ctx.beginPath();
      ctx.rect(at.left, top, at.right - at.left, RANGE_BAR);
      ctx.clip();
      ctx.fillStyle = "#ffffff";
      ctx.font = "10px sans-serif";
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(title, Math.max(at.left, 0) + 6, top + RANGE_BAR / 2 + 0.5);
      ctx.restore();
    }
  }

  // Batas atas dan bawah profil sebuah rentang di layar (piksel), dijepit ke panel harga. null bila profilnya
  // belum ada atau seluruhnya di luar layar; pemanggil lalu memakai tinggi panel penuh.
  function rangeExtent(held, range, height) {
    if (!range.prices || !range.prices.length || !held.candle) return null;
    var top = held.candle.priceToCoordinate(range.prices[range.prices.length - 1]);
    var bottom = held.candle.priceToCoordinate(range.prices[0] - range.row_size);
    if (top === null || bottom === null) return null;
    top = Math.max(top - RANGE_PAD, 0);
    bottom = Math.min(bottom + RANGE_PAD, height - RANGE_BAR);
    if (bottom - top < 24) return null;
    return { top: top, bottom: bottom };
  }

  // Rentang yang sudah ditaruh dan tidak sedang disentuh: hanya dua garis putus-putus setinggi profilnya, pegangan
  // kecil di tengahnya, dan garis tipis di dasar panel (tempat menyeret untuk memindah). Tidak ada latar dan tidak
  // ada batang judul, supaya candle di dalam dan di sekitar rentang tetap terbaca.
  function rangeQuiet(ctx, size, at, extent) {
    ctx.strokeStyle = "rgba(" + RANGE_RGB + ",0.45)";
    ctx.lineWidth = 1;
    ctx.setLineDash([3, 4]);
    [at.left, at.right].forEach(function (x) {
      ctx.beginPath();
      ctx.moveTo(Math.round(x) + 0.5, extent.top);
      ctx.lineTo(Math.round(x) + 0.5, extent.bottom);
      ctx.stroke();
    });
    ctx.setLineDash([]);
    var middle = (extent.top + extent.bottom) / 2;
    ctx.fillStyle = "rgba(" + RANGE_RGB + ",0.85)";
    [at.left, at.right].forEach(function (x) {
      ctx.fillRect(Math.round(x) - 2, middle - 8, 5, 16);
    });
    ctx.fillStyle = "rgba(" + RANGE_RGB + ",0.5)";
    ctx.fillRect(at.left, size.height - RANGE_STRIP, at.right - at.left, RANGE_STRIP);
  }

  function drawRangeFrames(held, ctx, size) {
    var live = dragSpan(held);
    ctx.save();
    held.ranges.forEach(function (range) {
      if (live && live.id === range.id) return;
      var at = rangeEdges(held, range.from, range.to);
      if (!at) return;
      if (range.fixed) {
        // Profil session: tidak bisa diseret, jadi tanpa pegangan dan batang judul. Cukup garis awal session.
        ctx.strokeStyle = "rgba(" + RANGE_RGB + ",0.35)";
        ctx.lineWidth = 1;
        ctx.setLineDash([2, 4]);
        ctx.beginPath();
        ctx.moveTo(Math.round(at.left) + 0.5, 0);
        ctx.lineTo(Math.round(at.left) + 0.5, size.height);
        ctx.stroke();
        ctx.setLineDash([]);
        return;
      }
      var extent = held.rangeHot === range.id ? null : rangeExtent(held, range, size.height);
      if (extent) {
        rangeQuiet(ctx, size, at, extent);
        return;
      }
      // Bingkai penuh: kursor di pegangannya, atau profilnya tidak ada (batang judul memuat sebabnya).
      var why = range.reason ? "  tidak digambar: " + range.reason : "  tidak ada data";
      var title = "Profil rentang" + (range.prices ? "" : range.stale ? "  menghitung..." : why);
      rangeFrame(ctx, size, at, title + "   seret untuk pindah", false);
    });
    if (live) {
      var edge = rangeEdges(held, live.from, live.to);
      if (edge) rangeFrame(ctx, size, edge, live.high - live.low + 1 + " candle   lepas untuk menghitung", true);
    }
    ctx.restore();
  }

  // Footprint session: satu tabel Bear | Bull per baris harga untuk seluruh rentang, tepat di kanan rentang.
  // Gayanya = gaya statis Footprint tab Research: kepekatan mengikuti volume, baris POC kuning, bintang = imbalance.
  function drawSessionPrint(held, ctx, size, range, stats) {
    var print = range.fp_session;
    if (!print || !print.prices || !print.prices.length) return;
    var edge = rangeEdges(held, range.from, range.to);
    if (!edge) return;
    var cell = FP_SESSION_CELL;
    var x = Math.round(edge.right) + 4;
    var show = range.show || {};
    var dynamic = !!show.fp_dynamic;
    var area = gapArea(held, range, held.chart.timeScale().options().barSpacing, size.width);
    var spaced = !!(area && area.fp);
    var pinned = spaced && !!area.front.fp; // ruang awal ditempel di tepi kiri layar: tabel di atas latar gelap
    if (spaced) {
      // Mode berjarak: tabel menempati petaknya di ruang kosong; sel mengikuti lebar petaknya.
      cell = Math.max(Math.min(FP_SESSION_CELL_WIDE, Math.floor(area.fp.width / 2)), 3);
      x = Math.round(area.fp.left + (area.fp.width - cell * 2) / 2);
    }
    if (x > size.width || x + cell * 2 < 0) return;
    var series = held.candle;
    var count = print.prices.length;
    var top = series.priceToCoordinate(print.prices[count - 1]);
    var bottom = series.priceToCoordinate(print.prices[0] - print.row_size);
    if (top === null || bottom === null) return;
    var most = 0;
    var i;
    for (i = 0; i < count; i++) {
      if (print.buy[i] > most) most = print.buy[i];
      if (print.sell[i] > most) most = print.sell[i];
    }
    if (most <= 0) return;
    var buyMark = {};
    var sellMark = {};
    print.buy_marks.forEach(function (index) {
      buyMark[index] = true;
    });
    print.sell_marks.forEach(function (index) {
      sellMark[index] = true;
    });
    var rowHeight = (bottom - top) / count;
    var line = rowHeight >= 4 ? 1 : 0;
    var roomy = cell >= FP_SESSION_TEXT; // sel cukup lebar untuk angka
    var writes = rowHeight >= FP_TEXT_HEIGHT && roomy;
    var font = Math.max(Math.min(Math.floor(rowHeight) - 2, 11), 8);
    if (!spaced || pinned) {
      ctx.fillStyle = "rgba(19,23,34,0.92)"; // latar gelap: tabel tetap terbaca di atas candle sesudah rentang
      ctx.fillRect(x - 2, top - 16, cell * 2 + 4, bottom - top + (writes ? 32 : 56));
    }
    ctx.font = "10px sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "bottom";
    if (cell >= 24) {
      ctx.fillStyle = DOWN;
      ctx.fillText("Bear", x + cell / 2, top - 3);
      ctx.fillStyle = UP;
      ctx.fillText("Bull", x + cell + cell / 2, top - 3);
    }
    for (i = 0; i < count; i++) {
      var y = series.priceToCoordinate(print.prices[i]);
      var yLow = series.priceToCoordinate(print.prices[i] - print.row_size);
      if (y === null || yLow === null) continue;
      var height = Math.max(yLow - y - line, 1);
      var poc = print.prices[i] === print.poc;
      var sell = print.sell[i];
      var buy = print.buy[i];
      if (dynamic) {
        // Gaya dinamis (tab Research): lebar batang mengikuti volume dibanding sel terbesar, Bear tumbuh ke kiri
        // dan Bull ke kanan dari garis tengah; baris POC putih selebar tabel.
        if (poc) {
          ctx.fillStyle = FP_DYNAMIC_POC;
          ctx.fillRect(x, y + line, cell * 2 - 1, height);
        } else {
          var sellWide = sell > 0 ? Math.max((sell / most) * (cell - 1), 1) : 0;
          var buyWide = buy > 0 ? Math.max((buy / most) * (cell - 1), 1) : 0;
          ctx.fillStyle = "rgba(229,57,53," + (0.25 + 0.65 * (sell / most)).toFixed(3) + ")";
          ctx.fillRect(x + cell - 1 - sellWide, y + line, sellWide, height);
          ctx.fillStyle = "rgba(38,166,154," + (0.25 + 0.65 * (buy / most)).toFixed(3) + ")";
          ctx.fillRect(x + cell, y + line, buyWide, height);
        }
      } else {
        ctx.fillStyle = poc ? "rgba(" + POC_RGB + ",0.8)" : "rgba(229,57,53," + (0.15 + 0.85 * (sell / most)).toFixed(3) + ")";
        ctx.fillRect(x, y + line, cell - 1, height);
        ctx.fillStyle = poc ? "rgba(" + POC_RGB + ",0.8)" : "rgba(38,166,154," + (0.15 + 0.85 * (buy / most)).toFixed(3) + ")";
        ctx.fillRect(x + cell, y + line, cell - 1, height);
      }
      if (writes) {
        var middle = y + line + height / 2;
        ctx.textBaseline = "middle";
        ctx.fillStyle = poc ? "#000000" : "#ffffff";
        ctx.font = (sellMark[i] ? "bold " : "") + font + "px sans-serif";
        ctx.fillText(amount(sell) + (sellMark[i] ? " \u2605" : ""), x + cell / 2, middle);
        ctx.font = (buyMark[i] ? "bold " : "") + font + "px sans-serif";
        ctx.fillText(amount(buy) + (buyMark[i] ? " \u2605" : ""), x + cell + cell / 2, middle);
      } else {
        // Baris terlalu tipis untuk angka: imbalance ditandai garis terang di tepi luar sel.
        if (sellMark[i]) {
          ctx.fillStyle = "#ff8a80";
          ctx.fillRect(x, y + line, 2, height);
        }
        if (buyMark[i]) {
          ctx.fillStyle = "#69f0ae";
          ctx.fillRect(x + cell * 2 - 3, y + line, 2, height);
        }
      }
    }
    ctx.font = "10px sans-serif";
    ctx.textBaseline = "top";
    ctx.fillStyle = print.delta >= 0 ? UP : DOWN;
    ctx.fillText("\u0394 " + (print.delta > 0 ? "+" : "") + amount(print.delta), x + cell, bottom + 3);
    if (!roomy && rowHeight >= FP_TEXT_HEIGHT) {
      // Hanya petaknya yang terlalu sempit untuk angka (mode berjarak): yang perlu diubah lebar jarak atau zoom.
      ctx.fillStyle = "rgba(255,255,255,0.6)";
      ctx.font = "9px sans-serif";
      ctx.fillText("perlebar", x + cell, bottom + 17);
      ctx.fillText("jarak", x + cell, bottom + 28);
    } else if (roomy && !writes && print.ticks > 0 && rowHeight > 0) {
      // Baris terlalu tipis untuk angka: sarankan tick per baris yang membuat angkanya muat (cadangan 25%).
      // (Petak sempit dan baris tipis sekaligus: tanpa petunjuk, supaya tidak menimpa bagian di sebelahnya.)
      ctx.fillStyle = "rgba(255,255,255,0.6)";
      ctx.font = "9px sans-serif";
      ctx.fillText("angka muncul bila tick", x + cell, bottom + 17);
      ctx.fillText("session " + niceUp((print.ticks * FP_TEXT_HEIGHT * 1.25) / rowHeight) + " atau lebih", x + cell, bottom + 28);
    }
    stats.session++;
    stats.sessionCell = cell;
    stats.sessionLeft = x;
    stats.sessionDynamic = dynamic;
    stats.sessionRowPx = rowHeight;
    if (writes) stats.sessionText = true;
  }

  // Footprint profil rentang: per candle (segment) dan seluruh rentang (session). Digambar di depan candle.
  function drawRangePrints(held, ctx, size) {
    var scale = held.chart.timeScale();
    var spacing = scale.options().barSpacing;
    var stats = {
      candles: 0,
      cells: 0,
      text: false,
      spacing: spacing,
      rowPx: 0,
      lanes: 0,
      session: 0,
      sessionText: false,
      sessionRowPx: 0,
    };
    held.rangePrinted = stats;
    var live = dragSpan(held);
    var visible = scale.getVisibleLogicalRange();
    held.ranges.forEach(function (range) {
      if (!range.prices || range.empty || (live && live.id === range.id)) return;
      var a = held.index[range.from];
      var b = held.index[range.to];
      if (range.printMap && visible && spacing >= FP_MIN_SPACING && a !== undefined && b !== undefined) {
        var from = Math.max(a, Math.floor(visible.from), 0);
        var to = Math.min(b, Math.ceil(visible.to), held.candles.length - 1);
        for (var index = from; index <= to; index++) {
          var bar = held.candles[index];
          var print = range.printMap[bar.time];
          if (!print) continue;
          var x = scale.timeToCoordinate(bar.time);
          if (x === null || x < -spacing || x > size.width + spacing) continue;
          drawPrint(held, ctx, bar, print, x, spacing, stats, !!(range.show && range.show.fp_dynamic));
        }
      }
      // Sel footprint menutup profil di belakangnya: jalur delta dan volume digambar ulang di depan.
      if (printsShown(range, spacing) && drawRange(held, ctx, size, range, spacing, "lanes")) stats.lanes++;
      if (held.gapBars && drawRange(held, ctx, size, range, spacing, "front")) stats.pinned = (stats.pinned || 0) + 1;
      drawSessionPrint(held, ctx, size, range, stats);
    });
  }

  // Zona imbalance (profil session): kotak pada baris harga yang imbalance, dari blok tempat imbalance terbentuk
  // sampai blok tempat imbalance itu hilang. Hitungannya dari Python (`live_profile.range_zones`).
  function drawRangeZones(held, ctx, size) {
    var spacing = held.chart.timeScale().options().barSpacing;
    var drawn = 0;
    var boxes = [];
    ctx.save();
    held.ranges.forEach(function (range) {
      if (!range.zones || !range.zones.length) return;
      // Mode berjarak: zona berhenti di candle terakhir session, tidak masuk ke ruang kosong tempat profil digambar.
      var spaced = held.gapBars && range.show && range.show.gap ? rangeEdges(held, range.from, range.to) : null;
      range.zones.forEach(function (zone) {
        var left = xOf(held, zone.from);
        var right = xOf(held, zone.to);
        var top = held.candle.priceToCoordinate(zone.price);
        var bottom = held.candle.priceToCoordinate(zone.price - range.zone_size);
        if (left === null || right === null || top === null || bottom === null) return;
        left -= spacing / 2; // xOf = tengah candle; zona mulai di tepi kiri candle tempat blok itu dibuka
        right -= spacing / 2;
        if (spaced) right = Math.min(right, spaced.right);
        if (right < 0 || left > size.width || right - left < 1) return;
        var height = Math.max(bottom - top, 1);
        ctx.fillStyle = ZONE_FILL[zone.side] || ZONE_FILL.bull;
        ctx.fillRect(left, top, right - left, height);
        if (height >= 3) {
          ctx.strokeStyle = ZONE_EDGE[zone.side] || ZONE_EDGE.bull;
          ctx.lineWidth = 1;
          ctx.strokeRect(Math.round(left) + 0.5, Math.round(top) + 0.5, Math.round(right - left) - 1, Math.round(height) - 1);
        }
        drawn++;
        if (boxes.length < 12) boxes.push([Math.round(left), Math.round(right), Math.round(top), Math.round(height)]);
      });
    });
    ctx.restore();
    held.zonesDrawn = drawn;
    held.zoneBoxes = boxes;
  }

  // Garis developing (berundak: satu nilai per candle chart, nilainya saat candle itu ditutup) dan garis median.
  function drawRangeLines(held, ctx, size) {
    var scale = held.chart.timeScale();
    var spacing = scale.options().barSpacing;
    var stats = { dev: 0, points: 0, median: 0 };
    held.linesDrawn = stats;
    var live = dragSpan(held);
    ctx.save();
    held.ranges.forEach(function (range) {
      if (!range.prices || range.empty || (live && live.id === range.id)) return;
      if (range.median !== undefined && range.median !== null) {
        var at = rangeEdges(held, range.from, range.to);
        var level = held.candle.priceToCoordinate(range.median);
        if (at && level !== null && at.right > 0 && at.left < size.width) {
          levelLine(ctx, level, Math.max(at.left, 0), at.right, RANGE_MEDIAN, true, "Median", 104);
          stats.median++;
        }
      }
      var dev = range.dev;
      if (!dev || !dev.times || !dev.times.length) return;
      var half = range.row_size / 2;
      DEV_LINES.forEach(function (spec) {
        var values = dev[spec[0]];
        if (!values) return;
        var offset = spec[3] ? half : 0;
        var open = false;
        var points = 0;
        ctx.beginPath();
        for (var i = 0; i < dev.times.length; i++) {
          var value = values[i];
          var x = value === null || value === undefined ? null : scale.timeToCoordinate(dev.times[i]);
          var y = x === null ? null : held.candle.priceToCoordinate(value - offset);
          if (x === null || y === null || x < -spacing || x > size.width + spacing) {
            open = false;
            continue;
          }
          y = Math.round(y) + 0.5;
          if (open) ctx.lineTo(x - spacing / 2, y);
          else ctx.moveTo(x - spacing / 2, y);
          ctx.lineTo(x + spacing / 2, y);
          open = true;
          points++;
        }
        if (!points) return;
        ctx.strokeStyle = spec[1];
        ctx.lineWidth = spec[2].length ? 1 : 1.5;
        ctx.setLineDash(spec[2]);
        ctx.stroke();
        stats.dev++;
        stats.points += points;
      });
    });
    ctx.restore();
  }

  function rangePrimitive(held) {
    var views = layered(held, [
      [drawRangeFill, "bottom"],
      [drawRangeZones, "bottom"],
      [drawRangePrints, "top"],
      [drawRangeLines, "top"],
      [drawRangeFrames, "top"],
    ]);
    return {
      attached: function (param) {
        held.redrawRanges = param.requestUpdate;
      },
      detached: function () {
        held.redrawRanges = null;
      },
      updateAllViews: function () {},
      paneViews: function () {
        return views;
      },
    };
  }

  // Profil gamma per strike (payload.strikes): potret opsi untuk candle di bawah kursor, atau candle terakhir di
  // layar yang punya potret. Batang mendatar di harga strike, dari satu sumbu tegak di sisi kanan panel harga:
  // positif (hijau) ke kanan, negatif (merah) ke kiri. Angka dalam juta USDT per gerak harga 1%.
  function toStrikes(payload) {
    var raw = payload.strikes;
    if (!raw || !raw.snaps || !raw.snaps.length) return null;
    var at = {};
    (raw.at || []).forEach(function (pair) {
      at[shift(pair[0], payload)] = pair[1];
    });
    var low = Infinity;
    var high = -Infinity;
    raw.snaps.forEach(function (snap) {
      if (!snap.strikes.length) return;
      low = Math.min(low, snap.strikes[0]);
      high = Math.max(high, snap.strikes[snap.strikes.length - 1]);
    });
    return {
      group: raw.group,
      width: raw.width || 22,
      split: !!raw.split,
      fit: !!raw.fit && isFinite(low) && high > low,
      low: low,
      high: high,
      snaps: raw.snaps,
      at: at,
    };
  }

  function strikeSnap(held) {
    var data = held.strikes;
    if (!data) return null;
    var time = held.cursorTime;
    if (time !== null && time !== undefined) {
      var slot = data.at[time];
      return slot === undefined ? { snap: null, cursor: true } : { snap: data.snaps[slot], cursor: true };
    }
    var range = held.chart.timeScale().getVisibleLogicalRange();
    if (!range || !held.candles.length) return null;
    var last = Math.min(held.candles.length - 1, Math.floor(range.to));
    var first = Math.max(0, Math.ceil(range.from));
    for (var index = last; index >= first; index--) {
      var found = data.at[held.candles[index].time];
      if (found !== undefined) return { snap: data.snaps[found], cursor: false };
    }
    return { snap: null, cursor: false };
  }

  function strikeNumber(value) {
    var digits = Math.abs(value) >= 100 ? 0 : Math.abs(value) >= 10 ? 1 : 2;
    return value.toLocaleString("id-ID", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  }

  function strikeLayout(held, size) {
    var picked = strikeSnap(held);
    held.strikeShown = null;
    if (!picked) return null;
    var data = held.strikes;
    var half = Math.max(20, (size.width * data.width) / 200);
    var layout = { picked: picked, half: half, axis: size.width - half - STRIKE_PAD, rows: [], peak: 0, thick: 2 };
    var snap = picked.snap;
    if (!snap) return layout;
    var previous = null;
    var gap = Infinity;
    for (var index = 0; index < snap.strikes.length; index++) {
      var y = held.candle.priceToCoordinate(snap.strikes[index]);
      if (y === null || y < 0 || y > size.height) continue;
      var call = snap.call[index];
      var put = snap.put[index];
      layout.rows.push({ strike: snap.strikes[index], y: y, call: call, put: put, net: call - put });
      layout.peak = Math.max(layout.peak, data.split ? Math.max(call, put) : Math.abs(call - put));
      if (previous !== null) gap = Math.min(gap, Math.abs(previous - y));
      previous = y;
    }
    layout.thick = Math.max(1, Math.min(STRIKE_THICK, isFinite(gap) ? Math.floor(gap * 0.7) : STRIKE_THICK));
    held.strikeShown = { time: snap.time, label: snap.label, rows: layout.rows.length, peak: layout.peak, axis: layout.axis };
    return layout;
  }

  function drawStrikeBars(held, ctx, size) {
    var layout = strikeLayout(held, size);
    held.strikeLayout = layout;
    if (!layout || !layout.rows.length || !(layout.peak > 0)) return;
    var split = held.strikes.split;
    var unit = layout.half / layout.peak;
    ctx.save();
    layout.rows.forEach(function (row) {
      var top = Math.round(row.y - layout.thick / 2);
      if (split) {
        ctx.fillStyle = "rgba(" + UP_RGB + "," + STRIKE_FILL + ")";
        ctx.fillRect(layout.axis, top, row.call * unit, layout.thick);
        ctx.fillStyle = "rgba(" + DOWN_RGB + "," + STRIKE_FILL + ")";
        ctx.fillRect(layout.axis - row.put * unit, top, row.put * unit, layout.thick);
      } else if (row.net >= 0) {
        ctx.fillStyle = "rgba(" + UP_RGB + "," + STRIKE_FILL + ")";
        ctx.fillRect(layout.axis, top, row.net * unit, layout.thick);
      } else {
        ctx.fillStyle = "rgba(" + DOWN_RGB + "," + STRIKE_FILL + ")";
        ctx.fillRect(layout.axis + row.net * unit, top, -row.net * unit, layout.thick);
      }
    });
    ctx.restore();
  }

  function drawStrikeLabels(held, ctx, size) {
    var layout = held.strikeLayout;
    if (!layout) return;
    var data = held.strikes;
    var snap = layout.picked.snap;
    var right = size.width - STRIKE_PAD;
    ctx.save();
    ctx.font = "11px sans-serif";
    ctx.textBaseline = "middle";
    ctx.textAlign = "right";
    ctx.fillStyle = TEXT;
    if (!snap) {
      ctx.fillText(
        layout.picked.cursor ? "Gamma per strike: candle ini tidak punya potret opsi" : "Gamma per strike: tidak ada potret di layar",
        right,
        STRIKE_TITLE_Y
      );
      ctx.restore();
      return;
    }
    ctx.fillText("Gamma per strike  " + snap.label + " WITA", right, STRIKE_TITLE_Y);
    var second = layout.rows.length
      ? "batang terpanjang " + strikeNumber(layout.peak) + " jt USDT per 1%"
      : "strike di luar layar harga";
    ctx.fillText(second + (data.split ? "" : "   net semua strike " + strikeNumber(snap.net_all)), right, STRIKE_TITLE_Y + 14);
    if (layout.rows.length) {
      ctx.strokeStyle = RANGE_AXIS;
      ctx.lineWidth = 1;
      ctx.beginPath();
      var low = layout.rows[0].y;
      var high = layout.rows[layout.rows.length - 1].y;
      ctx.moveTo(Math.round(layout.axis) + 0.5, Math.min(low, high) - layout.thick);
      ctx.lineTo(Math.round(layout.axis) + 0.5, Math.max(low, high) + layout.thick);
      ctx.stroke();
      // Angka di batang terpanjang tiap sisi, supaya besarnya terbaca tanpa menebak dari panjang batang.
      var best = { up: null, down: null };
      layout.rows.forEach(function (row) {
        var up = data.split ? row.call : Math.max(row.net, 0);
        var down = data.split ? row.put : Math.max(-row.net, 0);
        if (up > 0 && (!best.up || up > best.up.value)) best.up = { value: up, row: row };
        if (down > 0 && (!best.down || down > best.down.value)) best.down = { value: down, row: row };
      });
      ctx.font = "10px sans-serif";
      if (best.up) {
        ctx.fillStyle = UP;
        ctx.textAlign = "right";
        ctx.fillText(strikeNumber(best.up.row.strike) + "  +" + strikeNumber(best.up.value), right, best.up.row.y - layout.thick / 2 - 6);
      }
      if (best.down) {
        ctx.fillStyle = DOWN;
        ctx.textAlign = "left";
        ctx.fillText(strikeNumber(best.down.row.strike) + "  \u2212" + strikeNumber(best.down.value), layout.axis - layout.half, best.down.row.y - layout.thick / 2 - 6);
      }
    }
    var spotY = held.candle.priceToCoordinate(snap.spot);
    if (spotY !== null && spotY >= 0 && spotY <= size.height) {
      ctx.strokeStyle = VP_LINE;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(layout.axis - layout.half, Math.round(spotY) + 0.5);
      ctx.lineTo(right, Math.round(spotY) + 0.5);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.font = "10px sans-serif";
      ctx.fillStyle = VP_LINE;
      ctx.textAlign = "left";
      ctx.fillText("acuan " + strikeNumber(snap.spot), layout.axis - layout.half, spotY + 8);
    }
    ctx.restore();
  }

  function strikePrimitive(held) {
    var views = layered(held, [
      [drawStrikeBars, "bottom"],
      [drawStrikeLabels, "top"],
    ]);
    return {
      attached: function (param) {
        held.redrawStrikes = param.requestUpdate;
      },
      detached: function () {
        held.redrawStrikes = null;
      },
      // Saklar "Lebarkan skala harga": skala otomatis ikut memuat strike terendah dan tertinggi semua potret di
      // layar (bukan hanya potret di bawah kursor, supaya skala tidak melompat saat kursor digeser).
      autoscaleInfo: function () {
        var data = held.strikes;
        if (!data || !data.fit) return null;
        return { priceRange: { minValue: data.low, maxValue: data.high } };
      },
      updateAllViews: function () {},
      paneViews: function () {
        return views;
      },
    };
  }

  // Candle terdekat ke koordinat x (indeks di held.candles), dijepit ke candle yang ada.
  function barAt(held, x) {
    if (!held.candles.length) return null;
    var logical = held.chart.timeScale().coordinateToLogical(x);
    if (logical === null) return null;
    return realIndex(held, Math.max(0, Math.min(held.candles.length - 1, Math.round(logical))));
  }

  // Nomor candle asli terdekat: slot kosong antar session dipetakan ke candle terakhir session sebelumnya.
  function realIndex(held, index) {
    while (index > 0 && held.candles[index].gap) index--;
    // Slot kosong di depan candle pertama (ruang awal session pertama): candle asli terdekat ada di kanannya.
    while (index < held.candles.length - 1 && held.candles[index].gap) index++;
    return index;
  }

  // Menyeret di panel harga: membuat rentang baru (alat "range" aktif), atau mengubah rentang yang ada (tepi dan
  // batang judulnya). Kejadian mouse ditangkap sebelum sampai ke chart, supaya chart tidak ikut bergeser.
  function installRangeTool(held) {
    var el = held.el;

    function local(event) {
      var box = el.getBoundingClientRect();
      return { x: event.clientX - box.left, y: event.clientY - box.top };
    }

    function paneSize() {
      var panes = held.chart.panes();
      var height = panes.length ? panes[0].getHeight() : el.clientHeight;
      var width = el.clientWidth - held.chart.priceScale("right").width();
      return { width: width, height: height };
    }

    function hit(point) {
      var size = paneSize();
      if (point.x < 0 || point.x > size.width || point.y < 0 || point.y > size.height) return null;
      if (held.tool === "range") return { mode: "new", range: null };
      for (var i = held.ranges.length - 1; i >= 0; i--) {
        var range = held.ranges[i];
        if (range.fixed) continue; // profil session mengikuti hari, tidak bisa diseret
        var at = rangeEdges(held, range.from, range.to);
        if (!at) continue;
        // Tepi hanya bisa dipegang setinggi profilnya (tempat garisnya digambar), supaya menggeser chart di atas
        // atau di bawah profil tidak ikut menyeret rentang. Saat bingkai penuh tampil, seluruh tinggi tepi berlaku.
        var extent = held.rangeHot === range.id ? null : rangeExtent(held, range, size.height);
        var reach = !extent || (point.y >= extent.top && point.y <= extent.bottom);
        if (reach && Math.abs(point.x - at.left) <= RANGE_GRIP) return { mode: "left", range: range };
        if (reach && Math.abs(point.x - at.right) <= RANGE_GRIP) return { mode: "right", range: range };
        if (point.y >= size.height - RANGE_BAR - 2 && point.x > at.left && point.x < at.right) {
          return { mode: "move", range: range };
        }
      }
      return null;
    }

    function swallow(event) {
      event.preventDefault();
      event.stopPropagation();
    }

    function move(event) {
      var drag = held.drag;
      if (!drag) return;
      var at = barAt(held, local(event).x);
      if (at === null) return;
      if (drag.mode === "new") {
        drag.b = at;
      } else if (drag.mode === "left") {
        drag.a = Math.min(at, drag.b0);
      } else if (drag.mode === "right") {
        drag.b = Math.max(at, drag.a0);
      } else {
        var step = at - drag.grab;
        step = Math.max(-drag.a0, Math.min(step, held.candles.length - 1 - drag.b0));
        drag.a = drag.a0 + step;
        drag.b = drag.b0 + step;
      }
      swallow(event);
      redrawRanges(held);
    }

    function up(event) {
      window.removeEventListener("mousemove", move, true);
      window.removeEventListener("mouseup", up, true);
      var drag = held.drag;
      var span = dragSpan(held);
      held.drag = null;
      if (!drag || !span) return;
      swallow(event);
      var fresh = drag.mode === "new";
      if (fresh) {
        held.tool = "";
        tools[held.id] = "";
        el.style.cursor = "";
      }
      var changed = fresh ? span.high > span.low : span.low !== drag.a0 || span.high !== drag.b0;
      if (changed) {
        // Kotak langsung pindah ke tempat baru; profil lamanya dibuang sampai Python mengirim yang baru.
        held.ranges.forEach(function (range) {
          if (range.id !== drag.id) return;
          range.from = span.from;
          range.to = span.to;
          range.prices = null;
          range.stale = true;
        });
        if (fresh) held.ranges.push({ id: "baru", from: span.from, to: span.to, prices: null, stale: true });
        pending[held.id] = { id: drag.id, from: span.from - held.tzOffset, to: span.to - held.tzOffset };
      } else if (fresh) {
        pending[held.id] = { cancel: true }; // klik tanpa menyeret: alat dimatikan lagi
      }
      redrawRanges(held);
      if (changed || fresh) {
        var button = document.getElementById(held.id + "-range-event");
        if (button) button.click();
      }
    }

    function down(event) {
      if (event.button !== 0 || charts[held.id] !== held) return;
      var point = local(event);
      var found = hit(point);
      if (!found) return;
      var at = barAt(held, point.x);
      if (at === null) return;
      if (found.mode === "new") {
        held.drag = { mode: "new", id: null, a: at, b: at, a0: at, b0: at, grab: at };
      } else {
        var a = held.index[found.range.from];
        var b = held.index[found.range.to];
        if (a === undefined || b === undefined) return;
        held.drag = { mode: found.mode, id: found.range.id, a: a, b: b, a0: a, b0: b, grab: at };
      }
      swallow(event);
      window.addEventListener("mousemove", move, true);
      window.addEventListener("mouseup", up, true);
      redrawRanges(held);
    }

    function hover(event) {
      if (held.drag || charts[held.id] !== held) return;
      var found = hit(local(event));
      var cursor = !found ? "" : found.mode === "new" ? "crosshair" : found.mode === "move" ? "grab" : "ew-resize";
      if (el.style.cursor !== cursor) el.style.cursor = cursor;
      held.hoverMode = found ? found.mode : "";
      var hot = found && found.range ? found.range.id : null;
      if (held.rangeHot !== hot) {
        held.rangeHot = hot;
        redrawRanges(held);
      }
    }

    function leave() {
      if (held.drag || !held.rangeHot) return;
      held.rangeHot = null;
      redrawRanges(held);
    }

    el.addEventListener("mousedown", down, true);
    el.addEventListener("mousemove", hover, true);
    el.addEventListener("mouseleave", leave);
    held.removeTool = function () {
      el.removeEventListener("mousedown", down, true);
      el.removeEventListener("mousemove", hover, true);
      el.removeEventListener("mouseleave", leave);
      window.removeEventListener("mousemove", move, true);
      window.removeEventListener("mouseup", up, true);
      el.style.cursor = "";
    };
  }

  function setTool(id, name) {
    tools[id] = name || "";
    var held = charts[id];
    if (!held) return "need_full";
    held.tool = tools[id];
    held.el.style.cursor = held.tool === "range" ? "crosshair" : "";
    return "ok";
  }

  // Rentang yang baru selesai ditarik, sebagai teks JSON (waktu UTC dalam detik). "" bila tidak ada.
  function takeRange(id) {
    var value = pending[id];
    delete pending[id];
    return value ? JSON.stringify(value) : "";
  }

  function setRanges(id, payload) {
    var held = charts[id];
    var el = document.getElementById(id);
    if (!held || !el || held.el !== el) return "need_full";
    held.ranges = toRanges(payload);
    redrawRanges(held);
    return "ok";
  }

  // ---------------------------------------------------------------- Footprint per candle (kanvas)
  // `dynamic`: gaya dinamis tab Research (lebar batang mengikuti volume, baris POC putih). Bawaan statis.
  function drawPrint(held, ctx, bar, print, x, spacing, stats, dynamic) {
    var series = held.candle;
    var count = print.prices.length;
    var half = spacing / 2 - 1;
    var gap = spacing >= 60 ? 5 : 3; // celah tengah untuk candle tipis
    var cell = half - gap;
    if (cell < 2 || !count) return;
    var top = series.priceToCoordinate(print.prices[count - 1]);
    var bottom = series.priceToCoordinate(print.prices[0] - print.row_size);
    if (top === null || bottom === null) return;
    var i;
    var most = 0;
    for (i = 0; i < count; i++) {
      if (print.buy[i] > most) most = print.buy[i];
      if (print.sell[i] > most) most = print.sell[i];
    }
    if (most <= 0) return;
    var high = series.priceToCoordinate(bar.high);
    var low = series.priceToCoordinate(bar.low);
    // Tutup candle bawaan pustaka di kolom ini; candle tipis digambar ulang di celah tengah.
    var coverTop = Math.min(top, high === null ? top : high) - 1;
    var coverBottom = Math.max(bottom, low === null ? bottom : low) + 1;
    ctx.fillStyle = BG;
    ctx.fillRect(x - half, coverTop, half * 2, coverBottom - coverTop);

    var buyMark = {};
    var sellMark = {};
    print.buy_marks.forEach(function (index) {
      buyMark[index] = true;
    });
    print.sell_marks.forEach(function (index) {
      sellMark[index] = true;
    });
    var rowHeight = (bottom - top) / count;
    var line = rowHeight >= 4 ? 1 : 0;
    var writes = cell >= FP_TEXT_WIDTH && rowHeight >= FP_TEXT_HEIGHT;
    var font = Math.max(Math.min(Math.floor(rowHeight) - 2, 11), 8);
    for (i = 0; i < count; i++) {
      var y = series.priceToCoordinate(print.prices[i]);
      var yLow = series.priceToCoordinate(print.prices[i] - print.row_size);
      if (y === null || yLow === null) continue;
      var height = Math.max(yLow - y - line, 1);
      var sell = print.sell[i];
      var buy = print.buy[i];
      var pocRow = print.prices[i] === print.poc;
      if (dynamic && pocRow) {
        ctx.fillStyle = FP_DYNAMIC_POC;
        ctx.fillRect(x - half, y + line, cell, height);
        ctx.fillRect(x + gap, y + line, cell, height);
      } else if (dynamic) {
        // Lebar batang = besar volume dibanding sel terbesar di candle ini; Bear ke kiri, Bull ke kanan.
        var sellWide = sell > 0 ? Math.max((sell / most) * cell, 1) : 0;
        var buyWide = buy > 0 ? Math.max((buy / most) * cell, 1) : 0;
        ctx.fillStyle = "rgba(" + DOWN_RGB + "," + (0.25 + 0.65 * (sell / most)).toFixed(3) + ")";
        ctx.fillRect(x - gap - sellWide, y + line, sellWide, height);
        ctx.fillStyle = "rgba(" + UP_RGB + "," + (0.25 + 0.65 * (buy / most)).toFixed(3) + ")";
        ctx.fillRect(x + gap, y + line, buyWide, height);
      } else {
        // Kepekatan = besar volume dibanding sel terbesar di candle ini.
        ctx.fillStyle = "rgba(" + DOWN_RGB + "," + (0.1 + 0.8 * (sell / most)).toFixed(3) + ")";
        ctx.fillRect(x - half, y + line, cell, height);
        ctx.fillStyle = "rgba(" + UP_RGB + "," + (0.1 + 0.8 * (buy / most)).toFixed(3) + ")";
        ctx.fillRect(x + gap, y + line, cell, height);
      }
      // Imbalance diagonal: garis terang di tepi luar sel.
      if (sellMark[i]) {
        ctx.fillStyle = "#ff8a80";
        ctx.fillRect(x - half, y + line, 2, height);
      }
      if (buyMark[i]) {
        ctx.fillStyle = "#69f0ae";
        ctx.fillRect(x + half - 2, y + line, 2, height);
      }
      if (pocRow && !dynamic) {
        ctx.strokeStyle = "rgba(" + POC_RGB + ",0.9)";
        ctx.lineWidth = 1;
        ctx.strokeRect(x - half + 0.5, y + line + 0.5, half * 2 - 1, Math.max(height - 1, 1));
      }
      if (writes) {
        var middle = y + line + height / 2;
        ctx.textBaseline = "middle";
        ctx.fillStyle = dynamic && pocRow ? "#000000" : "#ffffff";
        ctx.font = (sellMark[i] ? "bold " : "") + font + "px sans-serif";
        ctx.textAlign = "right";
        ctx.fillText(amount(sell), x - gap - 3, middle);
        ctx.font = (buyMark[i] ? "bold " : "") + font + "px sans-serif";
        ctx.textAlign = "left";
        ctx.fillText(amount(buy), x + gap + 3, middle);
      }
      stats.cells += 2;
    }
    // Candle tipis di celah tengah.
    var open = series.priceToCoordinate(bar.open);
    var close = series.priceToCoordinate(bar.close);
    if (high !== null && low !== null && open !== null && close !== null) {
      ctx.fillStyle = bar.close >= bar.open ? UP : DOWN;
      ctx.fillRect(Math.round(x) - 0.5, high, 1, Math.max(low - high, 1));
      ctx.fillRect(x - gap + 1, Math.min(open, close), gap * 2 - 2, Math.max(Math.abs(close - open), 1));
    }
    if (spacing >= FP_DELTA_SPACING) {
      ctx.font = "10px sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      var label = "\u0394 " + (print.delta > 0 ? "+" : "") + amount(print.delta);
      // Latar gelap di belakang label supaya tetap terbaca di atas profil harian.
      ctx.fillStyle = "rgba(19,23,34,0.85)";
      ctx.fillRect(x - half, coverBottom, half * 2, 14);
      ctx.fillStyle = print.delta >= 0 ? UP : DOWN;
      ctx.fillText(label, x, coverBottom + 2);
      if (print.partial) {
        ctx.fillStyle = "rgba(255,255,255,0.6)";
        ctx.textBaseline = "bottom";
        ctx.fillText("sebagian", x, coverTop - 2);
      }
    }
    stats.candles++;
    stats.rowPx = rowHeight;
    stats.dynamic = !!dynamic;
    if (writes) stats.text = true;
  }

  function drawFootprints(held, ctx, size) {
    var stats = { candles: 0, cells: 0, text: false, spacing: 0, rowPx: 0 };
    held.printed = stats;
    if (!held.options.footprint) return;
    var scale = held.chart.timeScale();
    var spacing = scale.options().barSpacing;
    stats.spacing = spacing;
    var range = scale.getVisibleLogicalRange();
    if (!range || spacing < FP_MIN_SPACING) return;
    var from = Math.max(Math.floor(range.from), 0);
    var to = Math.min(Math.ceil(range.to), held.candles.length - 1);
    for (var index = from; index <= to; index++) {
      var bar = held.candles[index];
      var print = held.footprints[bar.time];
      if (!print) continue;
      var x = scale.timeToCoordinate(bar.time);
      if (x === null || x < -spacing || x > size.width + spacing) continue;
      drawPrint(held, ctx, bar, print, x, spacing, stats, !!held.options.footprint_dynamic);
    }
  }

  function footprintPrimitive(held) {
    var renderer = {
      draw: function (target) {
        target.useMediaCoordinateSpace(function (scope) {
          drawFootprints(held, scope.context, scope.mediaSize);
        });
      },
    };
    var view = {
      zOrder: function () {
        return "top"; // di depan candle
      },
      renderer: function () {
        return renderer;
      },
    };
    return {
      attached: function (param) {
        held.redrawPrints = param.requestUpdate;
      },
      detached: function () {
        held.redrawPrints = null;
      },
      updateAllViews: function () {},
      paneViews: function () {
        return [view];
      },
    };
  }

  // Footprint dari kiriman Python -> peta waktu candle (sudah digeser ke WITA) -> footprint.
  function addFootprints(held, rows, payload) {
    (rows || []).forEach(function (row) {
      held.footprints[shift(row.time, payload)] = row;
    });
  }

  function pruneFootprints(held) {
    Object.keys(held.footprints).forEach(function (time) {
      if (!held.byTime[time]) delete held.footprints[time];
    });
  }

  // Profil rentang dari kiriman Python; footprint per candle dijadikan peta waktu candle (WITA) -> footprint.
  function toRanges(payload) {
    return toProfiles(payload, "ranges").map(function (range) {
      if (range.prints && range.prints.length) {
        range.printMap = {};
        range.prints.forEach(function (print) {
          range.printMap[shift(print.time, payload)] = print;
        });
      }
      if (range.dev && range.dev.times) {
        var dev = {};
        Object.keys(range.dev).forEach(function (name) {
          dev[name] = range.dev[name];
        });
        dev.times = range.dev.times.map(function (time) {
          return shift(time, payload);
        });
        range.dev = dev;
      }
      if (range.zones) {
        range.zones = range.zones.map(function (zone) {
          return { side: zone.side, price: zone.price, from: shift(zone.from, payload), to: shift(zone.to, payload) };
        });
      }
      return range;
    });
  }

  function toProfiles(payload, name) {
    return (payload[name || "profiles"] || []).map(function (day) {
      var copy = {};
      Object.keys(day).forEach(function (name) {
        copy[name] = day[name];
      });
      copy.from = shift(day.from, payload);
      copy.to = shift(day.to, payload);
      return copy;
    });
  }

  function build(id, el, payload) {
    var L = lib();
    var options = payload.options || {};
    var wheel = !!options.wheel;
    var chart = L.createChart(el, {
      autoSize: true,
      layout: {
        background: { type: "solid", color: "#131722" },
        textColor: TEXT,
        fontSize: 11,
        attributionLogo: true,
        panes: { separatorColor: "rgba(255,255,255,0.15)", enableResize: true },
      },
      grid: { vertLines: { color: GRID }, horzLines: { color: GRID } },
      crosshair: { mode: L.CrosshairMode.Normal },
      rightPriceScale: { borderColor: "rgba(255,255,255,0.15)" },
      timeScale: {
        borderColor: "rgba(255,255,255,0.15)",
        timeVisible: true,
        secondsVisible: false,
        // Ruang kosong di kanan: tempat profil session terakhir di mode berjarak. Dipakai juga oleh tombol
        // "Tampilkan semua" dan "Ke candle terakhir", jadi profilnya tidak terpotong sesudah tombol itu ditekan.
        rightOffset: rightRoom(gapCount(options.session_gap) ? gapZone(options, "end") : 0),
        shiftVisibleRangeOnNewBar: true,
        tickMarkFormatter: gapTick, // slot kosong antar session tidak diberi label waktu
      },
      // Roda mouse: zoom sumbu waktu seperti TradingView bila saklarnya menyala. Mati: halaman tetap bisa
      // digulir saat kursor di atas chart.
      handleScroll: { mouseWheel: wheel, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
      handleScale: { mouseWheel: wheel, pinch: true, axisPressedMouseMove: true, axisDoubleClickReset: true },
    });
    var candle = chart.addSeries(L.CandlestickSeries, {
      upColor: UP,
      downColor: DOWN,
      borderVisible: false,
      wickUpColor: UP,
      wickDownColor: DOWN,
      priceLineVisible: true,
      lastValueVisible: true,
    });
    var held = {
      id: id,
      el: el,
      chart: chart,
      candle: candle,
      volume: null,
      equity: null,
      delta: null,
      profiles: [],
      ranges: [],
      trades: [],
      overlays: [],
      overlaySeries: {}, // id garis indikator -> serinya (tempat gambar skrip berpanel sendiri menempel)
      drawings: [],
      opens: [],
      opensDrawn: [],
      redrawOpens: null,
      focus: null,
      tool: tools[id] || "",
      drag: null,
      tzOffset: payload.tz_offset_seconds || 0,
      redrawTrades: null,
      redrawRanges: null,
      tradesDrawn: { boxes: 0, labels: 0 },
      footprints: {},
      chartSeconds: payload.chart_seconds || 60,
      countdown: !!payload.countdown,
      countdownShown: "",
      countdownTimer: null,
      redraw: null,
      redrawPrints: null,
      redrawBox: null,
      position: null,
      boxDrawn: { areas: 0, labels: [], left: null, right: null },
      drawn: { days: 0, rows: 0 },
      printed: { candles: 0, cells: 0, text: false, spacing: 0, rowPx: 0 },
      markers: L.createSeriesMarkers(candle, []),
      lines: [],
      candles: [],
      byTime: {},
      key: payload.key,
      viewKey: payload.view_key,
      options: options,
      gapBars: gapCount(options.session_gap), // lebar tiap bagian profil di mode berjarak (0 = profil menyatu)
      gapStart: gapCount(options.session_gap) ? gapZone(options, "start") : 0, // slot kosong sebelum tiap session
      gapEnd: gapCount(options.session_gap) ? gapZone(options, "end") : 0, // slot kosong sesudah tiap session
    };
    if (options.volume) {
      held.volume = chart.addSeries(L.HistogramSeries, {
        priceFormat: { type: "volume" },
        priceScaleId: "volume",
        priceLineVisible: false,
        lastValueVisible: false,
      });
      chart.priceScale("volume").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
      candle.priceScale().applyOptions({ scaleMargins: { top: 0.08, bottom: 0.22 } });
    }
    if (options.equity) {
      held.equity = chart.addSeries(
        L.LineSeries,
        { color: "#4c9aff", lineWidth: 2, priceLineVisible: false, title: "Ekuitas" },
        1
      );
    }
    if (options.delta) {
      held.delta = chart.addSeries(
        L.HistogramSeries,
        { priceFormat: { type: "volume" }, priceLineVisible: false, lastValueVisible: true, title: "Delta" },
        options.equity ? 2 : 1
      );
    }
    (payload.overlays || []).forEach(function (line) {
      // Gaya plot (kit indikator): line, stepline, circles -> seri garis; histogram, columns -> batang; area.
      var style = line.style || "line";
      var common = {
        priceLineVisible: false,
        lastValueVisible: !!line.pane, // di panel harga label nilai terakhir menumpuk di sumbu; cukup di keterangan
        crosshairMarkerVisible: false,
        title: line.title || "",
      };
      var kind = L.LineSeries;
      if (style === "candle") {
        // Candle di panel sendiri (CVD): warna sama dengan candle harga, tanpa garis harga terakhir.
        kind = L.CandlestickSeries;
        common.upColor = UP;
        common.downColor = DOWN;
        common.borderVisible = false;
        common.wickUpColor = UP;
        common.wickDownColor = DOWN;
        common.priceFormat = { type: "volume" };
      } else if (style === "histogram" || style === "columns") {
        kind = L.HistogramSeries;
        common.color = line.color;
        common.base = line.base || 0;
      } else if (style === "area") {
        kind = L.AreaSeries;
        common.lineColor = line.color;
        common.topColor = fade(line.color, 0.35);
        common.bottomColor = fade(line.color, 0.03);
        common.lineWidth = line.width || 2;
      } else {
        common.color = line.color;
        common.lineWidth = line.width || 2;
        common.lineStyle = line.line_style === "dotted" ? 1 : line.line_style === "dashed" || line.dashed ? 2 : 0;
        common.lineType = style === "stepline" ? 1 : 0;
        if (style === "circles") {
          common.lineVisible = false;
          common.pointMarkersVisible = true;
          common.pointMarkersRadius = (line.width || 2) + 1;
        }
      }
      var series = chart.addSeries(kind, common, line.pane || 0);
      held.overlaySeries[line.id] = series;
      (line.levels || []).forEach(function (level) {
        series.createPriceLine({
          price: level.price,
          color: "rgba(255,255,255,0.35)",
          lineWidth: 1,
          lineStyle: 2,
          axisLabelVisible: false,
          title: level.title || "",
        });
      });
      var values = {};
      var rows = (line.data || []).map(function (point) {
        var row = overlayRow(point, payload, style);
        if (row.value !== undefined) values[row.time] = row.value;
        return row;
      });
      series.setData(rows);
      held.overlays.push({
        id: line.id,
        group: line.group,
        name: line.name || "",
        pane: line.pane || 0,
        values: values,
        style: style,
        last: rows.length ? rows[rows.length - 1].time : null, // titik terakhir; kiriman ekor hanya boleh sesudahnya
      });
    });
    var panes = chart.panes();
    // Tiga panel atau kurang: pembagian lama (halaman Execution). Lebih banyak (chart simulasi): dibagi rata.
    var share = panes.length > 3 ? 0.5 / (panes.length - 1) : panes.length > 2 ? 0.18 : 0.24;
    // Tinggi diatur lewat perbandingan (stretch factor), bukan setHeight berurutan: setHeight pada panel kedua
    // ikut menggeser panel pertama, sehingga dengan dua panel bawah salah satunya tinggal segaris tipis.
    if (panes.length > 1) {
      panes[0].setStretchFactor(1 - share * (panes.length - 1));
      for (var index = 1; index < panes.length; index++) panes[index].setStretchFactor(share);
    }
    if (options.vp || options.tpo || options.ranges) candle.attachPrimitive(profilePrimitive(held));
    if (options.trades) candle.attachPrimitive(tradesPrimitive(held));
    if (options.ranges) {
      candle.attachPrimitive(rangePrimitive(held));
      installRangeTool(held);
    }
    if (payload.strikes) candle.attachPrimitive(strikePrimitive(held));
    candle.attachPrimitive(opensPrimitive(held)); // garis open session: di atas profil, di bawah area posisi
    attachDrawings(held, payload); // gambar skrip indikator: di atas profil, di bawah area posisi
    candle.attachPrimitive(positionPrimitive(held)); // sesudah profil: area posisi di atas Volume Profile
    if (options.footprint) candle.attachPrimitive(footprintPrimitive(held));
    candle.attachPrimitive(countdownPrimitive(held));
    chart.subscribeCrosshairMove(function (param) {
      paintLegend(held, param && param.time !== undefined ? param.time : null);
      var time = param && param.time !== undefined ? param.time : null;
      if (held.strikes && held.cursorTime !== time) {
        held.cursorTime = time;
        if (held.redrawStrikes) held.redrawStrikes();
      }
    });
    charts[id] = held;
    return held;
  }

  function toBar(row, payload) {
    return {
      time: shift(row.time, payload),
      open: row.open,
      high: row.high,
      low: row.low,
      close: row.close,
      volume: row.volume,
      delta: row.delta,
      equity: row.equity,
    };
  }

  function deltaBar(bar) {
    if (bar.gap) return { time: bar.time };
    var value = bar.delta === undefined || bar.delta === null ? 0 : bar.delta;
    return {
      time: bar.time,
      value: value,
      color: value >= 0 ? "rgba(" + UP_RGB + ",0.75)" : "rgba(" + DOWN_RGB + ",0.75)",
    };
  }

  function volumeBar(bar) {
    if (bar.gap) return { time: bar.time };
    return {
      time: bar.time,
      value: bar.volume || 0,
      color: bar.close >= bar.open ? "rgba(38,166,154,0.45)" : "rgba(239,83,80,0.45)",
    };
  }

  function equityRows(held) {
    var rows = [];
    for (var i = 0; i < held.candles.length; i++) {
      var bar = held.candles[i];
      if (bar.equity !== undefined && bar.equity !== null) rows.push({ time: bar.time, value: bar.equity });
    }
    return rows;
  }

  // Waktu candle -> nomornya di `held.candles` (= nomor candle di sumbu waktu). Slot kosong tidak ikut.
  function reindex(held) {
    held.index = {};
    held.firstReal = -1;
    held.candles.forEach(function (bar, position) {
      if (bar.gap) return;
      held.index[bar.time] = position;
      if (held.firstReal < 0) held.firstReal = position;
    });
    if (held.firstReal < 0) held.firstReal = 0;
  }

  function pushAll(held) {
    reindex(held);
    held.candle.setData(held.candles);
    if (held.volume) held.volume.setData(held.candles.map(volumeBar));
    if (held.equity) held.equity.setData(equityRows(held));
    if (held.delta) held.delta.setData(held.candles.map(deltaBar));
  }

  function decorate(held, payload) {
    var options = held.options;
    var marks = [];
    if (options.markers) {
      (payload.markers || []).forEach(function (mark) {
        var time = shift(mark.time, payload);
        if (!held.byTime[time]) return;
        var long = mark.side === "LONG";
        if (mark.kind === "entry") {
          marks.push({
            time: time,
            position: long ? "belowBar" : "aboveBar",
            shape: long ? "arrowUp" : "arrowDown",
            color: long ? UP : DOWN,
            text: mark.text,
          });
        } else if (mark.kind === "exit") {
          marks.push({
            time: time,
            position: long ? "aboveBar" : "belowBar",
            shape: "circle",
            color: "#e0e3eb",
            text: mark.text,
          });
        } else {
          marks.push({ time: time, position: "aboveBar", shape: "square", color: "#f5a623", text: mark.text });
        }
      });
    }
    held.markers.setMarkers(marks);

    held.position = toPosition(payload);
    if (held.redrawBox) held.redrawBox();

    held.lines.forEach(function (line) {
      held.candle.removePriceLine(line);
    });
    held.lines = [];
    if (options.lines) {
      (payload.lines || []).forEach(function (line) {
        var color = line.kind === "stop" ? DOWN : line.kind === "take_profit" ? UP : "#e0e3eb";
        held.lines.push(
          held.candle.createPriceLine({
            price: line.price,
            color: color,
            lineWidth: 1,
            lineStyle: line.kind === "entry" ? 0 : 2,
            axisLabelVisible: true,
            title: line.title,
          })
        );
      });
    }
  }

  // Satu titik garis indikator dari kiriman Python. Titik tanpa nilai = garis terputus di candle itu.
  function overlayRow(point, payload, style) {
    var time = shift(point.time, payload);
    if (style === "candle") {
      // `value` = harga tutup, dipakai keterangan nilai di legenda; seri candle sendiri mengabaikannya.
      if (point.close === undefined || point.close === null) return { time: time };
      return { time: time, open: point.open, high: point.high, low: point.low, close: point.close, value: point.close };
    }
    if (point.value === undefined || point.value === null) return { time: time };
    var row = { time: time, value: point.value };
    if (point.color && style === "area") {
      row.lineColor = point.color;
      row.topColor = fade(point.color, 0.35);
      row.bottomColor = fade(point.color, 0.03);
    } else if (point.color) row.color = point.color;
    return row;
  }

  // Kiriman ekor garis indikator (chart live): titik terakhir ditimpa, titik baru ditambah. Titik yang lebih lama
  // dari titik terakhir dilewati, karena seri Lightweight Charts hanya bisa diperbarui di ujungnya.
  function applyOverlayTail(held, payload) {
    var byId = {};
    held.overlays.forEach(function (line) {
      byId[line.id] = line;
    });
    payload.overlay_tail.forEach(function (tail) {
      var line = byId[tail.id];
      var series = held.overlaySeries[tail.id];
      if (!line || !series) return;
      (tail.data || []).forEach(function (point) {
        var row = overlayRow(point, payload, line.style);
        if (line.last !== null && row.time < line.last) return;
        series.update(row);
        if (row.value === undefined) delete line.values[row.time];
        else line.values[row.time] = row.value;
        line.last = row.time;
      });
    });
  }

  function setData(id, payload) {
    var el = document.getElementById(id);
    if (!el || !lib()) return "need_full";
    var before = charts[id];
    var range = null;
    var anchor = null;
    if (before && before.el === el && before.viewKey === payload.view_key && payload.keep_view) {
      range = before.chart.timeScale().getVisibleLogicalRange();
      if (range) anchor = viewAnchor(before, range);
    }
    destroy(id);
    var held = build(id, el, payload);
    var real = (payload.candles || []).map(function (row) {
      return toBar(row, payload);
    });
    held.candles = withGaps(real, gapsOf(held), held.tzOffset);
    held.byTime = {};
    real.forEach(function (bar) {
      held.byTime[bar.time] = bar;
    });
    reindex(held);
    // Jarak antar session dinyalakan, dimatikan, atau diubah lebarnya: nomor candle bergeser, jadi layar yang
    // dipertahankan dihitung ulang dari waktu candle di kedua tepinya.
    if (range && (before.gapStart !== held.gapStart || before.gapEnd !== held.gapEnd)) {
      range = anchor ? anchoredRange(held, anchor) : null;
    }
    held.profiles = toProfiles(payload);
    held.ranges = toRanges(payload);
    held.strikes = toStrikes(payload);
    held.opens = toOpens(payload);
    held.cursorTime = null;
    held.trades = toTrades(payload);
    held.focus = payload.focus === undefined ? null : payload.focus;
    addFootprints(held, payload.footprints, payload);
    pushAll(held);
    decorate(held, payload);
    var scale = held.chart.timeScale();
    if (range) {
      scale.setVisibleLogicalRange(range);
    } else {
      var total = held.candles.length;
      var show = Math.min(real.length, payload.visible_bars || 150);
      if (total) {
        // Tepi kiri = candle asli ke-`show` dari ujung; ruang kanan cukup untuk profil session terakhir.
        var from = show ? held.index[real[real.length - show].time] : 0;
        scale.setVisibleLogicalRange({ from: from - 0.5, to: total - 0.5 + rightRoom(held.gapEnd) });
      }
    }
    if (held.countdownTick) held.countdownTick();
    paintLegend(held, null);
    return "ok";
  }

  // Layar yang sedang terlihat sebagai waktu candle asli di kedua tepinya (+ sisa pecahan), supaya bisa dipasang
  // lagi sesudah nomor candle bergeser. `edge` = tepi kanan melewati candle terakhir (ruang kosong di kanan).
  function viewAnchor(held, range) {
    var count = held.candles.length;
    if (!count) return null;
    var pin = function (value) {
      var index = realIndex(held, Math.max(0, Math.min(count - 1, Math.round(value))));
      return { time: held.candles[index].time, rest: value - index };
    };
    return { from: pin(range.from), to: pin(range.to), edge: range.to > count - 1 };
  }

  function anchoredRange(held, anchor) {
    var from = held.index[anchor.from.time];
    var to = held.index[anchor.to.time];
    if (from === undefined || to === undefined) return null;
    var right = to + anchor.to.rest;
    if (anchor.edge) right = Math.max(right, held.candles.length + held.gapEnd + 0.5);
    return { from: from + Math.min(anchor.from.rest, 0.5), to: right };
  }

  function update(id, payload) {
    var held = charts[id];
    var el = document.getElementById(id);
    if (!held || !el || held.el !== el || held.key !== payload.key) return "need_full";
    var rows = (payload.candles || []).map(function (row) {
      return toBar(row, payload);
    });
    var reset = false;
    var touched = [];
    rows.forEach(function (bar) {
      var count = held.candles.length;
      var last = count ? held.candles[count - 1].time : null;
      if (last === null || bar.time > last) {
        // Candle pertama session baru: slot kosong disisipkan sebelum candle ini (lihat withGaps di bawah).
        if (held.gapBars && last !== null && sessionOf(bar.time, held.tzOffset) !== sessionOf(last, held.tzOffset)) {
          reset = true;
        }
        held.candles.push(bar);
      } else if (bar.time === last) {
        held.candles[count - 1] = bar;
      } else {
        // Candle lama berubah (jarang; mis. sesi dilanjutkan dan candle yang terlewat diisi): gambar ulang.
        reset = true;
        for (var i = count - 1; i >= 0; i--) {
          if (held.candles[i].time === bar.time) {
            held.candles[i] = bar;
            break;
          }
          if (held.candles[i].time < bar.time) {
            held.candles.splice(i + 1, 0, bar);
            break;
          }
        }
      }
      held.byTime[bar.time] = bar;
      touched.push(bar);
    });
    // Candle berjalan yang sudah tidak berlaku (waktu lebih baru dari candle terakhir kiriman) dibuang.
    if (payload.last_time !== undefined && payload.last_time !== null) {
      var limit = shift(payload.last_time, payload);
      while (held.candles.length && held.candles[held.candles.length - 1].time > limit) {
        delete held.byTime[held.candles.pop().time];
        reset = true;
      }
    }
    var old = trimCount(held.candles, payload.max_bars);
    if (old) {
      held.candles.splice(0, old).forEach(function (bar) {
        delete held.byTime[bar.time];
      });
      reset = true;
    }
    if (reset) {
      held.candles = withGaps(held.candles, gapsOf(held), held.tzOffset); // slot kosong disusun ulang
      pushAll(held);
    } else {
      touched.forEach(function (bar) {
        held.candle.update(bar);
        if (held.volume) held.volume.update(volumeBar(bar));
        if (held.equity && bar.equity !== undefined && bar.equity !== null) {
          held.equity.update({ time: bar.time, value: bar.equity });
        }
        if (held.delta) held.delta.update(deltaBar(bar));
      });
    }
    // Profil hanya dikirim saat berubah (sekali per candle dasar); tanpa kiriman, yang lama tetap dipakai.
    if (payload.profiles !== undefined && payload.profiles !== null) {
      held.profiles = toProfiles(payload);
      if (held.redraw) held.redraw();
    }
    // Garis indikator chart live: ekornya ikut candle berjalan. Profil session dikirim saat candle dasar bertambah.
    if (payload.overlay_tail !== undefined && payload.overlay_tail !== null) applyOverlayTail(held, payload);
    if (payload.ranges !== undefined && payload.ranges !== null) {
      held.ranges = toRanges(payload);
      redrawRanges(held);
    }
    // Garis open session: daftar dikirim saat candle bertambah; warnanya dihitung chart dari candle berjalan, jadi
    // ikut berganti tiap harga bergerak melewati harga buka session.
    if (payload.opens !== undefined && payload.opens !== null) held.opens = toOpens(payload);
    if (held.opens.length && held.redrawOpens) held.redrawOpens();
    // Footprint: `footprints` mengganti semuanya (pengaturan berubah), `footprint_tail` menambah atau menimpa
    // candle yang berubah, `footprint_drop` menghapus yang sudah tidak ada di Python.
    var prints = payload.footprints !== undefined && payload.footprints !== null;
    var tail = payload.footprint_tail !== undefined && payload.footprint_tail !== null;
    var drop = payload.footprint_drop !== undefined && payload.footprint_drop !== null;
    if (payload.footprint_ticks !== undefined && payload.footprint_ticks !== null) {
      held.options.footprint_ticks = payload.footprint_ticks; // dipakai petunjuk "isi Tick per baris ..."
    }
    if (prints) held.footprints = {};
    if (drop) {
      payload.footprint_drop.forEach(function (time) {
        delete held.footprints[shift(time, payload)];
      });
    }
    if (prints || tail || drop) {
      addFootprints(held, prints ? payload.footprints : payload.footprint_tail, payload);
      pruneFootprints(held);
      if (held.redrawPrints) held.redrawPrints();
    }
    if (payload.countdown !== undefined && payload.countdown !== null) held.countdown = !!payload.countdown;
    if (held.countdownTick) held.countdownTick();
    decorate(held, payload);
    paintLegend(held, null);
    return "ok";
  }

  function zoom(id, factor) {
    var held = charts[id];
    if (!held) return;
    var scale = held.chart.timeScale();
    var range = scale.getVisibleLogicalRange();
    if (!range) return;
    var span = Math.max((range.to - range.from) * factor, 10);
    scale.setVisibleLogicalRange({ from: range.to - span, to: range.to });
  }

  function latest(id) {
    var held = charts[id];
    if (held) held.chart.timeScale().scrollToRealTime();
  }

  function fit(id) {
    var held = charts[id];
    if (held) held.chart.timeScale().fitContent();
  }

  // Keadaan chart untuk pemeriksaan (dipakai saat menguji di browser).
  function inspect(id) {
    var held = charts[id];
    if (!held) return null;
    var real = withGaps(held.candles, 0, held.tzOffset); // candle asli saja
    var count = real.length;
    var holes = 0;
    for (var i = 1; i < count; i++) {
      if (real[i].time - real[i - 1].time !== held.chartSeconds) holes++;
    }
    return {
      key: held.key,
      bars: count,
      gapBars: held.gapBars, // lebar tiap bagian profil di mode berjarak (0 = profil menyatu)
      gapStart: held.gapStart,
      gapEnd: held.gapEnd,
      gapSlots: held.candles.length - count,
      first: count ? real[0].time : null,
      holes: holes, // pasangan candle bersebelahan yang jaraknya bukan satu timeframe chart
      chartSeconds: held.chartSeconds,
      last: count ? real[count - 1] : null,
      range: held.chart.timeScale().getVisibleLogicalRange(),
      lines: held.lines.length,
      position: held.position,
      box: held.boxDrawn,
      wheel: !!held.options.wheel,
      panes: held.chart.panes().length,
      delta: !!held.delta,
      profiles: held.profiles.length,
      overlays: held.overlays.map(function (line) {
        return {
          id: line.id,
          group: line.group,
          pane: line.pane,
          style: line.style,
          points: Object.keys(line.values).length,
        };
      }),
      drawings: held.drawings.map(function (layer) {
        return { group: layer.group, pane: layer.pane, drawn: layer.stats };
      }),
      strikes: held.strikes
        ? { snaps: held.strikes.snaps.length, split: held.strikes.split, fit: held.strikes.fit, shown: held.strikeShown || null }
        : null,
      trades: held.trades.length,
      tradesDrawn: held.tradesDrawn,
      focus: held.focus,
      ranges: held.ranges.map(function (range) {
        var at = rangeEdges(held, range.from, range.to);
        return {
          id: range.id,
          fixed: !!range.fixed,
          from: range.from - held.tzOffset,
          to: range.to - held.tzOffset,
          rows: range.prices ? range.prices.length : 0,
          reason: range.reason || "",
          prints: range.prints ? range.prints.length : 0,
          session: range.fp_session ? range.fp_session.prices.length : 0,
          source: range.source || "",
          zones: range.zones ? range.zones.length : 0,
          median: range.median === undefined ? null : range.median,
          dev: range.dev
            ? Object.keys(range.dev).filter(function (name) {
                return name !== "times";
              })
            : [],
          devPoints: range.dev ? range.dev.times.length : 0,
          left: at ? at.left : null,
          right: at ? at.right : null,
          gap: gapArea(held, range, held.chart.timeScale().options().barSpacing, 0), // petak ruang kosong, atau null
        };
      }),
      tool: held.tool,
      drag: held.drag ? { mode: held.drag.mode, a: held.drag.a, b: held.drag.b } : null, // seretan yang berjalan
      hover: held.hoverMode || "",
      paneHeight: held.chart.panes().length ? held.chart.panes()[0].getHeight() : null,
      paneHeights: held.chart.panes().map(function (pane) {
        return pane.getHeight();
      }),
      lastProfile: held.profiles.length ? held.profiles[held.profiles.length - 1] : null,
      drawn: held.drawn,
      footprints: Object.keys(held.footprints).length,
      printed: held.printed,
      rangePrinted: held.rangePrinted || null,
      zonesDrawn: held.zonesDrawn || 0,
      zoneBoxes: held.zoneBoxes || [], // [kiri, kanan, atas, tinggi] piksel, paling banyak 12 zona pertama
      linesDrawn: held.linesDrawn || null,
      spacing: held.chart.timeScale().options().barSpacing,
      countdown: { on: !!held.countdown, text: held.countdownShown || "" },
      opens: { sent: held.opens.length, drawn: held.opensDrawn }, // garis open session yang terlihat di layar
    };
  }

  window.NumoraLive = {
    setData: setData,
    update: update,
    zoom: zoom,
    latest: latest,
    fit: fit,
    destroy: destroy,
    inspect: inspect,
    setTool: setTool,
    takeRange: takeRange,
    setRanges: setRanges,
    countdownSeconds: countdownSeconds,
    countdownText: countdownText,
    openLineColor: openLineColor,
    lastCandleBefore: lastCandleBefore,
    withGaps: withGaps,
    fakeTimes: fakeTimes,
    gapSlots: gapSlots,
    trimCount: trimCount,
    gapTick: gapTick,
    rightRoom: rightRoom,
    sessionOf: sessionOf,
  };
})();
