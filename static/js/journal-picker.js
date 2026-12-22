/* Single-chapter picker for the journal upload: same button + side panel as solo practice (chapter-picker.css),
   but you pick exactly one chapter and the panel closes. JPicker(host) -> {set(list), get(), reset(msg)} */
function JPicker(host, onPick) {
  var CHECK = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m3.5 8.5 3 3 6-7"/></svg>',
      SEARCH = '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="9" cy="9" r="5.5"/><path d="m13.2 13.2 3.8 3.8"/></svg>',
      X = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="m4 4 8 8M12 4l-8 8"/></svg>',
      BOOK = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z"/><path d="M4 20.5V5.5M8.5 7.5H16"/></svg>',
      ARROW = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3l5 5-5 5"/></svg>';
  var items = [], value = "", EMPTY = "Pick class and subject first";
  host.innerHTML = '<button type="button" class="cp-trigger" aria-haspopup="dialog" disabled><span class="cp-t-ico">' + BOOK + '</span><span class="cp-t-main"><small>Chapter</small><span class="cur">' + EMPTY + '</span></span><span class="cp-t-go"><span>Choose</span>' + ARROW + '</span></button>';
  var trigger = host.querySelector(".cp-trigger"), cur = host.querySelector(".cur");
  var root = document.createElement("div");
  root.innerHTML = '<div class="cp-back"></div><aside class="cp-drawer" role="dialog" aria-modal="true" aria-hidden="true"><div class="cp-head"><div><h2>Choose chapter</h2><p class="cp-sub">Tap the chapter this question belongs to.</p></div><button type="button" class="cp-x" aria-label="Close">' + X + '</button></div><div class="cp-search">' + SEARCH + '<input type="search" placeholder="Search chapters" autocomplete="off" aria-label="Search chapters"></div><div class="cp-list" role="radiogroup" aria-label="Chapters"></div></aside>';
  document.body.appendChild(root);
  var back = root.querySelector(".cp-back"), drawer = root.querySelector(".cp-drawer"), list = root.querySelector(".cp-list"), q = root.querySelector("input"), closeBtn = root.querySelector(".cp-x");
  function pretty(n) { return String(n).replace(/_/g, " ").replace(/(^|\s)(\S)/g, function (m, a, c) { return a + c.toUpperCase(); }); }
  function esc(s) { return s.replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function paint() {
    var t = q.value.trim().toLowerCase(), shown = items.filter(function (c) { return !t || pretty(c).toLowerCase().indexOf(t) > -1; });
    list.innerHTML = shown.length ? shown.map(function (c) {
      return '<button type="button" class="cp-row" role="radio" aria-checked="' + (c === value) + '" data-v="' + esc(c) + '"><span class="cp-box">' + CHECK + '</span><span class="cp-name">' + esc(pretty(c)) + '</span></button>';
    }).join("") : '<div class="cp-empty">No chapter matches \u201c' + esc(q.value.trim()) + '\u201d.</div>';
  }
  function open() { if (trigger.disabled) return; root.classList.add("cp-open"); document.body.classList.add("cp-lock"); drawer.setAttribute("aria-hidden", "false"); q.value = ""; paint(); var on = list.querySelector('[aria-checked="true"]'); if (on) on.scrollIntoView({ block: "center" }); setTimeout(function () { if (matchMedia("(pointer: fine)").matches) q.focus({ preventScroll: true }); }, 60); }
  function close() { root.classList.remove("cp-open"); document.body.classList.remove("cp-lock"); drawer.setAttribute("aria-hidden", "true"); trigger.focus(); }
  trigger.onclick = open; back.onclick = close; closeBtn.onclick = close; q.oninput = paint;
  list.onclick = function (e) { var b = e.target.closest(".cp-row"); if (!b) return; value = b.dataset.v; cur.textContent = pretty(value); trigger.classList.remove("bad"); close(); if (onPick) onPick(value); };
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && root.classList.contains("cp-open")) { e.preventDefault(); close(); } });
  return {
    set: function (list_) { items = list_; value = ""; cur.textContent = items.length ? "Select a chapter" : EMPTY; trigger.disabled = !items.length; },
    get: function () { return value; },
    reset: function () { items = []; value = ""; cur.textContent = EMPTY; trigger.disabled = true; },
    bad: function () { trigger.classList.add("bad"); }
  };
}
