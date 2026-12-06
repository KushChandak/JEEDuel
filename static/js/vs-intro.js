// vs-intro.js  ->  static/js/vs-intro.js
// Cinematic V/S intro. It is tied to the SERVER's countdown: duel.js tells us how many seconds are
// left before question 1, so both players see the same frame at the same moment, and a page reload
// in the middle of the intro jumps to the right point instead of restarting.
//
//   countdown (COUNTDOWN_SECONDS in app.py = 12)
//   |--- V/S intro: 6s ---|-- question-count reel --|-- 2 · 1 · Go! --|
// Keep COUNTDOWN_SECONDS at least INTRO + TAIL (12) or the film is skipped (see start()).
(function () {
  "use strict";

  var INTRO = 6.0;          // length of the film; leaves a clean window for the question-count reel
  var TAIL = 6;             // V/S intro ends with 6 seconds left, before the 3-second question-count reel
  var started = false;      // play once per page load
  var tl = null;
  var pending = null;       // a waiting start (slower films only)
  var tailNow = TAIL;       // seconds left when the film must be gone (a slower film leaves more room for the reel)
  var el = null;

  function $(id) { return document.getElementById(id); }
  function sfx(kind) { if (typeof window.playSound === "function") window.playSound(kind); }

  function finish() {
    if (pending) { pending.kill(); pending = null; }
    if (tl) { tl.kill(); tl = null; }
    if (el) el.hidden = true;
  }

  function build(reduced) {
    var stage = el.querySelector(".vs-stage");
    var halfL = el.querySelector(".vs-half.l"), halfR = el.querySelector(".vs-half.r");
    var streaks = el.querySelector(".vs-streaks");
    var V = el.querySelector(".vs-v"), S = el.querySelector(".vs-s");
    var nameL = el.querySelector(".vs-name.l"), nameR = el.querySelector(".vs-name.r");
    var flash = el.querySelector(".vs-flash");
    var avL = nameL.querySelector(".av"), avR = nameR.querySelector(".av");
    var idL = nameL.querySelector(".vs-id"), idR = nameR.querySelector(".vs-id");
    var chipsL = nameL.querySelectorAll(".vs-chip"), chipsR = nameR.querySelectorAll(".vs-chip");
    var ids = [idL, idR];
    var chips = [].slice.call(chipsL).concat([].slice.call(chipsR));

    var t = gsap.timeline({ paused: true, onComplete: finish });

    if (reduced) {
      // calm background (OS "reduce motion" / "animation effects off"): fades only, no flying letters,
      // no flash, no shake. The profile slides below still play, they are slow and gentle.
      t.from(el, { opacity: 0, duration: 0.4 })
       .from([V, S], { opacity: 0, duration: 0.5 }, 0.3);
    } else {
      // 0.0  overlay in, diagonal halves slide in from the sides
      t.from(el, { opacity: 0, duration: 0.25, ease: "power1.out" }, 0)
       .from(halfL, { xPercent: -100, duration: 0.55, ease: "power3.out" }, 0)
       .from(halfR, { xPercent: 100, duration: 0.55, ease: "power3.out" }, 0)
       .fromTo(streaks, { x: 0 }, { x: -240, duration: INTRO, ease: "none" }, 0);

      // 0.3  V flies in from the bottom-left, S from the top-right, speeding up toward the impact
      t.fromTo(V,
          { x: "-70vw", y: "70vh", rotation: -18, scale: 1.7, skewX: -30, filter: "blur(10px)", opacity: 0 },
          { x: 0, y: 0, rotation: 0, scale: 1, skewX: -8, filter: "blur(0px)", opacity: 1, duration: 0.55, ease: "power3.in" }, 0.3)
       .fromTo(S,
          { x: "70vw", y: "-70vh", rotation: 18, scale: 1.7, skewX: -30, filter: "blur(10px)", opacity: 0 },
          { x: 0, y: 0, rotation: 0, scale: 1, skewX: -8, filter: "blur(0px)", opacity: 1, duration: 0.55, ease: "power3.in" }, 0.38);

      // 0.93 IMPACT: whoosh before, hit now. flash, screen shake, scale punch
      t.call(function () { sfx("whoosh"); }, null, 0.28)
       .call(function () { sfx("hit"); }, null, 0.93)
       .to(flash, { opacity: 0.85, duration: 0.05, ease: "none" }, 0.93)
       .to(flash, { opacity: 0, duration: 0.3, ease: "power2.out" }, 0.98)
       .fromTo([V, S], { scale: 1.28 }, { scale: 1, duration: 0.6, ease: "elastic.out(1, 0.45)" }, 0.93);

      var shake = gsap.timeline();
      shake.to(stage, { x: -14, y: 8, duration: 0.04 })
           .to(stage, { x: 12, y: -9, duration: 0.05 })
           .to(stage, { x: -8, y: 5, duration: 0.05 })
           .to(stage, { x: 4, y: -2, duration: 0.05 })
           .to(stage, { x: 0, y: 0, duration: 0.06 });
      t.add(shake, 0.93);

      // hold: letters breathe, halves drift a little
      t.to([V, S], { scale: 1.04, duration: 1.2, ease: "sine.inOut", yoyo: true, repeat: 3 }, 1.7)
       .to(halfL, { x: "-1.5vw", duration: INTRO - 3.6, ease: "sine.inOut" }, 1.7)
       .to(halfR, { x: "1.5vw", duration: INTRO - 3.6, ease: "sine.inOut" }, 1.7);
    }

    // 0.35  profile pictures slide in: yours comes DOWN from the top, the rival's comes UP from the bottom
    if (avL) t.fromTo(avL, { y: "-100vh" }, { y: 0, duration: 0.8, ease: "power3.out" }, 0.35);
    if (avR) t.fromTo(avR, { y: "100vh" }, { y: 0, duration: 0.8, ease: "power3.out" }, 0.35);

    // 1.3  display names fade in
    t.fromTo(ids, { opacity: 0 }, { opacity: 1, duration: 0.5, ease: "power1.out" }, 1.3);

    // 1.9  stats grow out of nothing from the outer edge, one after the other
    if (chipsL.length) t.fromTo(chipsL,
        { clipPath: "inset(0 100% 0 0)", x: -40, opacity: 0 },
        { clipPath: "inset(0 0% 0 0)", x: 0, opacity: 1, duration: 0.55, ease: "power3.out", stagger: 0.18 }, 1.9);
    if (chipsR.length) t.fromTo(chipsR,
        { clipPath: "inset(0 0 0 100%)", x: 40, opacity: 0 },
        { clipPath: "inset(0 0 0 0%)", x: 0, opacity: 1, duration: 0.55, ease: "power3.out", stagger: 0.18 }, 1.9);

    // 3.9 - 4.7  exit: stats and names fade, then each picture keeps going the way it came
    t.to(chips, { opacity: 0, duration: 0.25, ease: "power1.in" }, INTRO - 1.1)
     .to(ids, { opacity: 0, duration: 0.3, ease: "power1.in" }, INTRO - 1.05);
    if (avL) t.to(avL, { y: "100vh", duration: 0.6, ease: "power2.in" }, INTRO - 0.95);
    if (avR) t.to(avR, { y: "-100vh", duration: 0.6, ease: "power2.in" }, INTRO - 0.95);
    if (!reduced) t.to([V, S], { scale: 2.2, opacity: 0, filter: "blur(12px)", duration: 0.5, ease: "power3.in" }, INTRO - 0.65);
    t.to(el, { opacity: 0, duration: 0.35, ease: "power1.in" }, INTRO - 0.35);

    return t;
  }

  // secondsToStart: server countdown left (from state.seconds_to_start)
  // opts (optional): { slow: 1.5, tail: 7.5 } plays the same film slower (doubles: two players per side) and ends it
  // with `tail` seconds left instead of TAIL. Without opts nothing changes for 1v1.
  function start(secondsToStart, myName, oppName, opts) {
    if (started) return;
    started = true;
    el = $("vsIntro");
    if (!el || typeof gsap === "undefined") return;       // no overlay / no GSAP: old countdown just runs

    // The film must END when the server countdown hits TAIL seconds. Time available from now:
    var slow = opts && opts.slow > 1 ? opts.slow : 1;
    tailNow = opts && opts.tail > 0 ? opts.tail : TAIL;
    var length = INTRO * slow;                            // how long the film really lasts
    var available = secondsToStart - tailNow;
    if (available < 0.8) {                                // really too late (was 1.5, which skipped the film on slower phones)
      if (window.console) console.warn("V/S intro skipped: only " + secondsToStart.toFixed(1) +
        "s of countdown. Late page load.");
      return;
    }

    $("vsMe").textContent = myName;
    $("vsOpp").textContent = oppName;
    var reduced = false;                                  // the V/S film always plays in full: reduced-motion is ignored on purpose

    el.hidden = false;
    tl = build(reduced);
    if (slow === 1) {
      if (available >= INTRO) {
        tl.delay(available - INTRO);                      // early: wait, so everyone ends together
      } else {
        tl.timeScale(Math.min(INTRO / available, 5));     // late (e.g. the host's page loaded after the
      }                                                   // guest's): play ALL beats, just faster
      tl.play();
    } else {
      var mine = tl;                                      // slower film: stretch every beat by `slow`
      mine.timeScale(Math.min(INTRO / Math.min(available, length), 5));
      if (available > length) {                           // early: wait, so everyone ends together
        pending = gsap.delayedCall(available - length, function () { pending = null; mine.play(); });
      } else {
        mine.play();                                      // late: play ALL beats, just faster
      }
    }
  }

  // called 5x a second with the exact seconds left on the server countdown. Safety net: if the
  // film is still up when the countdown reaches TAIL (slow device, background tab), cut it off.
  function tick(secondsLeft) {
    if ((tl || pending) && secondsLeft < tailNow - 0.15) finish();
  }

  window.VSIntro = { start: start, end: finish, tick: tick };
})();