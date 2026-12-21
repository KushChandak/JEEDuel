/* welcome.js  ->  static/js/welcome.js
 * The one-time "Welcome to JEE Duels" dialog after signup. Four steps: welcome, how long you
 * will play, your level, invite a friend. The answers are only for show: nothing is saved or sent.
 */
(function () {
  "use strict";
  var root = document.getElementById("welcome");
  if (!root) return;

  var steps = Array.prototype.slice.call(root.querySelectorAll(".wl-step"));
  var dots = Array.prototype.slice.call(root.querySelectorAll(".wl-dots i"));
  var next = document.getElementById("wlNext");
  var skip = document.getElementById("wlSkip");
  var at = 0;

  function show(i) {
    at = i;
    steps.forEach(function (s, n) { s.hidden = n !== i; });
    dots.forEach(function (d, n) { d.classList.toggle("on", n <= i); });
    var last = i === steps.length - 1;
    next.textContent = i === 0 ? "Let's set you up" : last ? "Start dueling" : "Next";
    skip.hidden = last;
    var focus = steps[i].querySelector("button.wl-choice, input, h2");
    if (focus && focus.tagName === "H2") focus.setAttribute("tabindex", "-1");
    if (focus) focus.focus();
  }

  function close() {
    root.hidden = true;
    document.body.style.overflow = "";
    // onboarding is done: static/js/pwa.js may now offer "Install JEE Duels" (once)
    window.jdInstall && jdInstall.ready("onboarding");
  }

  root.querySelectorAll(".wl-choices").forEach(function (group) {
    group.addEventListener("click", function (e) {
      var b = e.target.closest(".wl-choice");
      if (!b) return;
      group.querySelectorAll(".wl-choice").forEach(function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
    });
  });

  next.addEventListener("click", function () { if (at >= steps.length - 1) close(); else show(at + 1); });
  skip.addEventListener("click", close);
  document.addEventListener("keydown", function (e) { if (!root.hidden && e.key === "Escape") close(); });

  var copy = document.getElementById("wlCopy");
  var box = document.getElementById("wlLink");
  var note = document.getElementById("wlNote");
  if (copy && box) {
    copy.addEventListener("click", function () {
      function ok() { note.textContent = "Link copied. Send it to a friend!"; }
      function fallback() { box.focus(); box.select(); note.textContent = "Copy the link above and send it to a friend."; }
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(box.value).then(ok, fallback);
      else fallback();
    });
    box.addEventListener("click", function () { box.select(); });
  }

  document.body.style.overflow = "hidden";
  show(0);
})();
