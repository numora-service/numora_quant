// Bintang di chart per jam untuk nomor yang di-hover / dipilih di chart per menit.
// Digambar di browser supaya hover tidak membangun ulang figure footprint yang berat.
(function () {
  if (window.__numoraBlockStar) return;
  window.__numoraBlockStar = true;

  const STAR = '<svg width="17" height="17" viewBox="-10 -10 20 20">' +
    '<polygon points="0,-9 2.1,-2.9 8.6,-2.8 3.4,1.1 5.3,7.3 0,3.6 -5.3,7.3 -3.4,1.1 -8.6,-2.8 -2.1,-2.9" ' +
    'fill="rgba(255,255,255,0.4)" stroke="rgba(255,255,255,0.7)"/><circle r="1.5" fill="#fff"/></svg>';

  function paint() {
    const gd = document.querySelector("#numora-hr-chart .js-plotly-plot");
    const full = gd && gd._fullLayout;
    const host = gd && gd.querySelector(".svg-container");
    if (!full || !host || !full.xaxis || !full.yaxis) return;
    const blocks = (gd.layout && gd.layout.meta && gd.layout.meta.blocks) || {};
    const xa = full.xaxis, ya = full.yaxis;
    let html = "";
    document.querySelectorAll("[data-numora-block]").forEach((btn) => {
      const point = blocks[btn.dataset.numoraBlock];
      if (!point || !(btn.dataset.selected === "1" || btn.matches(":hover"))) return;
      const x = xa.d2p(point[0]), y = ya.l2p(point[1]);
      if (x < 0 || x > xa._length || y < 0 || y > ya._length) return;
      html += '<div data-star="' + btn.dataset.numoraBlock + '" style="position:absolute;left:' +
        (xa._offset + x - 8.5) + "px;top:" + Math.max(0, ya._offset + y - 19) + 'px">' + STAR + "</div>";
    });
    let layer = host.querySelector(".numora-star-layer");
    if (!layer) {
      layer = document.createElement("div");
      layer.className = "numora-star-layer";
      layer.style.cssText = "position:absolute;inset:0;pointer-events:none;z-index:5";
      host.appendChild(layer);
    }
    if (layer.dataset.html !== html) {
      layer.dataset.html = html;
      layer.innerHTML = html;
    }
  }

  setInterval(paint, 100);
})();
