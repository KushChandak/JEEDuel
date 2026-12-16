/* Skill Tree page (profile -> View skill tree).
   The syllabus and the player's unlocked topics come from /api/skill-tree. This file lays the whole tree out
   (JEE -> class -> subject -> chapter -> its topics one behind the other, to the right), draws it on ONE canvas, and handles
   pan / zoom, the unlock animation, the edit panel and saving.
   It is a private self-reported record: nothing is checked against duels or practice.
   It also draws faint "related topic" lines behind everything (see LINKS in skill_syllabus.py). They are only decoration:
   they never change unlocking, the popup, saving, the strand wiring or what a click hits.

   Why a canvas: the tree has 543 boxes and 542 lines. As separate page elements the browser had to re-style and re-paint
   all of them on every zoom or pan frame. On a canvas only the boxes you can see are drawn, so it stays smooth. */
(function () {
  "use strict";

  var body = document.body;
  var CSRF = body.dataset.csrf, API = body.dataset.api, NODE_URL = body.dataset.node;
  function $(id) { return document.getElementById(id); }
  var page = $("stPage"), viewport = $("stViewport"), canvas = $("stCanvas"), msgEl = $("stMsg");
  var panel = $("stPanel"), askEl = $("stAsk"), tipEl = $("stTip"), toastEl = $("stToast");
  var ctx = canvas.getContext ? canvas.getContext("2d") : null;
  if (!ctx) { msgEl.hidden = false; msgEl.innerHTML = "<p>This browser cannot draw the skill tree.</p>"; return; }

  var LEVEL_NAMES = { basic: "Basic", intermediate: "Intermediate", mastered: "Mastered" };
  var ALPHA = { basic: 0.16, intermediate: 0.36, mastered: 1 };          // how strong the tint is, per proficiency

  /* ---------- layout numbers (world pixels) ---------- */
  var PAD = 70;
  // Box sizes grow with the level: JEE is the biggest, then class, subject, chapter, and the topics are the smallest.
  // Every column starts 160px after the one before it, so lines have room.
  var COL = {
    root:    { x: 0,    w: 640, h: 180 },
    class:   { x: 800,  w: 520, h: 130 },
    subject: { x: 1480, w: 420, h: 96 },
    chapter: { x: 2060, w: 380, h: 68 }
  };
  // How each level is written inside its box: font, where the name and the count sit, side padding, progress bar height,
  // corner radius, and how big the lock icon is (1 = the topics' size).
  var LOOK = {
    root:    { font: "700 40px",   dsp: true,  nameY: 76, meta: "600 18px",   metaY: 120, padX: 24, bar: 8, r: 8, lock: 0 },
    class:   { font: "700 30px",   dsp: true,  nameY: 58, meta: "600 16px",   metaY: 98,  padX: 20, bar: 7, r: 7, lock: 1.9 },
    subject: { font: "700 23px",   dsp: true,  nameY: 44, meta: "600 14px",   metaY: 72,  padX: 16, bar: 6, r: 6, lock: 1.5 },
    chapter: { font: "600 15.5px", dsp: false, nameY: 29, meta: "600 12.5px", metaY: 52,  padX: 12, bar: 5, r: 5, lock: 1.2 },
    topic:   { font: "600 13px",   dsp: false, nameY: 17, meta: "",           metaY: 33,  padX: 10, bar: 0, r: 4, lock: 1 }
  };
  // Spacing: about 160px of clear space between columns, about 30px between rows, more between chapters, subjects, classes.
  var TOP = { x0: 2600, w: 300, h: 42, step: 460 };  // topics: column 0 at x0, every further column one step to the right
  var R = 6;                                         // topics per row of a strand; a longer chapter wraps onto a second row (right to left)
  var WIG = 12;                                      // a topic sits up to this far above or below the middle of its row (so strands wiggle)
  var BAND = TOP.h + 30 + 2 * WIG;                   // height of one row of a strand: box + 30px of clear space + room to wiggle
  var GAP = { chapter: 30, subject: 70, class: 110 };// extra room after a whole chapter / subject / class
  var MAXK = 2.5;
  var FAR = 1200;                                    // a link taller than this is nearly a vertical line; there are many, so they are drawn extra faint

  /* ---------- state ---------- */
  var nodes = [], byId = {}, root = null, W = 0, H = 0;
  var links = [];                                    // the faint related-topic lines (decoration only)
  var state = {};                                    // topic id -> { questions, level }   (only unlocked topics)
  var questionsMax = 99999;
  var view = { x: 0, y: 0, k: 1 }, minK = 0.02, vw = 0, vh = 0, DPR = 1;
  var intro = true;                                  // false as soon as the player touches anything: then no fly-in
  var busy = false, cur = null, asking = null, hover = null;
  var pick = null;                                   // a topic the player flew to from the panel's "Related topics" list
  var stamp = 0;                                     // counts frames, used to mark which links and boxes are highlighted in this frame
  var T = {};                                        // theme colours, read from the page's CSS variables

  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function rgba(rgb, a) { return "rgba(" + rgb + "," + a + ")"; }

  /* ---------- talking to the server ---------- */
  function api(method, url, payload) {
    var opts = { method: method, credentials: "same-origin", cache: "no-store", headers: { "Accept": "application/json", "X-CSRF-Token": CSRF } };
    if (payload !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(payload); }
    if (window.AbortSignal && AbortSignal.timeout) opts.signal = AbortSignal.timeout(15000);   // never wait forever
    return fetch(url, opts).then(function (r) {
      return r.json().catch(function () { return null; }).then(function (j) {
        if (!r.ok) { var err = new Error((j && j.error) || ("HTTP " + r.status)); err.status = r.status; throw err; }
        return j;
      });
    });
  }
  function nodeUrl(id) { return NODE_URL.replace("__ID__", encodeURIComponent(id)); }
  function problem(err, what) {
    if (err && err.status === 401) return "Your session ended. Log in again.";
    if (err && err.status === 404) return "That topic is no longer in the syllabus. Reload the page.";
    return "Could not " + what + ". Check your connection and try again.";
  }
  var toastTimer = 0;
  function toast(text) {
    toastEl.textContent = text; toastEl.classList.add("show");
    clearTimeout(toastTimer); toastTimer = setTimeout(function () { toastEl.classList.remove("show"); }, 4200);
  }

  /* ---------- theme colours (read again when the theme changes) ---------- */
  function readTheme() {
    var cs = getComputedStyle(document.documentElement);
    function v(name, fallback) { return (cs.getPropertyValue(name) || "").trim() || fallback; }
    T = {
      accent: v("--accent", "#e9b44c"), accentRgb: v("--accent-rgb", "233,180,76"),
      bg: v("--bg", "#0e1116"), bgRgb: v("--bg-rgb", "14,17,22"),
      text: v("--text", "#f2f4f7"), muted: v("--muted", "#8d97a5"), border: v("--border-strong", "#3a4350"),
      body: v("--font-body", "Inter, system-ui, sans-serif"), display: v("--font-display", "'Space Grotesk', Inter, system-ui, sans-serif")
    };
    var c = T.bgRgb.split(",").map(Number);       // a light page needs slightly stronger faint lines to stay visible
    T.light = c.length === 3 && (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) > 140;
    T.hue = {                                     // Class 11 teal, Class 12 violet (set in skill-tree.css)
      "11": { a: v("--st-c11", "#2dd4bf"), rgb: v("--st-c11-rgb", "45,212,191") },
      "12": { a: v("--st-c12", "#a78bfa"), rgb: v("--st-c12-rgb", "167,139,250") },
      "": { a: T.accent, rgb: T.accentRgb }       // the JEE box
    };
  }

  /* ---------- the model ---------- */
  // up = the box above in the hierarchy (what lights up with it); parent = where its LINE comes from. They only
  // differ for a topic: its line comes from the topic right before it, but only its chapter lights up.
  function mk(id, kind, name, parent, up) {
    var base = kind === "topic" ? TOP : COL[kind];
    var n = { id: id, kind: kind, name: name, parent: parent, up: up || parent, children: [], exam: "both",
              cls: parent ? parent.cls : "",
              x: kind === "topic" ? 0 : base.x + PAD, w: base.w, h: base.h, cy: 0, y0: 0, y1: 0, top: 0, col: 0, band: 0,
              own: false, lit: false, any: false, total: 0, done: 0, links: [], relMark: 0,
              t: 0, ep: 0, pop: 1, lockT: 1,                        // how "unlocked" the box looks, how drawn its line is, unlock effects
              label: "", cnt: "", q: "", qW: 0, lv: "", lvW: 0, tagW: 0 };
    nodes.push(n); byId[id] = n;
    if (parent) parent.children.push(n);
    return n;
  }

  function hash32(s) { var h = 2166136261 >>> 0; for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; } return h >>> 0; }
  function mulberry32(a) {
    return function () { a = (a + 0x6D2B79F5) >>> 0; var t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  }

  // Each chapter is ONE strand in syllabus order: chapter -> topic 1 -> topic 2 -> ... A topic is always wired to the topic
  // right before it, so "the previous topic" means the same thing everywhere. Only the POSITIONS are arranged to look
  // like a network: the strand runs to the right, wiggles a little up and down (the same for every player, it is made
  // from the chapter's id), and when it has more than R topics it turns back on a second row, running right to left.
  function chain(chn, tops) {
    var prev = chn; chn.tops = [];
    tops.forEach(function (t) {
      var tn = mk(t.id, "topic", t.name, prev, chn);
      tn.exam = t.exam; tn.chapter = chn; chn.tops.push(tn); prev = tn;
    });
  }

  function build(tree, rawLinks) {
    nodes = []; byId = {}; links = [];
    root = mk("root", "root", "JEE", null);
    tree.classes.forEach(function (c) {
      var cn = mk("c" + c.id, "class", c.name, root);
      cn.cls = /12/.test(c.id + " " + c.name) ? "12" : "11";
      c.subjects.forEach(function (s) {
        var sn = mk(c.id + "-" + s.id, "subject", s.name, cn);
        s.chapters.forEach(function (ch) {
          var chn = mk(ch.id, "chapter", ch.name, sn); chn.exam = ch.exam;
          chain(chn, ch.topics);
        });
      });
    });
    var cursor = 0, maxCol = 0;
    (function place(n) {
      if (n.kind === "chapter") {
        var tops = n.tops, nb = Math.ceil(tops.length / R), r = mulberry32(hash32(n.id));
        tops.forEach(function (t, i) {
          var b = Math.floor(i / R), p = i % R, col = b % 2 === 0 ? p : R - 1 - p;   // odd rows run right to left
          t.band = b; t.col = col; maxCol = Math.max(maxCol, col);
          t.x = TOP.x0 + col * TOP.step + PAD;
          t.cy = cursor + b * BAND + BAND / 2 + (Math.floor(r() * 3) - 1) * WIG;
          t.y0 = t.cy - t.h / 2; t.y1 = t.cy + t.h / 2;
        });
        n.cy = cursor + BAND / 2; n.y0 = cursor; n.y1 = cursor + nb * BAND;
        cursor += nb * BAND + GAP.chapter;
        return;
      }
      n.children.forEach(place);
      var a = n.children[0], z = n.children[n.children.length - 1];
      n.cy = (a.cy + z.cy) / 2; n.y0 = a.y0; n.y1 = z.y1;
      cursor += GAP[n.kind] || 0;
    })(root);
    nodes.forEach(function (n) { n.cy += PAD; n.y0 += PAD; n.y1 += PAD; n.top = n.cy - n.h / 2; });
    W = TOP.x0 + maxCol * TOP.step + TOP.w + PAD * 2;
    H = cursor + PAD * 2;
    nodes.forEach(function (n) {                   // the line into each box, as a list of corner points
      if (!n.parent) return;
      var p = n.parent, pts, topics = n.kind === "topic" && p.kind === "topic";
      if (topics && n.band !== p.band) {           // the strand turns to the next row: straight down
        var cx = p.x + p.w / 2; pts = [[cx, p.top + p.h], [cx, n.top]];
      } else {
        var back = topics && n.col < p.col;        // running right to left on an odd row
        var x1 = back ? p.x : p.x + p.w, x2 = back ? n.x + n.w : n.x, mx = Math.round((x1 + x2) / 2);
        pts = [[x1, p.cy], [mx, p.cy], [mx, n.cy], [x2, n.cy]];
      }
      n.pts = pts; n.len = 0; n.ex0 = n.ex1 = pts[0][0]; n.ey0 = n.ey1 = pts[0][1];
      for (var i = 1; i < pts.length; i++) {
        n.len += Math.abs(pts[i][0] - pts[i - 1][0]) + Math.abs(pts[i][1] - pts[i - 1][1]);
        n.ex0 = Math.min(n.ex0, pts[i][0]); n.ex1 = Math.max(n.ex1, pts[i][0]); n.ey0 = Math.min(n.ey0, pts[i][1]); n.ey1 = Math.max(n.ey1, pts[i][1]);
      }
    });
    (rawLinks || []).forEach(function (r) { var l = makeLink(r); if (l) { links.push(l); l.a.links.push(l); l.b.links.push(l); } });
  }

  // A related-topic line is a soft S-curve from the nearest side of box A to the nearest side of box B. It leaves each box
  // sideways (horizontal tangents). The four ways to join two boxes are tried and the one with the shortest sideways
  // distance wins; an S-curve is only allowed when B really lies on that side of A. A line never touches unlocking.
  function makeLink(r) {
    var a = byId[r.a], b = byId[r.b];
    if (!a || !b || a === b || a.kind !== "topic" || b.kind !== "topic") return null;
    var best = null, ways = [[1, -1], [-1, 1], [1, 1], [-1, -1]];
    ways.forEach(function (w) {
      var xa = w[0] > 0 ? a.x + a.w : a.x, xb = w[1] > 0 ? b.x + b.w : b.x, d = Math.abs(xa - xb);
      if (w[0] !== w[1] && (xb - xa) * w[0] < 0) return;       // an S-curve must go the way it leaves the box
      if (!best || d < best.d) best = { xa: xa, xb: xb, sa: w[0], sb: w[1], d: d };
    });
    var off = Math.max(120, 0.4 * best.d), l = {
      a: a, b: b, kind: r.kind === "next" ? "next" : "related", why: r.why || "", t: 0, mark: 0, far: Math.abs(b.cy - a.cy) > FAR,
      x0: best.xa, y0: a.cy, x1: best.xb, y1: b.cy, cx0: best.xa + best.sa * off, cx1: best.xb + best.sb * off
    };
    l.bx0 = Math.min(l.x0, l.x1, l.cx0, l.cx1) - 10; l.bx1 = Math.max(l.x0, l.x1, l.cx0, l.cx1) + 10;     // box around the curve, for culling
    l.by0 = Math.min(l.y0, l.y1) - 10; l.by1 = Math.max(l.y0, l.y1) + 10;
    return l;
  }

  /* ---------- text on the boxes ---------- */
  function fontOf(n) { var L = LOOK[n.kind]; return L.font + " " + (L.dsp ? T.display : T.body); }
  function fitText(text, maxW) {
    if (ctx.measureText(text).width <= maxW) return text;
    var lo = 0, hi = text.length;
    while (lo < hi) { var mid = (lo + hi + 1) >> 1; if (ctx.measureText(text.slice(0, mid).replace(/\s+$/, "") + "\u2026").width <= maxW) lo = mid; else hi = mid - 1; }
    return text.slice(0, lo).replace(/\s+$/, "") + "\u2026";
  }
  function computeLabels() {                       // text width never changes with zoom, so this is done once (and when fonts arrive)
    nodes.forEach(function (n) {
      ctx.font = fontOf(n);
      var padL = LOOK[n.kind].padX;
      var tag = n.exam !== "both" ? 44 : 8;
      n.label = fitText(n.name, n.w - padL - tag);
      if (n.exam !== "both") { ctx.font = "700 10px " + T.body; n.tagW = ctx.measureText(n.exam === "adv" ? "Adv" : "Main").width + 10; }
      refreshMeta(n);
    });
  }
  function refreshMeta(n) {
    if (n.kind === "topic") {
      var s = state[n.id];
      if (s) {
        n.q = s.questions + " Qs"; n.lv = LEVEL_NAMES[s.level];
        ctx.font = "700 11.5px " + T.body; n.qW = ctx.measureText(n.q).width;
        ctx.font = "700 10.5px " + T.body; n.lvW = ctx.measureText(n.lv).width;
      }
    } else {
      n.cnt = n.kind === "root" ? n.done + " of " + n.total + " topics unlocked" : n.done + "/" + n.total + " topics";
    }
  }

  /* ---------- who is lit, counts ---------- */
  function recount() {
    for (var i = nodes.length - 1; i >= 0; i--) {  // a box is created after the box it hangs from, so children come first here
      var n = nodes[i], t = 0, d = 0, any = false;
      for (var j = 0; j < n.children.length; j++) { var c = n.children[j]; t += c.total; d += c.done; any = any || c.any; }
      if (n.kind === "topic") {
        n.own = !!state[n.id]; n.lit = n.own; n.total = t + 1; n.done = d + (n.own ? 1 : 0); n.any = n.own || any;
      } else {
        n.total = t; n.done = d; n.any = any; n.lit = n.kind === "root" || any;
      }
    }
  }

  /* ---------- tiny animation engine: tween(object, property, target, ms) ---------- */
  var tweens = [], raf = 0;
  function easeIO(u) { return u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2; }
  function findTween(o, p) { for (var i = 0; i < tweens.length; i++) if (tweens[i].o === o && tweens[i].p === p) return tweens[i]; return null; }
  function dropTween(o, p) { for (var i = tweens.length - 1; i >= 0; i--) if (tweens[i].o === o && tweens[i].p === p) { var tw = tweens.splice(i, 1)[0]; tw.res(); } }
  function tween(o, p, to, ms) {
    dropTween(o, p);
    return new Promise(function (res) { tweens.push({ o: o, p: p, from: o[p], to: to, ms: ms, t0: performance.now(), res: res }); requestDraw(); });
  }
  function tickTweens(now) {
    for (var i = tweens.length - 1; i >= 0; i--) {
      var tw = tweens[i], u = Math.min(1, Math.max(0, (now - tw.t0) / tw.ms));
      tw.o[tw.p] = u >= 1 ? tw.to : tw.from + (tw.to - tw.from) * easeIO(u);
      if (u >= 1) { tweens.splice(i, 1); tw.res(); }
    }
    return tweens.length > 0;
  }
  function setProp(n, p, v, animated, ms) {
    var tw = findTween(n, p);
    if (tw ? tw.to === v : n[p] === v) return;
    if (animated) tween(n, p, v, ms || 450); else { dropTween(n, p); n[p] = v; }
  }
  // after any change of state: recount, then bring every box and line to where it should be
  function sync(animated) {
    recount();
    for (var i = 0; i < nodes.length; i++) {
      var n = nodes[i];
      setProp(n, "t", n.lit ? 1 : 0, animated);
      if (n.parent) setProp(n, "ep", (n.lit && n.parent.lit) ? 1 : 0, animated);   // a line is lit only when BOTH ends are
      refreshMeta(n);
    }
    requestDraw();
  }

  /* ---------- drawing ---------- */
  function requestDraw() { if (!raf) raf = requestAnimationFrame(frame); }
  function frame(now) {
    raf = 0;
    var more = tickTweens(now);
    draw();
    if (more) raf = requestAnimationFrame(frame);
  }

  function rr(x, y, w, h, r) {
    ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }
  function addPath(n, f) {                          // the line, up to the fraction f of its length
    var pts = n.pts, d = f * n.len;
    ctx.moveTo(pts[0][0], pts[0][1]);
    for (var i = 1; i < pts.length; i++) {
      var ax = pts[i - 1][0], ay = pts[i - 1][1], bx = pts[i][0], by = pts[i][1], l = Math.abs(bx - ax) + Math.abs(by - ay);
      if (d >= l) { ctx.lineTo(bx, by); d -= l; } else { var u = l ? d / l : 0; ctx.lineTo(ax + (bx - ax) * u, ay + (by - ay) * u); return; }
    }
  }

  function draw() {
    var k = view.k;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.setTransform(DPR * k, 0, 0, DPR * k, DPR * view.x, DPR * view.y);
    var x0 = -view.x / k, y0 = -view.y / k, x1 = x0 + vw / k, y1 = y0 + vh / k;
    drawGrid(x0, y0, x1, y1, k);
    drawLinks(x0, y0, x1, y1, k);                  // behind the strand lines and the boxes
    drawEdges(x0, y0, x1, y1, k);
    var late = [];
    for (var i = 0; i < nodes.length; i++) {
      var n = nodes[i];
      if (n.x > x1 || n.x + n.w < x0 || n.top > y1 || n.top + n.h < y0) continue;
      if (n.pop < 1) { late.push(n); continue; }   // a box that is popping open is drawn last, on top
      drawNode(n, k);
    }
    for (var j = 0; j < late.length; j++) drawNode(late[j], k);
    var z = Math.round(k * 100) + "%", zl = $("stZoom");
    if (zl.textContent !== z) zl.textContent = z;
  }

  function drawGrid(x0, y0, x1, y1, k) {             // a faint blueprint grid, it moves with the tree
    if (k < 0.18) return;
    var s = 120;
    ctx.save(); ctx.globalAlpha = 0.07; ctx.strokeStyle = T.muted; ctx.lineWidth = 1 / k; ctx.beginPath();
    for (var x = Math.floor(x0 / s) * s; x <= x1; x += s) { ctx.moveTo(x, y0); ctx.lineTo(x, y1); }
    for (var y = Math.floor(y0 / s) * s; y <= y1; y += s) { ctx.moveTo(x0, y); ctx.lineTo(x1, y); }
    ctx.stroke(); ctx.restore();
  }

  function drawEdges(x0, y0, x1, y1, k) {
    var lw = clamp(1.5 / k, 1.5, 36), vis = [], i, n;
    for (i = 0; i < nodes.length; i++) {
      n = nodes[i]; if (!n.parent) continue;
      if (n.ex1 < x0 || n.ex0 > x1 || n.ey1 < y0 || n.ey0 > y1) continue;
      vis.push(n);
    }
    ctx.save(); ctx.lineJoin = "round"; ctx.lineCap = "butt";
    ctx.globalAlpha = 0.85; ctx.strokeStyle = T.border; ctx.lineWidth = lw;       // grey dashed: not lit
    ctx.setLineDash(k >= 0.2 ? [4 * lw, 3 * lw] : []);
    ctx.beginPath(); for (i = 0; i < vis.length; i++) addPath(vis[i], 1); ctx.stroke();
    ctx.setLineDash([]); ctx.globalAlpha = 1; ctx.lineWidth = lw * 1.5;             // solid, in the class colour: lit
    ["11", "12"].forEach(function (cls) {
      ctx.strokeStyle = T.hue[cls].a; ctx.beginPath();
      for (var j = 0; j < vis.length; j++) if (vis[j].cls === cls && vis[j].ep > 0) addPath(vis[j], Math.min(1, vis[j].ep));
      ctx.stroke();
    });
    ctx.restore();
  }

  /* ---------- related-topic lines ---------- */
  var noHover = window.matchMedia && window.matchMedia("(hover: none)").matches;   // phones: the tapped topic counts
  function drawLinks(x0, y0, x1, y1, k) {
    stamp++;
    var h = hover || (noHover ? cur || pick : null);
    if (k < 0.1 || !h || h.kind !== "topic" || !h.links.length) return;
    var lw = clamp(1.5 / k, 1.5, 36);
    ctx.save(); ctx.lineWidth = lw * 1.3; ctx.globalAlpha = 0.9; ctx.strokeStyle = T.hue[h.cls].a; ctx.beginPath();
    h.links.forEach(function (l) {
      (l.a === h ? l.b : l.a).relMark = stamp;
      ctx.moveTo(l.x0, l.y0); ctx.bezierCurveTo(l.cx0, l.y0, l.cx1, l.y1, l.x1, l.y1);
    });
    ctx.stroke(); ctx.restore();
  }

  function drawLock(n) {
    var L = LOOK[n.kind], u = n.lit ? n.lockT : 0, rot = 0, dy = 0, a = 1;     // the lock shakes, then flies up and fades
    if (u > 0) {
      if (u < 0.2) rot = -22 * u / 0.2; else if (u < 0.4) rot = -22 + 40 * (u - 0.2) / 0.2; else if (u < 0.6) rot = 18 - 30 * (u - 0.4) / 0.2;
      else { var v = (u - 0.6) / 0.4; rot = -12 + 37 * v; dy = -14 * v * L.lock; a = 1 - v; }
    }
    ctx.save(); ctx.globalAlpha = a; ctx.translate(n.x + n.w - 16 * L.lock, n.top + n.h - L.bar - 13 * L.lock + dy);
    ctx.rotate(rot * Math.PI / 180); ctx.scale(L.lock, L.lock);
    ctx.strokeStyle = T.muted; ctx.lineWidth = 1.6; ctx.lineJoin = "round";
    rr(-5, -1, 10, 8, 1.5); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(-3, -1); ctx.lineTo(-3, -3); ctx.arc(0, -3, 3, Math.PI, 0); ctx.lineTo(3, -1); ctx.stroke();
    ctx.restore();
  }

  function drawNode(n, k) {
    var x = n.x, y = n.top, w = n.w, h = n.h, t = n.t, topic = n.kind === "topic";
    var H = T.hue[n.cls], s = topic ? state[n.id] : null, lv = s ? s.level : "basic";
    var mastered = topic && n.lit && lv === "mastered";

    if (k < (topic ? 0.12 : n.kind === "chapter" ? 0.08 : 0.04)) {   // far away: plain blocks, the shape of your progress
      ctx.fillStyle = T.border; ctx.globalAlpha = 0.55; ctx.fillRect(x, y, w, h);
      if (t > 0) { ctx.globalAlpha = t * (topic ? (lv === "basic" ? 0.55 : lv === "intermediate" ? 0.75 : 1) : 0.6); ctx.fillStyle = H.a; ctx.fillRect(x, y, w, h); }
      ctx.globalAlpha = 1; return;
    }

    var popping = n.pop < 1;
    if (popping) {                                    // the unlock moment: the box swells, then settles, with a glow
      var sc = 1 + 0.07 * Math.sin(Math.min(1, n.pop * 1.8) * Math.PI);
      ctx.save(); ctx.translate(x + w / 2, y + h / 2); ctx.scale(sc, sc); ctx.translate(-(x + w / 2), -(y + h / 2));
      ctx.shadowColor = H.a; ctx.shadowBlur = 40 * (1 - n.pop) * DPR;
    }
    var bw = Math.max(1, 1.2 / k), upper = !topic;
    rr(x, y, w, h, LOOK[n.kind].r);
    ctx.fillStyle = rgba(T.bgRgb, 0.78); ctx.fill();
    if (t > 0) {
      ctx.globalAlpha = t;
      ctx.fillStyle = mastered ? H.a : rgba(H.rgb, topic ? ALPHA[lv] : (n.kind === "root" ? 0.2 : 0.12));
      if (mastered && !popping && k >= 0.3) { ctx.shadowColor = H.a; ctx.shadowBlur = 14 * DPR; }
      ctx.fill(); ctx.globalAlpha = 1;
      if (!popping) ctx.shadowBlur = 0;
    }
    if (t < 1) {                                      // locked: dashed grey border
      ctx.globalAlpha = 1 - t; ctx.strokeStyle = T.border; ctx.lineWidth = bw;
      if (k >= 0.25) ctx.setLineDash([4, 3]);
      ctx.stroke(); ctx.setLineDash([]);
    }
    if (t > 0) {                                      // unlocked: solid accent border
      ctx.globalAlpha = t; ctx.strokeStyle = (topic && lv !== "basic") ? H.a : rgba(H.rgb, 0.8);
      ctx.lineWidth = bw * ((upper && n.kind !== "chapter") ? 2 : 1); ctx.stroke();
    }
    ctx.globalAlpha = 1; ctx.shadowBlur = 0;
    if (n === hover) { ctx.strokeStyle = rgba(H.rgb, 0.95); ctx.lineWidth = bw * 1.4; ctx.stroke(); }
    else if (n.relMark === stamp) { ctx.strokeStyle = rgba(H.rgb, 0.55); ctx.lineWidth = bw * 1.3; ctx.stroke(); }   // other end of a highlighted line

    if (!(topic && k < 0.28)) {                       // text (topics hide theirs a bit earlier: too small to read)
      var L = LOOK[n.kind], on = t > 0.5, ink = on ? (mastered ? T.bg : T.text) : (n === hover ? T.text : T.muted);
      ctx.textBaseline = "alphabetic"; ctx.fillStyle = ink; ctx.font = fontOf(n);
      ctx.fillText(n.label, x + L.padX, y + L.nameY);
      if (n.exam !== "both") {                        // small "Adv" / "Main" tag in the corner
        var tg = n.exam === "adv" ? "Adv" : "Main";
        ctx.font = "700 10px " + T.body; ctx.globalAlpha = 0.9; ctx.strokeStyle = mastered ? T.bg : T.border; ctx.lineWidth = bw;
        rr(x + w - 8 - n.tagW, y + 5, n.tagW, 15, 3); ctx.stroke();
        ctx.fillText(tg, x + w - 8 - n.tagW + 5, y + 16); ctx.globalAlpha = 1;
      }
      if (topic) {
        var my = y + L.metaY;
        if (!n.lit) { ctx.font = "500 11.5px " + T.body; ctx.fillText("Click to unlock", x + L.padX, my); }
        else {
          ctx.font = "700 11.5px " + T.body; ctx.fillText(n.q, x + L.padX, my);
          var px = x + L.padX + n.qW + 9; ctx.font = "700 10.5px " + T.body;
          ctx.strokeStyle = ink; ctx.lineWidth = bw; rr(px, my - 11, n.lvW + 12, 15, 3); ctx.stroke();
          ctx.fillText(n.lv, px + 6, my);
        }
      } else {
        ctx.font = L.meta + " " + T.body; ctx.fillText(n.cnt, x + L.padX, y + L.metaY);
        ctx.fillStyle = rgba(H.rgb, 0.14); ctx.fillRect(x, y + h - L.bar, w, L.bar);
        ctx.fillStyle = H.a; ctx.fillRect(x, y + h - L.bar, n.total ? w * n.done / n.total : 0, L.bar);
      }
      if (n.kind !== "root" && (!n.lit || n.lockT < 1) && k * L.lock >= 0.35) drawLock(n);
    }
    if (popping) { ctx.restore(); ctx.shadowBlur = 0; }
  }

  /* ---------- the camera ---------- */
  var anim = 0;
  function measure() {
    var top = document.querySelector(".topbar");
    if (top) page.style.setProperty("--st-top", Math.round(top.getBoundingClientRect().height) + "px");
    var r = viewport.getBoundingClientRect(); vw = r.width; vh = r.height;
    DPR = Math.min(window.devicePixelRatio || 1, 2.5);
    canvas.width = Math.max(1, Math.round(vw * DPR)); canvas.height = Math.max(1, Math.round(vh * DPR));
    canvas.style.width = vw + "px"; canvas.style.height = vh + "px";
    if (W && H) minK = Math.max(0.01, Math.min(vw / W, vh / H) * 0.7);
  }
  function applyView() {
    view.k = clamp(view.k, minK, MAXK);
    view.x = clamp(view.x, 120 - W * view.k, vw - 120);
    view.y = clamp(view.y, 120 - H * view.k, vh - 120);
    requestDraw();
  }
  function viewTo(cx, cy, k, ms) {                  // put the world point (cx, cy) in the middle of the screen
    cancelAnimationFrame(anim);
    return new Promise(function (resolve) {
      k = clamp(k, minK, MAXK);
      if (!ms) { view.k = k; view.x = vw / 2 - cx * k; view.y = vh / 2 - cy * k; applyView(); resolve(); return; }
      var k0 = view.k, c0x = (vw / 2 - view.x) / k0, c0y = (vh / 2 - view.y) / k0, t0 = performance.now();
      (function step(now) {
        var t = Math.min(1, (now - t0) / ms), e = easeIO(t);
        var kk = k0 * Math.pow(k / k0, e), x = c0x + (cx - c0x) * e, y = c0y + (cy - c0y) * e;
        view.k = kk; view.x = vw / 2 - x * kk; view.y = vh / 2 - y * kk; applyView();
        if (t < 1) anim = requestAnimationFrame(step); else resolve();
      })(t0);
    });
  }
  function fitBox(x0, y0, x1, y1, ms, maxK) {
    var pad = 40, k = Math.min((vw - 2 * pad) / (x1 - x0), (vh - 2 * pad) / (y1 - y0), maxK || 1.6);
    return viewTo((x0 + x1) / 2, (y0 + y1) / 2, k, ms);
  }
  function fitAll(ms) { return fitBox(0, 0, W, H, ms); }
  function fitNode(n, ms) { return fitBox(n.x - 20, n.y0 - 20, W - PAD, n.y1 + 20, ms, 1.1); }
  function goTo(n, ms) {                            // a readable view that starts at one subject (its box on the left of the screen)
    var small = vw < 700, k = small ? 0.75 : 0.8, lead = small ? 14 : 24;
    var anchor = small && n.children.length ? n.children[0] : n;   // on a phone start at its first chapter: the subject box alone fills the screen
    return viewTo(anchor.x - lead / k + vw / (2 * k), n.cy, k, ms);
  }
  function focusNode(n, k, ms) {                    // bring one box to the left part of the screen, leaving room for the panel
    var small = vw < 700, kk = clamp(k, minK, MAXK);
    return viewTo(n.x + n.w / 2 + (vw * (small ? 0 : 0.14)) / kk, n.cy + (small ? vh * 0.2 / kk : 0), kk, ms);
  }
  function zoomAt(px, py, f) {
    var nk = clamp(view.k * f, minK, MAXK); f = nk / view.k;
    view.x = px - (px - view.x) * f; view.y = py - (py - view.y) * f; view.k = nk; applyView();
  }
  function zoomAnimAt(px, py, f, ms) {
    var nk = clamp(view.k * f, minK, MAXK), r = nk / view.k;
    var nx = px - (px - view.x) * r, ny = py - (py - view.y) * r;
    return viewTo((vw / 2 - nx) / nk, (vh / 2 - ny) / nk, nk, ms);
  }

  /* ---------- finding the box under the mouse or finger ---------- */
  // screen point -> world point is one formula, and drawing uses the very same transform, so they cannot drift apart.
  // A little slop around each box helps small targets when zoomed out, or on touch screens.
  function hitAt(sx, sy, touch) {
    var wx = (sx - view.x) / view.k, wy = (sy - view.y) / view.k, slop = (touch ? 10 : 5) / view.k, best = null, bd = Infinity;
    for (var i = nodes.length - 1; i >= 0; i--) {
      var n = nodes[i];
      var dx = Math.max(n.x - wx, 0, wx - (n.x + n.w)), dy = Math.max(n.top - wy, 0, wy - (n.top + n.h));
      if (dx === 0 && dy === 0) return n;
      if (dx <= slop && dy <= slop) { var d = dx * dx + dy * dy; if (d < bd) { bd = d; best = n; } }
    }
    return best;
  }
  function screenRect(n) { return { left: view.x + n.x * view.k, top: view.y + n.top * view.k, width: n.w * view.k, height: n.h * view.k }; }

  /* ---------- floating things next to a box: the edit panel and the "previous topic?" question ---------- */
  function placeFloat(el, n) {
    if (window.innerWidth < 700) { el.style.left = el.style.top = ""; return; }
    var r = screenRect(n), pw = el.offsetWidth, ph = el.offsetHeight;
    var left = r.left + r.width + 14; if (left + pw > vw - 10) left = r.left - pw - 14;
    el.style.left = clamp(left, 10, vw - pw - 10) + "px";
    el.style.top = clamp(r.top + r.height / 2 - ph / 2, 10, vh - ph - 10) + "px";
  }
  function showTip(n, e) {
    if (!n || n.label === n.name || (n.kind !== "topic" && n.kind !== "chapter")) { tipEl.hidden = true; return; }
    tipEl.textContent = n.name; tipEl.hidden = false;
    var r = viewport.getBoundingClientRect();
    tipEl.style.left = clamp(e.clientX - r.left + 14, 6, vw - tipEl.offsetWidth - 6) + "px";
    tipEl.style.top = clamp(e.clientY - r.top + 18, 6, vh - tipEl.offsetHeight - 6) + "px";
  }
  function closeAll() { closePanel(); hideAsk(); tipEl.hidden = true; if (pick) { pick = null; requestDraw(); } }

  /* ---------- the edit panel ---------- */
  var saveTimer = 0, saveChain = Promise.resolve(), pending = null;
  function setStatus(text, bad) { var s = $("pStatus"); s.textContent = text; s.classList.toggle("bad", !!bad); }
  function crumb(n) {
    var parts = [], m = n.up;
    while (m && m.kind !== "root") { parts.unshift(m.name); m = m.up; }
    return parts.join(" \u203A ");
  }
  function openPanel(n) {
    cur = n; var s = state[n.id];
    panel.dataset.cls = n.cls;
    $("pCrumb").textContent = crumb(n);
    $("pName").textContent = n.name;
    var tag = $("pTag");
    tag.hidden = n.exam === "both"; tag.textContent = n.exam === "adv" ? "JEE Advanced only" : n.exam === "main" ? "JEE Main only" : "";
    $("pQs").value = s.questions;
    var btns = panel.querySelectorAll(".st-levels button");
    for (var i = 0; i < btns.length; i++) btns[i].setAttribute("aria-checked", String(btns[i].dataset.level === s.level));
    setStatus(""); resetRelock();
    try { fillRelated(n); } catch (e) { $("pRel").hidden = true; console.error(e); }   // decoration must never stop the panel
    panel.hidden = false; placeFloat(panel, n); requestDraw();       // the lines of this topic turn bright
  }
  // "Related topics": up to 4 names with a one-line reason. A click flies there and shows that topic's lines.
  function fillRelated(n) {
    var box = $("pRel"), list = $("pRelList"), shown = 0;
    list.textContent = "";
    n.links.forEach(function (l) {
      if (l.kind !== "related" || shown >= 4) return;
      var o = l.a === n ? l.b : l.a, li = document.createElement("li"), b = document.createElement("button"), r = document.createElement("span");
      b.type = "button"; b.textContent = o.name; b.title = crumb(o); r.textContent = l.why; r.className = "st-rel-why";
      b.appendChild(r);
      b.addEventListener("click", function () { closeAll(); pick = o; requestDraw(); focusNode(o, Math.max(view.k, 0.9), 600); });
      li.appendChild(b); list.appendChild(li); shown++;
    });
    box.hidden = shown === 0;
  }
  function closePanel() {
    if (panel.hidden) return;
    flushSave(); panel.hidden = true; cur = null; resetRelock(); requestDraw();
  }
  // saving: the change shows at once; the server call follows (typing waits a moment so every digit is not a request)
  function queueSave(n, patch, now) {
    pending = pending && pending.n === n ? { n: n, patch: Object.assign(pending.patch, patch) } : { n: n, patch: patch };
    setStatus("Saving...");
    clearTimeout(saveTimer);
    if (now) flushSave(); else saveTimer = setTimeout(flushSave, 450);
  }
  function flushSave() {
    clearTimeout(saveTimer);
    if (!pending) return;
    var job = pending; pending = null;
    saveChain = saveChain.then(function () {
      return api("POST", nodeUrl(job.n.id), job.patch).then(function () {
        if (cur === job.n && !pending) setStatus("Saved");
      }).catch(function (err) {
        if (cur === job.n) setStatus("Not saved", true);
        toast(problem(err, "save that"));
      });
    });
  }
  function edit(n, patch, now) {
    var s = state[n.id]; if (!s) return;
    s.touched = true;
    if (patch.questions !== undefined) s.questions = patch.questions;
    if (patch.level !== undefined) s.level = patch.level;
    refreshMeta(n); requestDraw();
    queueSave(n, patch, now);
  }
  function readQuestions() {
    var v = $("pQs").value.trim(); if (v === "") return null;
    var q = Math.floor(Number(v)); if (!isFinite(q)) return null;
    return clamp(q, 0, questionsMax);
  }
  var relockTimer = 0;
  function resetRelock() { var b = $("pRelock"); b.classList.remove("sure"); b.textContent = "Relock this skill"; clearTimeout(relockTimer); }
  function relock(n) {
    flushSave();
    var prev = state[n.id]; delete state[n.id];
    closePanel(); sync(true);                      // its lines draw back by themselves
    saveChain = saveChain.then(function () { return api("DELETE", nodeUrl(n.id)); }).catch(function (err) {
      state[n.id] = prev; sync(true); toast(problem(err, "relock that"));
    });
  }

  /* ---------- unlocking ---------- */
  // The lines draw down from the nearest lit box and each box pops open. If the topic is chained behind a topic that is
  // NOT unlocked (skipLine), the box lights up but no line is drawn into it. The line appears later, when the
  // topic before it gets unlocked.
  function litNow(c) {
    c.lit = true; c.pop = 0; c.lockT = 0; refreshMeta(c);
    tween(c, "t", 1, 500); tween(c, "pop", 1, 650); tween(c, "lockT", 1, 550);
  }
  async function unlock(n, skipLine) {
    busy = true; closeAll();
    var chain = [];
    for (var m = n.up; m && !m.lit; m = m.up) chain.unshift(m);   // class, subject, chapter: only those that are still dark
    var fresh = state[n.id] = { questions: 0, level: "basic" };
    var failed = null;
    var post = api("POST", nodeUrl(n.id), {}).then(function (j) {
      if (!j || !j.node || state[n.id] !== fresh || fresh.touched) return;   // never overwrite what was typed meanwhile
      fresh.questions = j.node.questions; fresh.level = j.node.level;
      refreshMeta(n); requestDraw();
      if (cur === n) openPanel(n);
    }).catch(function (e) { failed = e; });
    saveChain = saveChain.then(function () { return post; });     // edits and relock are sent after the unlock
    for (var i = 0; i < chain.length; i++) {
      await tween(chain[i], "ep", 1, 380);
      litNow(chain[i]); await sleep(110);
    }
    if (!skipLine && (n.parent.kind !== "topic" || n.parent.lit)) await tween(n, "ep", 1, 900);
    litNow(n); await sleep(380);
    sync(true); busy = false;                      // also draws the line into a box that was unlocked before this one
    if (!failed) openPanel(n);                     // as soon as the line arrives, without waiting for the server
    await post;
    if (failed && state[n.id] === fresh) {
      if (cur === n) { pending = null; clearTimeout(saveTimer); closePanel(); }
      delete state[n.id];
      chain.concat(n).forEach(function (c) { dropTween(c, "pop"); dropTween(c, "lockT"); c.pop = 1; c.lockT = 1; });
      sync(true); toast(problem(failed, "unlock that"));
    }
  }

  function askPrev(n) {
    asking = n; askEl.dataset.cls = n.cls; $("aPrev").textContent = n.parent.name;
    askEl.hidden = false; placeFloat(askEl, n);
  }
  function hideAsk() { if (askEl.hidden) return; askEl.hidden = true; asking = null; }

  /* ---------- clicks on boxes ---------- */
  function onScreen(n) {
    var r = screenRect(n);
    return r.left > 20 && r.left + r.width < vw - 20 && r.top > 20 && r.top + r.height < vh - 20;
  }
  async function tapNode(n) {
    if (busy) return;
    closeAll();
    if (n.kind !== "topic") { fitNode(n, 600); return; }
    var moved = view.k < 0.55 || !onScreen(n);                   // too small to read, or off screen: fly to it first
    if (moved) await focusNode(n, Math.max(view.k, 0.9), 450);
    if (state[n.id]) { if (!moved) await focusNode(n, view.k, 220); openPanel(n); }
    else if (n.parent.kind === "topic" && !n.parent.lit) askPrev(n);   // chained behind a topic that is not unlocked
    else unlock(n, false);
  }

  /* ---------- mouse, touch and keyboard ---------- */
  ["pointerdown", "wheel", "keydown"].forEach(function (t) { page.addEventListener(t, function () { intro = false; }, { capture: true, passive: true }); });
  var ptrs = new Map(), drag = null, pinch = null, lastTap = null;
  function pid(e) { return e.pointerId === undefined ? 0 : e.pointerId; }
  function rel(e) { var r = viewport.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; }
  function isTouch(e) { return e.pointerType === "touch" || e.pointerType === "pen"; }

  viewport.addEventListener("pointerdown", function (e) {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    ptrs.set(pid(e), { x: e.clientX, y: e.clientY });
    if (ptrs.size === 1) drag = { id: pid(e), sx: e.clientX, sy: e.clientY, vx: view.x, vy: view.y, moved: false };
    else if (ptrs.size === 2) {
      drag = null; var p = Array.from(ptrs.values());
      pinch = { d: Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y) || 1, cx: (p[0].x + p[1].x) / 2, cy: (p[0].y + p[1].y) / 2 };
      closeAll(); cancelAnimationFrame(anim);
    }
    try { viewport.focus({ preventScroll: true }); } catch (err) {}
  });
  viewport.addEventListener("pointermove", function (e) {
    if (!ptrs.has(pid(e))) {                                        // no button down: just hovering
      if (!isTouch(e) && !busy) {
        var p0 = rel(e), h = hitAt(p0.x, p0.y, false);
        if (h !== hover) { hover = h; viewport.style.cursor = h ? "pointer" : ""; showTip(h, e); requestDraw(); }
      }
      return;
    }
    ptrs.set(pid(e), { x: e.clientX, y: e.clientY });
    if (pinch && ptrs.size >= 2) {
      var p = Array.from(ptrs.values()), d = Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y) || 1;
      var cx = (p[0].x + p[1].x) / 2, cy = (p[0].y + p[1].y) / 2, r = viewport.getBoundingClientRect();
      view.x += cx - pinch.cx; view.y += cy - pinch.cy;
      zoomAt(cx - r.left, cy - r.top, d / pinch.d);
      pinch.d = d; pinch.cx = cx; pinch.cy = cy;
    } else if (drag && pid(e) === drag.id) {
      var dx = e.clientX - drag.sx, dy = e.clientY - drag.sy;
      if (!drag.moved && Math.hypot(dx, dy) > 5) {
        drag.moved = true; cancelAnimationFrame(anim); closeAll(); hover = null;
        try { viewport.setPointerCapture(e.pointerId); } catch (err) {}
        viewport.classList.add("grabbing");
      }
      if (drag.moved) { view.x = drag.vx + dx; view.y = drag.vy + dy; applyView(); }
    }
  });
  function endPointer(e) {
    ptrs.delete(pid(e));
    if (drag && pid(e) === drag.id) {
      var d = drag; drag = null; viewport.classList.remove("grabbing");
      if (!d.moved && e.type === "pointerup") {
        var p = rel(e), n = hitAt(p.x, p.y, isTouch(e));
        if (n) tapNode(n);
        else {
          closeAll();
          var now = performance.now();                              // double tap on empty space (touch): zoom in
          if (isTouch(e) && lastTap && now - lastTap.t < 320 && Math.hypot(p.x - lastTap.x, p.y - lastTap.y) < 30) { zoomAnimAt(p.x, p.y, 1.9, 280); lastTap = null; }
          else lastTap = { t: now, x: p.x, y: p.y };
        }
      }
    }
    if (ptrs.size < 2) pinch = null;
  }
  viewport.addEventListener("pointerup", endPointer);
  viewport.addEventListener("pointercancel", endPointer);
  viewport.addEventListener("pointerleave", function () { if (hover) { hover = null; tipEl.hidden = true; viewport.style.cursor = ""; requestDraw(); } });

  viewport.addEventListener("wheel", function (e) {
    e.preventDefault(); closeAll(); cancelAnimationFrame(anim);
    var dy = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1), p = rel(e);
    zoomAt(p.x, p.y, Math.exp(-dy * (e.ctrlKey ? 0.01 : 0.0018)));
  }, { passive: false });

  viewport.addEventListener("keydown", function (e) {
    var step = 90, handled = true;
    if (e.key === "ArrowLeft") view.x += step; else if (e.key === "ArrowRight") view.x -= step;
    else if (e.key === "ArrowUp") view.y += step; else if (e.key === "ArrowDown") view.y -= step;
    else if (e.key === "+" || e.key === "=") zoomAt(vw / 2, vh / 2, 1.25);
    else if (e.key === "-" || e.key === "_") zoomAt(vw / 2, vh / 2, 0.8);
    else if (e.key === "0") fitAll(500);
    else handled = false;
    if (handled) { e.preventDefault(); closeAll(); applyView(); }
  });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") closeAll(); });

  var resizeTimer = 0;
  function onResize() { measure(); applyView(); if (cur) placeFloat(panel, cur); if (asking) placeFloat(askEl, asking); requestDraw(); }
  if (window.ResizeObserver) new ResizeObserver(function () { clearTimeout(resizeTimer); resizeTimer = setTimeout(onResize, 30); }).observe(viewport);
  window.addEventListener("resize", onResize);

  // a theme change is one redraw: nothing else on this page has to re-style
  function onTheme() { readTheme(); if (nodes.length) computeLabels(); requestDraw(); }
  new MutationObserver(onTheme).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "class", "style"] });
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { if (nodes.length) { computeLabels(); requestDraw(); } });

  /* ---------- buttons ---------- */
  $("stIn").addEventListener("click", function () { closeAll(); zoomAnimAt(vw / 2, vh / 2, 1.4, 200); });
  $("stOut").addEventListener("click", function () { closeAll(); zoomAnimAt(vw / 2, vh / 2, 1 / 1.4, 200); });
  $("stFit").addEventListener("click", function () { closeAll(); fitAll(600); });
  $("stPanelClose").addEventListener("click", closePanel);
  $("pMinus").addEventListener("click", function (e) { stepQuestions(e.shiftKey ? -10 : -1); });
  $("pPlus").addEventListener("click", function (e) { stepQuestions(e.shiftKey ? 10 : 1); });
  function stepQuestions(d) {
    if (!cur) return;
    var have = readQuestions(), q = clamp((have === null ? state[cur.id].questions : have) + d, 0, questionsMax);
    $("pQs").value = q; edit(cur, { questions: q });
  }
  $("pQs").addEventListener("input", function () { var q = readQuestions(); if (cur && q !== null) edit(cur, { questions: q }); });
  $("pQs").addEventListener("blur", function () {
    if (!cur) return; var q = readQuestions();
    if (q === null) q = 0; $("pQs").value = q; if (q !== state[cur.id].questions) edit(cur, { questions: q });
  });
  $("pQs").addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); this.blur(); } });
  panel.querySelectorAll(".st-levels button").forEach(function (b) {
    b.addEventListener("click", function () {
      if (!cur) return;
      panel.querySelectorAll(".st-levels button").forEach(function (o) { o.setAttribute("aria-checked", String(o === b)); });
      edit(cur, { level: b.dataset.level }, true);
    });
  });
  $("pRelock").addEventListener("click", function () {
    var b = this;
    if (!cur) return;
    if (b.classList.contains("sure")) { relock(cur); return; }
    b.classList.add("sure"); b.textContent = "Click again to relock";
    clearTimeout(relockTimer); relockTimer = setTimeout(resetRelock, 3500);
  });
  // "Have you completed the previous topic?": the cross unlocks the box anyway (no line); "Show previous topic" flies there
  $("aGo").addEventListener("click", function () { var n = asking; hideAsk(); if (n && !busy) unlock(n, true); });
  $("aBack").addEventListener("click", function () { var n = asking; hideAsk(); if (n) focusNode(n.parent, Math.max(view.k, 0.9), 500); });

  /* ---------- go ---------- */
  function chips() {
    var wrap = $("stChips"), html = '<button type="button" data-go="all">Whole tree</button>';
    nodes.forEach(function (n) { if (n.kind === "subject") html += '<button type="button" data-cls="' + n.cls + '" data-go="' + esc(n.id) + '">' + esc(n.parent.name.replace("Class ", "")) + " " + esc(n.name) + "</button>"; });
    wrap.innerHTML = html;
    wrap.addEventListener("click", function (e) {
      var b = e.target.closest("button"); if (!b) return;
      closeAll();
      if (b.dataset.go === "all") fitAll(700); else goTo(byId[b.dataset.go], 700);
    });
  }

  var loaded = false;
  function load() {
    msgEl.hidden = false; msgEl.innerHTML = "<p>Loading your skill tree...</p>";
    return api("GET", API).then(function (j) {
      questionsMax = j.questions_max || questionsMax;
      $("pQs").max = questionsMax;
      Object.keys(j.progress).forEach(function (id) { state[id] = { questions: j.progress[id].questions, level: j.progress[id].level }; });
      build(j.tree, j.links); readTheme(); computeLabels(); if (!loaded) chips(); loaded = true;
      measure(); sync(false); fitAll(0);
      msgEl.hidden = true;
      // the first moment: the whole tree, then the camera drops into the start of it (any touch of the mouse stops this)
      var first = nodes.filter(function (n) { return n.kind === "subject"; })[0];
      // on a first visit the welcome note is open: wait until it is closed
      var note = $("stIntro");
      function drop() { setTimeout(function () { if (intro) goTo(first, 1600); }, 700); }
      if (note && note.open) note.addEventListener("close", drop, { once: true }); else drop();
    }).catch(function (err) {
      msgEl.innerHTML = "<p>" + esc(problem(err, "load your skill tree")) + '</p><button type="button" id="stRetry">Try again</button>';
      $("stRetry").addEventListener("click", load);
    });
  }

  body.classList.add("st-lock"); document.documentElement.classList.add("st-lock");
  readTheme(); measure();
  window.__skillTree = { nodes: function () { return nodes; }, state: state, view: view, hitAt: hitAt, screenRect: screenRect, links: function () { return links; }, stamp: function () { return stamp; }, draw: draw, size: function () { return { W: W, H: H }; } };   // used by the automatic tests
  load();
})();
