// react-plotly.js 2.6 melepas listener saat grafik di-purge (Plotly.purge) tetapi tetap
// mengingatnya sebagai "terpasang", sehingga on_click Reflex diam. Pasang ulang tepat
// sebelum pointer dipakai pada grafik.
(() => {
  if (window.__plotlyEventsFix) return;
  window.__plotlyEventsFix = true;

  const reattach = (event) => {
    const plot = event.target.closest && event.target.closest(".js-plotly-plot");
    if (!plot || !plot.on) return;
    const key = Object.keys(plot).find((k) => k.startsWith("__reactFiber"));
    let fiber = key && plot[key];
    while (fiber && !(fiber.stateNode && fiber.stateNode.handlers)) fiber = fiber.return;
    if (!fiber) return;
    for (const [name, handler] of Object.entries(fiber.stateNode.handlers)) {
      const type = "plotly_" + name.toLowerCase();
      const attached = plot._ev ? plot._ev.listeners(type) : [];
      if (!attached.includes(handler)) plot.on(type, handler);
    }
  };

  document.addEventListener("pointerover", reattach, true);
  document.addEventListener("pointerdown", reattach, true);
})();
