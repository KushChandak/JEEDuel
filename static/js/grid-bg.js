/* Site-wide background: a faint grid whose lines bend slightly toward the cursor.
   Colours come from the active theme (--bg / --muted on <html>), so it follows data-theme changes. */
(function () {
  "use strict";
  if (window.__gridBg) return;
  window.__gridBg = true;

  var CELL = 28, STEP = 14, RADIUS = 150, PULL = 0.2, MAXPUSH = 26;

  var style = document.createElement("style");
  style.textContent =
    "html body{background:transparent!important}" +
    "#grid-bg{position:fixed;inset:0;width:100%;height:100%;z-index:-1;pointer-events:none;display:block}";
  document.head.appendChild(style);

  var cv = document.createElement("canvas");
  cv.id = "grid-bg";
  cv.setAttribute("aria-hidden", "true");
  var ctx = cv.getContext("2d");
  var w = 0, h = 0, dpr = 1, color = "#888", alpha = 0.14;
  var mx = -9999, my = -9999, cx = mx, cy = my, power = 0, target = 0, raf = 0;

  function readTheme() {
    var cs = getComputedStyle(document.documentElement);
    color = cs.getPropertyValue("--muted").trim() || cs.getPropertyValue("--text").trim() || "#888";
    var light = (cs.colorScheme || "").indexOf("light") === 0 && cs.colorScheme.indexOf("dark") < 0;
    alpha = light ? 0.08 : 0.06;
    draw();
  }

  function resize() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    w = innerWidth; h = innerHeight;
    cv.width = w * dpr; cv.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    draw();
  }

  function warp(x, y, out) {
    var dx = cx - x, dy = cy - y, d2 = dx * dx + dy * dy;
    if (power > 0.001 && d2 < RADIUS * RADIUS * 4) {
      var f = Math.exp(-d2 / (RADIUS * RADIUS)) * PULL * power;
      var px = dx * f, py = dy * f, m = Math.hypot(px, py);
      if (m > MAXPUSH) { px *= MAXPUSH / m; py *= MAXPUSH / m; }
      x += px; y += py;
    }
    out[0] = x; out[1] = y;
  }

  function draw() {
    ctx.clearRect(0, 0, w, h);
    ctx.strokeStyle = color;
    ctx.globalAlpha = alpha;
    ctx.lineWidth = 1;
    var p = [0, 0], x, y;
    ctx.beginPath();
    for (x = 0.5; x <= w + CELL; x += CELL) {
      for (y = 0; y <= h + STEP; y += STEP) { warp(x, y, p); y ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1]); }
    }
    for (y = 0.5; y <= h + CELL; y += CELL) {
      for (x = 0; x <= w + STEP; x += STEP) { warp(x, y, p); x ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1]); }
    }
    ctx.stroke();
  }

  function tick() {
    cx += (mx - cx) * 0.14; cy += (my - cy) * 0.14;
    power += (target - power) * 0.08;
    draw();
    var settled = Math.abs(mx - cx) < 0.3 && Math.abs(my - cy) < 0.3 && Math.abs(target - power) < 0.003;
    if (settled) { if (!target) power = 0; raf = 0; if (!target) draw(); return; }
    raf = requestAnimationFrame(tick);
  }
  function kick() { if (!raf && !document.hidden) raf = requestAnimationFrame(tick); }

  function move(e) {
    if (target === 0 && power === 0) { cx = e.clientX; cy = e.clientY; }
    mx = e.clientX; my = e.clientY; target = 1; kick();
  }
  function leave() { target = 0; kick(); }

  function init() {
    document.body.insertBefore(cv, document.body.firstChild);
    resize(); readTheme();
    addEventListener("resize", resize);
    addEventListener("pointermove", move, { passive: true });
    addEventListener("pointerdown", move, { passive: true });
    addEventListener("pointerup", function (e) { if (e.pointerType !== "mouse") leave(); });
    addEventListener("pointercancel", leave);
    document.documentElement.addEventListener("pointerleave", leave);
    addEventListener("blur", leave);
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) { cancelAnimationFrame(raf); raf = 0; } else kick();
    });
    new MutationObserver(function () { setTimeout(readTheme, 50); setTimeout(readTheme, 700); })
      .observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  }
  if (document.body) init(); else document.addEventListener("DOMContentLoaded", init);
})();
