/* Mouse/touch image viewer: wheel = zoom at cursor, drag = move, pinch = zoom, double-click = fit.
   JZoom(view, img, {minK}) -> {setImage(w,h), fit(), resized(), state()}.  minK < 1 lets you zoom out past "fit". */
function JZoom(zv, img, o) {
  o = o || {};
  var s = 1, tx = 0, ty = 0, iw = 0, ih = 0, fitS = 1, P = new Map(), minK = o.minK || 1;
  var W = function () { return zv.clientWidth }, H = function () { return zv.clientHeight };
  function clamp() {
    var w = iw * s, h = ih * s;
    tx = w <= W() ? Math.min(Math.max(tx, 0), W() - w) : Math.min(0, Math.max(tx, W() - w));
    ty = h <= H() ? Math.min(Math.max(ty, 0), H() - h) : Math.min(0, Math.max(ty, H() - h));
  }
  function apply() { clamp(); if (o.scrollWhenFit) zv.style.touchAction = s > fitS * 1.02 ? "none" : "pan-y"; img.style.transform = "translate(" + tx + "px," + ty + "px) scale(" + s + ")"; if (o.onChange) o.onChange(); }
  function limits() { fitS = Math.min(W() / iw, H() / ih); return [fitS * minK, Math.max(fitS * 8, 3)]; }
  function fit() { if (!iw || !W() || !H()) return; limits(); s = fitS; tx = (W() - iw * s) / 2; ty = (H() - ih * s) / 2; apply(); }
  function zoomAt(k, cx, cy) {
    var l = limits(), ns = Math.min(l[1], Math.max(l[0], s * k)); k = ns / s;
    tx = cx - (cx - tx) * k; ty = cy - (cy - ty) * k; s = ns; apply();
  }
  zv.addEventListener("wheel", function (e) {
    e.preventDefault(); var r = zv.getBoundingClientRect(),
        d = Math.max(-120, Math.min(120, e.deltaY * (e.deltaMode === 1 ? 16 : 1)));   /* capped: one flick never jumps far */
    zoomAt(Math.exp(-d * (e.ctrlKey ? 0.006 : 0.0009)), e.clientX - r.left, e.clientY - r.top);
  }, { passive: false });
  zv.addEventListener("pointerdown", function (e) {
    P.set(e.pointerId, { x: e.clientX, y: e.clientY }); zv.setPointerCapture(e.pointerId); zv.classList.add("drag");
  });
  zv.addEventListener("pointermove", function (e) {
    var prev = P.get(e.pointerId); if (!prev) return;
    var old = Array.from(P.values()); P.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (P.size === 1) { tx += e.clientX - prev.x; ty += e.clientY - prev.y; apply(); }
    else if (P.size === 2) {
      var c = Array.from(P.values()), r = zv.getBoundingClientRect(),
          d0 = Math.hypot(old[0].x - old[1].x, old[0].y - old[1].y) || 1, d1 = Math.hypot(c[0].x - c[1].x, c[0].y - c[1].y),
          m0 = { x: (old[0].x + old[1].x) / 2, y: (old[0].y + old[1].y) / 2 }, m1 = { x: (c[0].x + c[1].x) / 2, y: (c[0].y + c[1].y) / 2 };
      tx += m1.x - m0.x; ty += m1.y - m0.y; zoomAt(d1 / d0, m1.x - r.left, m1.y - r.top);
    }
  });
  function up(e) { P.delete(e.pointerId); if (!P.size) zv.classList.remove("drag"); }
  zv.addEventListener("pointerup", up); zv.addEventListener("pointercancel", up);
  zv.addEventListener("dblclick", fit);
  return {
    setImage: function (w, h) {
      iw = w; ih = h;   /* pin the real pixel size so page CSS (max-width, width:100%) can never rescale the picture under the maths */
      img.style.width = w + "px"; img.style.height = h + "px"; img.style.maxWidth = "none"; img.style.maxHeight = "none"; fit();
    },
    fit: fit,
    resized: function () { if (!iw) return; var was = fitS; limits(); if (Math.abs(s - was) < 1e-6) fit(); else apply(); },
    state: function () { return { s: s, tx: tx, ty: ty, iw: iw, ih: ih, W: W(), H: H() }; }
  };
}
