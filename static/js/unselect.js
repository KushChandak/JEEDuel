/* unselect.js  ->  static/js/unselect.js
   Lets you click a selected subject / syllabus / question-count option again to clear it.
   Radios stay radios, so two options can never be selected at once: this only clears the one you clicked.
   Loaded by _nav.html, so it works on every page with the menu (all duels and practice modes).
   A form with an empty group will not submit: it shows what is missing instead. */
(function () {
  if (window.__unselectLoaded) return;   // safe to load from the nav AND from a page
  window.__unselectLoaded = true;
  var GROUPS = ".ds-subjects, .ds-seg, [role=radiogroup]";
  var press = null;   // the option being pressed and whether it was already selected

  function radioFor(el) {
    if (!el || !el.closest) return null;
    var label = el.closest("label");
    var input = label ? label.control : el;
    return input && input.type === "radio" && input.closest(GROUPS) && !input.closest("[data-keep]") ? input : null;
  }
  function remember(e) {
    var input = radioFor(e.target);
    press = input ? { input: input, was: input.checked } : null;
  }
  function missing(form) {
    var out = [];
    form.querySelectorAll(GROUPS).forEach(function (g) {
      if (!g.querySelector("input:checked")) out.push(g.getAttribute("aria-label") || "an option");
    });
    return out;
  }
  function sync(form) {
    if (!form) return;
    var none = missing(form).length === 0;
    form.classList.toggle("ps-incomplete", !none);
    var box = form.querySelector("#setupError");
    if (none && box && box.dataset.unselect) { box.hidden = true; box.textContent = ""; delete box.dataset.unselect; }
  }

  // remember the state BEFORE the click changes it (mouse, touch, pen, or Space on a focused option)
  document.addEventListener("pointerdown", remember, true);
  document.addEventListener("keydown", function (e) { if (e.key === " ") remember(e); }, true);

  document.addEventListener("click", function (e) {
    var input = e.target;
    if (!press || input !== press.input || input.type !== "radio") return;
    var wasChecked = press.was;
    press = null;
    // not inside the click itself: the browser has not finished it yet and would put the tick back
    setTimeout(function () {
      if (wasChecked) {
        input.checked = false;
        sync(input.form);
        input.dispatchEvent(new Event("change", { bubbles: true }));   // pages without a form (friend duel) re-check their state
      } else sync(input.form);
    }, 0);
  }, true);
  // Space on an option that is already selected: browsers send no click for it, so clear it on key release
  document.addEventListener("keyup", function (e) {
    if (e.key !== " " || !press || e.target !== press.input) return;
    var input = press.input, wasChecked = press.was;
    press = null;
    // after the browser has finished with the key (clearing it sooner makes the browser tick it again)
    setTimeout(function () { if (wasChecked && input.checked) { input.checked = false; sync(input.form); input.dispatchEvent(new Event("change", { bubbles: true })); } }, 0);
  }, true);
  document.addEventListener("change", function (e) { if (e.target && e.target.form) sync(e.target.form); });

  // do not send a form with an empty group
  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (!form || !form.querySelectorAll) return;
    var gone = missing(form);
    if (!gone.length) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    var box = form.querySelector("#setupError");
    if (box) {
      box.textContent = "Pick one first: " + gone.join(", ") + ".";
      box.dataset.unselect = "1";
      box.hidden = false;
    } else if (form.reportValidity) {
      form.reportValidity();
    }
  }, true);

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("form").forEach(function (f) { if (f.querySelector(GROUPS)) sync(f); });
  });
  addEventListener("pageshow", function () {
    document.querySelectorAll("form").forEach(function (f) { if (f.querySelector(GROUPS)) sync(f); });
  });
})();

// phones: the tab bar stays tappable while the "More" sheet is folded
(function () {
  var body = document.getElementById("menuBody");
  var panel = document.getElementById("menuPanel");
  if (!body || !panel) return;
  var phone = matchMedia("(max-width: 599.98px)");
  function free() { if (phone.matches && body.inert) body.inert = false; }
  new MutationObserver(free).observe(body, { attributes: true, attributeFilter: ["inert"] });
  phone.addEventListener("change", function () {
    if (phone.matches) free();
    else body.inert = panel.classList.contains("closed");
  });
  free();
})();