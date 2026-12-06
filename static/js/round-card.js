// round-card.js  ->  static/js/round-card.js
// "ROUND 2" title card between questions. Built like vs-intro.js: it is tied to the SERVER's clock.
// duel.js calls RoundCard.tick() 5x a second during the answer reveal, with the exact seconds left
// until the server starts the next question. The card is timed to END at that moment, so it never
// delays the question: it only fills the end of the reveal pause (REVEAL_SECONDS in app.py = 4).
//
//   reveal pause (4 s)
//   |---- answer shown (~2.2 s) ----|---- card (1.8 s) ----|  -> next question
(function () {
  "use strict";

  var CARD = 1.8;          // length of the card, in seconds
  var EARLY = 0.2;         // start this much early (tick runs every 0.2 s) and wait, so it ends on time
  var MIN_LEFT = 0.8;      // less than this left (e.g. a page reload at the very end): skip it
  var playedKey = null;    // the question we already showed a card for (one card per question)
  var tl = null;
  var el = null;

  function $(id) { return document.getElementById(id); }
  function sfx(kind) { if (typeof window.playSound === "function") window.playSound(kind); }

  function finish() {
    if (tl) { tl.kill(); tl = null; }
    if (el) el.hidden = true;
  }

  function build(isFinal, reduced) {
    var stage = el.querySelector(".rc-stage");
    var halfL = el.querySelector(".rc-half.l"), halfR = el.querySelector(".rc-half.r");
    var label = el.querySelector(".rc-label"), num = el.querySelector(".rc-num");
    var score = el.querySelector(".rc-score"), flash = el.querySelector(".rc-flash");

    // wipe whatever the last card left on the elements, so every card starts clean
    gsap.set([el, stage, halfL, halfR, label, num, score, flash], { clearProps: "all" });

    var t = gsap.timeline({ paused: true, onComplete: finish });

    if (reduced) {
      // calm version: fades only, no slam or shake
      t.from(el, { opacity: 0, duration: 0.2 })
       .from([label, num, score], { opacity: 0, duration: 0.3 }, 0.1)
       .to(el, { opacity: 0, duration: 0.3 }, CARD - 0.3);
      return t;
    }

    // 0.00  overlay in, halves slide in from the sides, small label drops in
    t.from(el, { opacity: 0, duration: 0.12, ease: "power1.out" }, 0)
     .from(halfL, { xPercent: -100, duration: 0.4, ease: "power3.out" }, 0)
     .from(halfR, { xPercent: 100, duration: 0.4, ease: "power3.out" }, 0)
     .from(label, { y: -24, opacity: 0, letterSpacing: "0.9em", duration: 0.4, ease: "power3.out" }, 0.08);

    // 0.15  the big number flies in from "behind the camera" (big, blurred) and speeds up to the hit
    t.call(function () { sfx("whoosh"); }, null, 0.12)
     .fromTo(num,
        { scale: 2.6, opacity: 0, filter: "blur(10px)" },
        { scale: 1, opacity: 1, filter: "blur(0px)", duration: 0.3, ease: "power3.in" }, 0.15);

    // 0.45  IMPACT: sound, flash, scale punch, small screen shake (the final round hits harder)
    t.call(function () { sfx(isFinal ? "final" : "card"); }, null, 0.45)
     .to(flash, { opacity: isFinal ? 0.8 : 0.5, duration: 0.04, ease: "none" }, 0.45)
     .to(flash, { opacity: 0, duration: 0.25, ease: "power2.out" }, 0.49)
     .fromTo(num, { scale: 1.2 }, { scale: 1, duration: 0.5, ease: "elastic.out(1, 0.5)" }, 0.45);

    var k = isFinal ? 1.4 : 1;
    var shake = gsap.timeline();
    shake.to(stage, { x: -9 * k, y: 5 * k, duration: 0.04 })
         .to(stage, { x: 8 * k, y: -6 * k, duration: 0.05 })
         .to(stage, { x: -5 * k, y: 3 * k, duration: 0.05 })
         .to(stage, { x: 0, y: 0, duration: 0.06 });
    t.add(shake, 0.45);

    // 0.70  score line rises in
    t.from(score, { y: 18, opacity: 0, duration: 0.3, ease: "power2.out" }, 0.7);

    // 1.40 - 1.80  exit: number rushes toward the camera, everything fades, next question is right behind
    t.to(num, { scale: 1.8, opacity: 0, filter: "blur(10px)", duration: 0.3, ease: "power3.in" }, CARD - 0.4)
     .to([label, score], { opacity: 0, duration: 0.25, ease: "power1.in" }, CARD - 0.4)
     .to(el, { opacity: 0, duration: 0.25, ease: "power1.in" }, CARD - 0.25);

    return t;
  }

  // info: { key, next, total, me, opp, myScore, oppScore }
  //   key = the question that just finished (one card per question), next = number of the coming round
  function tick(secondsLeft, info) {
    if (!info || info.key === playedKey) return;        // already shown (or skipped) for this question
    if (secondsLeft > CARD + EARLY) return;             // answer is still on screen: wait
    playedKey = info.key;                               // decided now, even if we skip below
    if (secondsLeft < MIN_LEFT) return;                 // too late to show anything useful
    el = $("roundCard");
    if (!el || typeof gsap === "undefined") return;     // no overlay / no GSAP: the old pause just runs

    var isFinal = info.next >= info.total;
    el.classList.toggle("final", isFinal);
    $("rcLabel").textContent = isFinal ? "Last question" : "Round";
    $("rcNum").textContent = isFinal ? "Final round" : String(info.next);
    $("rcMe").textContent = info.me;
    $("rcOpp").textContent = info.opp;
    $("rcMyScore").textContent = info.myScore;
    $("rcOppScore").textContent = info.oppScore;

    var reduced = false;                                  // the round card always plays in full: reduced-motion is ignored on purpose
    if (tl) { tl.kill(); tl = null; }
    el.hidden = false;
    tl = build(isFinal, reduced);
    if (secondsLeft > CARD) tl.delay(secondsLeft - CARD);   // a hair early: wait, so it ends on the dot
    else tl.timeScale(CARD / secondsLeft);                  // a little late: play ALL beats, just faster
    tl.play();
  }

  // the server started the next question: make sure no card is left over it
  function end() { finish(); }

  window.RoundCard = { tick: tick, end: end };
})();
