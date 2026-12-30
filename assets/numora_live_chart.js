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
  var FP_MIN_SPACING = 14; // piksel per candle; di bawah ini footprint tidak digambar
  var FP_TEXT_WIDTH = 26; // lebar sel minimal supaya angka ditulis
  var FP_DELTA_SPACING = 48; // piksel per candle minimal supaya delta ditulis di bawah candle
  var FP_TEXT_HEIGHT = 10; // tinggi sel minimal supaya angka ditulis
  var BOX_FILL = 0.16; // kepekatan area kotak posisi; candle di depannya tetap terbaca
  var BOX_LABEL_FONT = "600 12px sans-serif";
  var BOX_LABEL_HEIGHT = 20;
  var BOX_LABEL_PAD = 8;
  var BOX_TITLE_GAP = 96; // ruang di kanan untuk tulisan "Masuk", "Stop", "TP" milik garis harga
  var charts = {};

  function lib() {
    return window.LightweightCharts;
  }

  function shift(seconds, payload) {
    return seconds + (payload.tz_offset_seconds || 0);
  }

  function destroy(id) {
    var held = charts[id];
    if (!held) return;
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

  function legendText(held, time) {
    var bar = null;
    if (time !== undefined && time !== null) bar = held.byTime[time];
    if (!bar && held.candles.length) bar = held.candles[held.candles.length - 1];
    if (!bar) return "";
    var text =
      stamp(bar.time) + " WITA   O " + money(bar.open) + "   H " + money(bar.high) +
      "   L " + money(bar.low) + "   C " + money(bar.close);
    if (bar.volume !== undefined && bar.volume !== null) text += "   Vol " + money(bar.volume);
    if (held.delta && bar.delta !== undefined && bar.delta !== null) {
      text += "   Delta " + (bar.delta > 0 ? "+" : "") + money(bar.delta);
    }
    if (bar.equity !== undefined && bar.equity !== null) text += "   Ekuitas " + money(bar.equity);
    return text;
  }

  function dayOf(held, time) {
    if (time === undefined || time === null) return held.profiles.length ? held.profiles[held.profiles.length - 1] : null;
    for (var i = held.profiles.length - 1; i >= 0; i--) {
      var day = held.profiles[i];
      if (time >= day.from && time <= day.to) return day;
    }
    return null;
  }

  function profileText(held, time) {
    var options = held.options;
    if (!options.vp && !options.tpo) return "";
    var bar = time !== undefined && time !== null ? held.byTime[time] : null;
    var day = dayOf(held, bar ? bar.time : null);
    if (!day) return "";
    var parts = [stamp(day.from).slice(0, 10) + (day.partial ? " (sebagian)" : "") + (day.developing ? " (berjalan)" : "")];
    if (options.vp) {
      parts.push("VP  POC " + money(day.vp_poc) + "  VAH " + money(day.vp_vah) + "  VAL " + money(day.vp_val));
    }
    if (options.tpo) {
      parts.push("TPO  POC " + money(day.tpo_poc) + "  VAH " + money(day.tpo_vah) + "  VAL " + money(day.tpo_val));
    }
    return parts.join("   ");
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
    if (node) node.textContent = legendText(held, time);
    var second = document.getElementById(held.id + "-profile");
    if (second) second.textContent = profileText(held, time);
    var third = document.getElementById(held.id + "-footprint");
    if (third) third.textContent = footprintText(held, time);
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
    var options = held.options;
    var scale = held.chart.timeScale();
    var first = scale.timeToCoordinate(day.from);
    var last = scale.timeToCoordinate(day.to);
    if (first === null || last === null) return 0;
    var start = first - spacing / 2; // tepi kiri hari yang sebenarnya
    var right = last + spacing / 2;
    if (right < 0 || start > width) return 0;
    // Bila awal hari sudah tergulir keluar layar, profil ditempel di tepi kiri layar supaya tetap terbaca.
    var left = Math.max(start, 0);
    var both = options.vp && options.tpo;
    // Lebar jalur: sebagian lebar satu hari, tetapi tidak lebih dari sebagian lebar layar supaya candle
    // tidak tertutup saat chart di-zoom dekat.
    var full = (DAY_SECONDS / held.chartSeconds) * spacing;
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
    // Batas hari: garis tegak tipis di tepi kiri.
    ctx.fillStyle = "rgba(255,255,255,0.18)";
    ctx.fillRect(Math.round(start), 0, 1, size.height);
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
    var stats = { days: 0, rows: 0 };
    held.drawn = stats;
    var options = held.options;
    if (!held.profiles.length || (!options.vp && !options.tpo)) return;
    var spacing = held.chart.timeScale().options().barSpacing;
    held.profiles.forEach(function (day) {
      var rows = drawDay(held, ctx, size, day, spacing);
      if (rows) {
        stats.days++;
        stats.rows += rows;
      }
    });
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

  // ---------------------------------------------------------------- Footprint per candle (kanvas)
  function drawPrint(held, ctx, bar, print, x, spacing, stats) {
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
      // Kepekatan = besar volume dibanding sel terbesar di candle ini.
      ctx.fillStyle = "rgba(" + DOWN_RGB + "," + (0.1 + 0.8 * (sell / most)).toFixed(3) + ")";
      ctx.fillRect(x - half, y + line, cell, height);
      ctx.fillStyle = "rgba(" + UP_RGB + "," + (0.1 + 0.8 * (buy / most)).toFixed(3) + ")";
      ctx.fillRect(x + gap, y + line, cell, height);
      // Imbalance diagonal: garis terang di tepi luar sel.
      if (sellMark[i]) {
        ctx.fillStyle = "#ff8a80";
        ctx.fillRect(x - half, y + line, 2, height);
      }
      if (buyMark[i]) {
        ctx.fillStyle = "#69f0ae";
        ctx.fillRect(x + half - 2, y + line, 2, height);
      }
      if (print.prices[i] === print.poc) {
        ctx.strokeStyle = "rgba(" + POC_RGB + ",0.9)";
        ctx.lineWidth = 1;
        ctx.strokeRect(x - half + 0.5, y + line + 0.5, half * 2 - 1, Math.max(height - 1, 1));
      }
      if (writes) {
        var middle = y + line + height / 2;
        ctx.textBaseline = "middle";
        ctx.fillStyle = "#ffffff";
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
      drawPrint(held, ctx, bar, print, x, spacing, stats);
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

  function toProfiles(payload) {
    return (payload.profiles || []).map(function (day) {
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
        rightOffset: 6,
        shiftVisibleRangeOnNewBar: true,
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
      footprints: {},
      chartSeconds: payload.chart_seconds || 60,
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
    var panes = chart.panes();
    var share = panes.length > 2 ? 0.18 : 0.24;
    for (var index = 1; index < panes.length; index++) {
      panes[index].setHeight(Math.round(el.clientHeight * share));
    }
    if (options.vp || options.tpo) candle.attachPrimitive(profilePrimitive(held));
    candle.attachPrimitive(positionPrimitive(held)); // sesudah profil: area posisi di atas Volume Profile
    if (options.footprint) candle.attachPrimitive(footprintPrimitive(held));
    chart.subscribeCrosshairMove(function (param) {
      paintLegend(held, param && param.time !== undefined ? param.time : null);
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
    var value = bar.delta === undefined || bar.delta === null ? 0 : bar.delta;
    return {
      time: bar.time,
      value: value,
      color: value >= 0 ? "rgba(" + UP_RGB + ",0.75)" : "rgba(" + DOWN_RGB + ",0.75)",
    };
  }

  function volumeBar(bar) {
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

  function pushAll(held) {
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

  function setData(id, payload) {
    var el = document.getElementById(id);
    if (!el || !lib()) return "need_full";
    var before = charts[id];
    var range = null;
    if (before && before.el === el && before.viewKey === payload.view_key && payload.keep_view) {
      range = before.chart.timeScale().getVisibleLogicalRange();
    }
    destroy(id);
    var held = build(id, el, payload);
    held.candles = (payload.candles || []).map(function (row) {
      return toBar(row, payload);
    });
    held.byTime = {};
    held.candles.forEach(function (bar) {
      held.byTime[bar.time] = bar;
    });
    held.profiles = toProfiles(payload);
    addFootprints(held, payload.footprints, payload);
    pushAll(held);
    decorate(held, payload);
    var scale = held.chart.timeScale();
    if (range) {
      scale.setVisibleLogicalRange(range);
    } else {
      var total = held.candles.length;
      var show = Math.min(total, payload.visible_bars || 150);
      if (total) scale.setVisibleLogicalRange({ from: total - show - 0.5, to: total + 5.5 });
    }
    paintLegend(held, null);
    return "ok";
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
    if (payload.max_bars && held.candles.length > payload.max_bars + 50) {
      held.candles.splice(0, held.candles.length - payload.max_bars).forEach(function (bar) {
        delete held.byTime[bar.time];
      });
      reset = true;
    }
    if (reset) {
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
    var count = held.candles.length;
    var holes = 0;
    for (var i = 1; i < count; i++) {
      if (held.candles[i].time - held.candles[i - 1].time !== held.chartSeconds) holes++;
    }
    return {
      key: held.key,
      bars: count,
      first: count ? held.candles[0].time : null,
      holes: holes, // pasangan candle bersebelahan yang jaraknya bukan satu timeframe chart
      chartSeconds: held.chartSeconds,
      last: count ? held.candles[count - 1] : null,
      range: held.chart.timeScale().getVisibleLogicalRange(),
      lines: held.lines.length,
      position: held.position,
      box: held.boxDrawn,
      wheel: !!held.options.wheel,
      panes: held.chart.panes().length,
      delta: !!held.delta,
      profiles: held.profiles.length,
      lastProfile: held.profiles.length ? held.profiles[held.profiles.length - 1] : null,
      drawn: held.drawn,
      footprints: Object.keys(held.footprints).length,
      printed: held.printed,
      spacing: held.chart.timeScale().options().barSpacing,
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
  };
})();
