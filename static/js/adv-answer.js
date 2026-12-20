/* Answer controls for JEE Advanced questions, shared by the duel, solo practice and the review screens.
   single     -> the A-D buttons that were always there
   multiple   -> the same buttons, but each tap ticks / unticks an option (the answer is the exact set)
   numerical  -> a number display with an on-screen keypad (decimals and minus allowed)
   Answers travel as text: "b", "acd" (letters in order), "-1.5". */
(function () {
  "use strict";
  var MAX_LEN = 12;

  function cleanNumber(raw) {
    if (raw === null || raw === undefined) return null;
    var t = String(raw).trim().replace(/\u2212|\u2013/g, "-").replace(",", ".");
    if (!/^-?(\d{1,7}(\.\d{0,8})?|\.\d{1,8})$/.test(t)) return null;
    return t.replace(/\.$/, "");
  }
  function toggleLetter(sel, c) {
    var set = {};
    String(sel || "").split("").forEach(function (x) { set[x] = true; });
    if (set[c]) delete set[c]; else set[c] = true;
    var out = Object.keys(set).sort().join("");
    return out === "" ? null : out;
  }
  function has(str, c) { return typeof str === "string" && str.indexOf(c) !== -1; }
  function hint(type) {
    if (type === "multiple") return "One or more options can be correct. Tick every correct option, then submit.";
    if (type === "numerical") return "Type your answer with the keypad, then submit.";
    return "";
  }
  function label(type) {
    return type === "multiple" ? "Multiple correct" : type === "numerical" ? "Numerical" : "";
  }

  /* keypad(afterEl, opts) builds the panel right after afterEl and returns its controller.
     opts.onChange(valueString) fires on every key (valueString is "" when empty). */
  function keypad(afterEl, opts) {
    opts = opts || {};
    var box = document.createElement("div");
    box.className = "adv-num";
    box.style.display = "none";
    box.innerHTML =
      '<output class="adv-num-display" aria-live="polite"><span class="adv-num-ph">Your answer</span></output>' +
      '<div class="adv-keys" role="group" aria-label="Number keypad"></div>' +
      '<p class="adv-num-note" aria-live="polite"></p>';
    afterEl.parentNode.insertBefore(box, afterEl.nextSibling);
    var display = box.querySelector(".adv-num-display"), keysEl = box.querySelector(".adv-keys"),
        note = box.querySelector(".adv-num-note");
    var value = "", enabled = true;
    var keys = ["7", "8", "9", "back", "4", "5", "6", "clear", "1", "2", "3", "sign", "0", "0", "dot", "dot"];
    var seen = {};
    keys.forEach(function (k) {
      if (seen[k] && k !== "0" && k !== "dot") return;
      if ((k === "0" || k === "dot") && seen[k]) { seen[k] = 2; return; }
      seen[k] = 1;
      var b = document.createElement("button");
      b.type = "button";
      b.className = "adv-key" + (k === "back" || k === "clear" || k === "sign" ? " fn" : "") + (k === "0" || k === "dot" ? " wide" : "");
      b.dataset.key = k;
      b.textContent = k === "back" ? "\u232B" : k === "clear" ? "C" : k === "sign" ? "\u2212" : k === "dot" ? "." : k;
      b.setAttribute("aria-label", k === "back" ? "Backspace" : k === "clear" ? "Clear" : k === "sign" ? "Minus sign" : k === "dot" ? "Decimal point" : k);
      keysEl.appendChild(b);
    });
    function paint() {
      display.textContent = "";
      if (value === "") {
        var ph = document.createElement("span"); ph.className = "adv-num-ph"; ph.textContent = "Your answer"; display.appendChild(ph);
      } else display.textContent = value;
    }
    function press(k) {
      if (!enabled) return;
      if (k === "back") value = value.slice(0, -1);
      else if (k === "clear") value = "";
      else if (k === "sign") value = value.charAt(0) === "-" ? value.slice(1) : "-" + value;
      else if (k === "dot") { if (value.indexOf(".") === -1 && value.length < MAX_LEN) value += (value === "" || value === "-") ? "0." : "."; }
      else if (value.length < MAX_LEN) value += k;
      if (value === "-0") value = "-0";
      paint();
      if (opts.onChange) opts.onChange(value);
    }
    keysEl.addEventListener("click", function (e) {
      var b = e.target.closest(".adv-key"); if (b) press(b.dataset.key);
    });
    document.addEventListener("keydown", function (e) {      // a real keyboard works too
      if (box.style.display === "none" || !enabled || e.ctrlKey || e.metaKey || e.altKey) return;
      var t = e.target; if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable)) return;
      if (/^[0-9]$/.test(e.key)) press(e.key);
      else if (e.key === "." || e.key === ",") press("dot");
      else if (e.key === "-") press("sign");
      else if (e.key === "Backspace") { press("back"); e.preventDefault(); }
      else return;
    });
    paint();
    return {
      el: box,
      /* show: bool, value: string shown, enabled: bool, result: "" | "correct" | "wrong", note: text under the number */
      update: function (o) {
        box.style.display = o.show ? "" : "none";
        if (typeof o.value === "string") { value = o.value; paint(); }
        enabled = !!o.enabled;
        box.classList.toggle("is-off", !enabled);
        keysEl.querySelectorAll("button").forEach(function (b) { b.disabled = !enabled; });
        box.classList.toggle("correct", o.result === "correct");
        box.classList.toggle("wrong", o.result === "wrong");
        note.textContent = o.note || "";
      },
      get: function () { return value; }
    };
  }

  window.AdvAnswer = { cleanNumber: cleanNumber, valid: function (v) { return cleanNumber(v) !== null; },
                       toggleLetter: toggleLetter, has: has, hint: hint, label: label, keypad: keypad };
})();
