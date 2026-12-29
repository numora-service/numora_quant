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
 * Roda mouse sengaja TIDAK men-zoom dan tidak menggeser chart, supaya halaman tetap bisa digulir.
 * Geser chart dengan menyeret; zoom dengan tombol + dan - atau menyeret sumbu waktu.
 */
(function () {
  "use strict";
  var UP = "#26a69a";
  var DOWN = "#ef5350";
  var GRID = "rgba(255,255,255,0.06)";
  var TEXT = "#b2b5be";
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
    if (bar.equity !== undefined && bar.equity !== null) text += "   Ekuitas " + money(bar.equity);
    return text;
  }

  function paintLegend(held, time) {
    var node = document.getElementById(held.id + "-legend");
    if (node) node.textContent = legendText(held, time);
  }

  function build(id, el, payload) {
    var L = lib();
    var options = payload.options || {};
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
      // Roda mouse dimatikan: halaman tetap bisa digulir saat kursor di atas chart.
      handleScroll: { mouseWheel: false, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
      handleScale: { mouseWheel: false, pinch: true, axisPressedMouseMove: true, axisDoubleClickReset: true },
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
      var panes = chart.panes();
      if (panes.length > 1) panes[1].setHeight(Math.round(el.clientHeight * 0.24));
    }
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
      equity: row.equity,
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
      });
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
    return {
      key: held.key,
      bars: count,
      last: count ? held.candles[count - 1] : null,
      range: held.chart.timeScale().getVisibleLogicalRange(),
      lines: held.lines.length,
      panes: held.chart.panes().length,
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
