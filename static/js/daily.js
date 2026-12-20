// Daily challenge: the pull-down "window shade" on the home page.
// The server picks the question, decides if the answer is right and pays the XP.
// This file only draws the shade, shows the question, and sends the player's answer.
(function () {
  function setAdvBadge(img, on) {   // JEE Advanced: small ADV badge in the corner of the question board
    var board = img && img.closest(".board");
    if (!board) return;
    var b = board.querySelector(":scope > .adv-badge");
    if (on && !b) { b = document.createElement("span"); b.className = "adv-badge"; b.textContent = "ADV"; b.title = "JEE Advanced question"; board.appendChild(b); }
    else if (!on && b) b.remove();
  }
  var shade = document.getElementById("dailyShade");
  if (!shade) return;

  var $ = function (id) { return document.getElementById(id); };
  var tab = $("dailyTab");
  var tabText = $("dailyTabText");
  var panel = $("dailyPanel");
  var home = $("homeContent");
  var title = $("dailyTitle");
  var img = $("dailyImg");
  var submitBtn = $("dailySubmit");
  var feedback = $("dailyFeedback");
  var buttons = Array.prototype.slice.call(panel.querySelectorAll(".opt"));
  var XP = Number(shade.dataset.xp) || 50;

  var state = null;          // the last answer of /api/daily
  var chosen = null;         // the option picked but not submitted yet
  var submitting = false;
  var loading = false;
  var secondsAtSync = 0;     // seconds until the next challenge, as the server said, at syncAt
  var syncAt = 0;
  var lastReload = 0;

  var progress = 0;          // 0 = only the bar shows, 1 = fully pulled out
  var isOpen = false;

  // ---------------------------------------------------------------- placing the bar
  // The bar starts just under the navigation bar, wherever that is on screen.
  function place() {
    var nav = document.querySelector(".topbar");
    var top = nav ? Math.max(0, nav.getBoundingClientRect().bottom) : 0;
    shade.style.setProperty("--daily-top", top + "px");
  }
  place();
  window.addEventListener("scroll", place, { passive: true });
  window.addEventListener("resize", place);

  // ---------------------------------------------------------------- weight and motion
  // The shade is moved by a spring (mass on a rope), not by a CSS transition:
  //  - while dragging it trails the finger a little (lag = weight)
  //  - it falls open fast, then settles; it is slow to lift and bounces a few px at the top
  var reduce = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };
  var SPRINGS = {
    follow: { k: 220, c: 26 },   // dragging: trails the finger
    open:   { k: 90,  c: 16 },   // falls open like a weight
    close:  { k: 45,  c: 11 }    // heavier to lift, small bounce at the top
  };
  var pos = 0, vel = 0, target = 0, mode = "open", raf = 0, lastFrame = 0, latched = false;

  function setProgress(p) {
    progress = Math.min(1, Math.max(-0.03, p));   // a tiny dip below 0 is the bounce
    shade.style.setProperty("--p", String(progress));
  }

  function frame(t) {
    var dt = Math.min(0.032, (t - lastFrame) / 1000 || 0.016);
    lastFrame = t;
    var s = SPRINGS[mode], n = 4, h = dt / n;
    for (var i = 0; i < n; i++) {
      vel += (-s.k * (pos - target) - s.c * vel) * h;
      pos += vel * h;
    }
    setProgress(pos);
    if (mode === "open" && !latched && pos >= 0.995) { latched = true; thud(); }
    if (mode !== "follow" && Math.abs(pos - target) < 0.0005 && Math.abs(vel) < 0.01) {
      pos = target; setProgress(pos); raf = 0; return;
    }
    raf = requestAnimationFrame(frame);
  }

  function run(m, tgt) {
    mode = m; target = tgt;
    if (m === "open") latched = false;
    if (reduce.matches) { cancelAnimationFrame(raf); raf = 0; pos = tgt; vel = 0; setProgress(pos); return; }
    if (!raf) { lastFrame = performance.now(); raf = requestAnimationFrame(frame); }
  }

  function thud() {                          // the weight lands: tiny shake of the content + buzz
    shade.classList.add("thud");
    setTimeout(function () { shade.classList.remove("thud"); }, 400);
    try { if (navigator.vibrate) navigator.vibrate(8); } catch (err) { /* ignore */ }
  }

  // ---------------------------------------------------------------- opening and closing
  function setOpen(open) {
    var changed = open !== isOpen;
    isOpen = open;
    run(open ? "open" : "close", open ? 1 : 0);
    tab.setAttribute("aria-expanded", open ? "true" : "false");
    panel.inert = !open;                    // the closed panel can't be tabbed into
    if (home) home.inert = open;            // and the home page can't be while the shade covers it
    document.body.classList.toggle("daily-open", open);
    if (!changed) return;
    if (open) {
      if (!state) loadDaily();
      title.focus({ preventScroll: true });
    } else {
      tab.focus({ preventScroll: true });
    }
  }

  // click or tap (and Enter / Space on the keyboard) opens or closes it
  var justDragged = false;
  tab.addEventListener("click", function () {
    if (justDragged) { justDragged = false; return; }
    setOpen(!isOpen);
  });
  $("dailyBack").addEventListener("click", function () { setOpen(false); });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && isOpen) setOpen(false);
  });

  // pulling the bar like a heavy window shade (mouse or finger)
  var dragging = false, moved = false, startY = 0, startP = 0, travel = 1, lastY = 0, lastT = 0, vy = 0;

  tab.addEventListener("pointerdown", function (e) {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    dragging = true;
    moved = false;
    startY = lastY = e.clientY;
    lastT = e.timeStamp;
    vy = 0;
    cancelAnimationFrame(raf); raf = 0;     // grab it mid-fall
    vel = 0;
    startP = Math.min(1, Math.max(0, pos));
    travel = Math.max(1, shade.offsetHeight - tab.offsetHeight);   // how far the bar can travel (down)
    try { tab.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
  });

  tab.addEventListener("pointermove", function (e) {
    if (!dragging) return;
    var dy = e.clientY - startY;
    if (!moved) {
      if (Math.abs(dy) < 6) return;         // a tiny wobble is still a click
      moved = true;
      shade.classList.add("dragging");
      panel.inert = false;                  // show the content while it is being pulled
    }
    var dt = Math.max(1, e.timeStamp - lastT);
    vy = (e.clientY - lastY) / dt;          // px per ms, for flicks
    lastY = e.clientY;
    lastT = e.timeStamp;
    // resistance: the first part of the pull moves only ~80% of the finger, easing to 100%
    var raw = Math.min(1, Math.max(0, startP + dy / travel));
    run("follow", raw * (0.8 + 0.2 * raw));
  });

  function endDrag(e, cancelled) {
    if (!dragging) return;
    dragging = false;
    shade.classList.remove("dragging");
    if (!moved) return;                     // it was a click: the click handler does the work
    justDragged = true;
    setTimeout(function () { justDragged = false; }, 0);
    var open;
    if (cancelled) open = isOpen;
    else if (Math.abs(vy) > 0.5) open = vy > 0;                     // a quick flick down opens, up closes
    else open = startP < 0.5 ? pos > 0.4 : pos > 0.6;               // otherwise how far it went
    setOpen(open);                          // the spring carries it from here (or back)
  }
  tab.addEventListener("pointerup", function (e) { endDrag(e, false); });
  tab.addEventListener("pointercancel", function (e) { endDrag(e, true); });

  // ---------------------------------------------------------------- loading the challenge
  function showMessage(text) {
    var box = $("dailyMsg");
    box.textContent = text;
    box.hidden = !text;
  }

  function loadDaily() {
    if (loading) return Promise.resolve();
    loading = true;
    if (!state) showMessage("Loading today's challenge...");
    return fetch("/api/daily", { cache: "no-store" })
      .then(function (r) {
        if (r.status === 401) { window.location.href = "/login"; throw new Error("not logged in"); }
        if (!r.ok) throw new Error("bad status");
        return r.json();
      })
      .then(function (d) {
        state = d;
        chosen = null;
        secondsAtSync = d.seconds_left || 0;
        syncAt = performance.now();
        lastReload = Date.now();
        render();
      })
      .catch(function () {
        if (!state) showMessage("Couldn't load today's challenge. Close this and pull it out again to retry.");
      })
      .then(function () { loading = false; });
  }

  // ---------------------------------------------------------------- drawing the question
  function render() {
    if (!state) return;
    if (!state.available) {
      $("dailyGame").hidden = true;
      showMessage("There is no challenge today. Check back soon.");
      updateTab();
      return;
    }
    showMessage("");
    $("dailyGame").hidden = false;
    $("dailyXp").textContent = String(state.xp || XP);
    if (img.dataset.src !== state.image) {
      img.dataset.src = state.image;
      img.src = state.image;
    }
    setAdvBadge(img, state.level === "advanced");

    var answered = !!state.answered;
    buttons.forEach(function (b) {
      var c = b.dataset.choice;
      b.disabled = answered || submitting;
      b.classList.toggle("picked", !answered && chosen === c);
      b.classList.toggle("correct", answered && state.correct_option === c);
      b.classList.toggle("wrong", answered && state.choice === c && state.correct_option !== c);
    });
    submitBtn.hidden = answered;
    submitBtn.disabled = answered || submitting || chosen === null;

    if (answered) {
      feedback.className = "feedback " + (state.correct ? "ok" : "bad");
      feedback.textContent = state.correct
        ? "Correct! You earned +" + state.xp_awarded + " XP."
        : "Not this time. The correct answer was " + String(state.correct_option).toUpperCase() + ".";
    } else if (!submitting && feedback.dataset.keep !== "1") {
      feedback.className = "feedback";
      feedback.textContent = "";
    }
    updateTab();
  }

  function updateTab() {
    var done = !!(state && state.answered);
    tab.classList.toggle("done", done);
    tabText.textContent = done ? "Today's daily challenge completed \u2713" : "Daily Challenge +" + XP + "XP";
  }

  buttons.forEach(function (b) {
    b.addEventListener("click", function () {
      if (!state || state.answered || submitting) return;
      chosen = b.dataset.choice;
      feedback.dataset.keep = "";
      render();
    });
  });

  // ---------------------------------------------------------------- sending the answer
  function setFeedback(text, kind) {
    feedback.className = "feedback" + (kind ? " " + kind : "");
    feedback.textContent = text;
    feedback.dataset.keep = text ? "1" : "";
  }

  function updateHome(d) {                  // the "xxx XP . rank #n" line under the page title
    var el = $("homeXp");
    if (el && d.xp_total !== undefined && d.xp_total !== null) {
      el.textContent = d.xp_total + " XP" + (d.rank ? " \u00b7 rank #" + d.rank : "");
    }
  }

  function celebrate() {
    if (window.confetti) window.confetti({ from: "top", count: 240, duration: 4500 });
  }

  function shake() {
    panel.classList.remove("shake");
    void panel.offsetWidth;                 // restart the animation if it is already running
    panel.classList.add("shake");
  }
  panel.addEventListener("animationend", function () { panel.classList.remove("shake"); });

  function submit() {
    if (!state || !state.available || state.answered || submitting || chosen === null) return;
    submitting = true;
    setFeedback("", "");
    render();
    fetch("/api/daily/answer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ day: state.day, choice: chosen })
    })
      .then(function (r) {
        if (r.status === 401) { window.location.href = "/login"; throw new Error("not logged in"); }
        return r.json();
      })
      .then(function (d) {
        submitting = false;
        if (d.result === "expired") {       // the page was open past midnight
          setFeedback("A new challenge has started. Loading it...", "");
          return loadDaily().then(function () { setFeedback("", ""); render(); });
        }
        if (d.result !== "correct" && d.result !== "wrong" && d.result !== "already") {
          setFeedback("Something went wrong. Try again.", "bad");
          render();
          return;
        }
        state.answered = true;
        state.choice = d.choice;
        state.correct = d.correct;
        state.correct_option = d.correct_option;
        state.xp_awarded = d.xp_awarded;
        chosen = null;
        setFeedback("", "");
        render();
        updateHome(d);
        if (d.result === "correct") celebrate();
        else if (d.result === "wrong") shake();
      })
      .catch(function () {
        submitting = false;
        setFeedback("Couldn't send your answer. Try again.", "bad");
        render();
      });
  }
  submitBtn.addEventListener("click", submit);

  // ---------------------------------------------------------------- countdown to the next challenge
  function pad(n) { return String(n).padStart(2, "0"); }

  function tick() {
    var left = Math.max(0, Math.ceil(secondsAtSync - (performance.now() - syncAt) / 1000));
    if (state) {
      $("dailyTimer").textContent = "New challenge in " + pad(Math.floor(left / 3600)) + ":" +
        pad(Math.floor((left % 3600) / 60)) + ":" + pad(left % 60);
    }
    // midnight in India: fetch the new question (not more than once every 5 seconds)
    if (state && left <= 0 && Date.now() - lastReload > 5000) loadDaily();
  }
  setInterval(tick, 1000);

  // ---------------------------------------------------------------- start
  panel.inert = true;
  updateTab();
  loadDaily().then(tick);                   // load early so the first pull is instant

  // a small nudge the first time this tab sees the page, if today's challenge isn't done
  try {
    if (!tab.classList.contains("done") && !sessionStorage.getItem("dailyHint")) {
      sessionStorage.setItem("dailyHint", "1");
      setTimeout(function () {
        shade.classList.add("hint");
        setTimeout(function () { shade.classList.remove("hint"); }, 1200);
      }, 800);
    }
  } catch (err) { /* private mode: no nudge */ }
})();