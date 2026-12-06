// count-reel.js  ->  static/js/count-reel.js
// Slot-machine reveal of the duel's question count (3, 4 or 5), during the "Get ready" countdown.
// Built like round-card.js: tied to the SERVER's clock. duel.js calls CountReel.tick() 5x a second
// with the exact seconds left until question 1. The reel is timed to END at END seconds before
// the start, so the plain "2, 1, Go!" is still visible afterwards and nothing is ever delayed.
//
//   countdown (10 s)
//   |--- V/S intro (~5 s) ---|---- reel (3 s) ----|-- 2 -- 1 -- Go! --|  -> question 1
//
// The server has already decided the count (state.total). This only REVEALS it: the reel spins,
// slows down, and lands on the real number, so it can never disagree with the duel.
(function () {
  "use strict";

  var MIN = 3, MAX = 5;     // the possible counts (MIN_QUESTIONS / MAX_QUESTIONS in app.py)
  var CYCLES = 7;           // how many times the 3-4-5 strip repeats: more = a longer spin
  var END = 3.0;            // the reel is gone when this many seconds are left (keep in sync with duel.js)
  var LEN = 3.0;            // length of the whole reel animation, in seconds
  var EARLY = 0.2;          // start this much early (tick runs every 0.2 s) and wait, so it ends on time
  var MIN_AVAIL = 1.4;      // less time than this left (a reload late in the countdown): skip it
  var playedKey = null;     // the duel we already decided about (one reel per duel)
  var tl = null;
  var pending = null;       // a waiting start (slower reels only)
  var el = null;

  function $(id) { return document.getElementById(id); }
  function sfx(kind) { if (typeof window.playSound === "function") window.playSound(kind); }

  function finish() {
    if (pending) { pending.kill(); pending = null; }
    if (tl) { tl.kill(); tl = null; }
    if (el) { el.hidden = true; el.classList.remove("landed"); }
  }

  function fill(strip) {
    var count = MAX - MIN + 1;
    strip.textContent = "";
    for (var i = 0; i < CYCLES * count; i++) {
      var d = document.createElement("div");
      d.className = "cr-n";
      d.textContent = String(MIN + (i % count));
      strip.appendChild(d);
    }
  }

  function build(total, reduced) {
    var stage = el.querySelector(".cr-stage");
    var win = el.querySelector(".cr-window");
    var strip = $("crStrip");
    var label = el.querySelector(".cr-label"), unit = el.querySelector(".cr-unit");
    var flash = el.querySelector(".cr-flash");

    fill(strip);
    // wipe whatever the last run left on the elements, so every run starts clean
    gsap.set([el, stage, win, strip, label, unit, flash], { clearProps: "all" });

    var count = MAX - MIN + 1;
    var row = (CYCLES - 1) * count + (total - MIN);       // the strip row that shows the real number
    var H = strip.firstChild.offsetHeight;                 // one digit's height in px
    var dist = row * H;

    var t = gsap.timeline({ paused: true, onComplete: finish });

    if (reduced) {
      // calm version: no spin. Fade in on the final number, hold, fade out.
      gsap.set(strip, { y: -dist });
      el.classList.add("landed");
      t.from(el, { opacity: 0, duration: 0.3 })
       .to(el, { opacity: 0, duration: 0.3 }, LEN - 0.3);
      return t;
    }

    // 0.00  overlay fades in, labels settle
    t.from(el, { opacity: 0, duration: 0.25, ease: "power1.out" }, 0)
     .from([label, unit], { opacity: 0, y: 12, duration: 0.3, ease: "power2.out" }, 0.05);

    // 0.25 - 2.35  the spin: fast at first, then slowing to a stop like a slot machine
    var lastRow = -1, lastTick = 0;
    t.call(function () { sfx("whoosh"); }, null, 0.25)
     .fromTo(strip, { y: 0 }, {
        y: -dist, duration: 2.1, ease: "power4.out",
        onUpdate: function () {
          var r = Math.round(-gsap.getProperty(strip, "y") / H);
          var now = performance.now();
          if (r !== lastRow && now - lastTick > 55) { lastRow = r; lastTick = now; sfx("tick"); }
          else if (r !== lastRow) { lastRow = r; }
        }
      }, 0.25)
     .fromTo(strip, { filter: "blur(5px)" }, { filter: "blur(0px)", duration: 1.2, ease: "power2.out" }, 0.25);

    // 2.35  LANDING: sound, flash, the window punches, a small shake
    t.call(function () { el.classList.add("landed"); sfx("land"); }, null, 2.35)
     .to(flash, { opacity: 0.35, duration: 0.04, ease: "none" }, 2.35)
     .to(flash, { opacity: 0, duration: 0.25, ease: "power2.out" }, 2.39)
     .fromTo(win, { scale: 1.12 }, { scale: 1, duration: 0.5, ease: "elastic.out(1, 0.5)" }, 2.35);

    var shake = gsap.timeline();
    shake.to(stage, { x: -7, y: 4, duration: 0.04 })
         .to(stage, { x: 6, y: -5, duration: 0.05 })
         .to(stage, { x: -3, y: 2, duration: 0.05 })
         .to(stage, { x: 0, y: 0, duration: 0.06 });
    t.add(shake, 2.35);

    // 2.75 - 3.00  fade out, the "2, 1, Go!" countdown is right behind
    t.to(el, { opacity: 0, duration: 0.25, ease: "power1.in" }, LEN - 0.25);

    return t;
  }

  // info: { key, total, slow? }   key = this duel (one reel per duel), total = the real question count,
  // slow = optional (doubles passes 1.5): the same reel, slower. 1v1 passes nothing and nothing changes.
  function tick(secondsLeft, info) {
    if (!info || info.key === playedKey) return;        // already shown (or skipped) for this duel
    var slow = info.slow > 1 ? info.slow : 1;
    var len = LEN * slow;                               // how long the reel really lasts
    if (secondsLeft > END + len + EARLY) return;        // the V/S intro is still running: wait
    playedKey = info.key;                               // decided now, even if we skip below
    var avail = secondsLeft - END;                      // time we have until the reel must be gone
    if (avail < MIN_AVAIL * slow) return;               // too late to show anything useful
    var total = info.total;
    if (!(total >= MIN && total <= MAX)) return;        // unexpected count: just skip the animation
    el = $("countReel");
    if (!el || typeof gsap === "undefined") return;     // no overlay / no GSAP: the plain countdown runs

    var reduced = false;                                  // the reel always plays in full: reduced-motion is ignored on purpose
    if (tl) { tl.kill(); tl = null; }
    el.classList.remove("landed");
    el.hidden = false;
    tl = build(total, reduced);
    if (slow === 1) {
      if (avail > LEN) tl.delay(avail - LEN);           // a hair early: wait, so it ends on the dot
      else tl.timeScale(LEN / avail);                   // a little late: play ALL beats, just faster
      tl.play();
    } else {
      var mine = tl;                                    // slower reel: stretch every beat by `slow`
      mine.timeScale(LEN / Math.min(avail, len));
      if (avail > len) {
        pending = gsap.delayedCall(avail - len, function () { pending = null; mine.play(); });
      } else {
        mine.play();
      }
    }
  }

  // the countdown is over (or we left it): make sure nothing is left on screen
  function end() { finish(); }

  window.CountReel = { tick: tick, end: end, END: END };
})();
