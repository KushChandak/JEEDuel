/* The Notebook page (/notebook): first your notebooks, then the saved questions of the one you open.
   Click a saved question (or its Practice button) to open it big, answer it and see right or wrong.
   Needs notebook.js (it provides the note dialog) loaded before it.
   All text from the server is put in with textContent (never innerHTML). */
(function () {
  "use strict";
  function setAdvBadge(img, on) {   // JEE Advanced: small ADV badge in the corner of the question board
    var board = img && img.closest(".board");
    if (!board) return;
    var b = board.querySelector(":scope > .adv-badge");
    if (on && !b) { b = document.createElement("span"); b.className = "adv-badge"; b.textContent = "ADV"; b.title = "JEE Advanced question"; board.appendChild(b); }
    else if (!on && b) b.remove();
  }
  var $ = function (id) { return document.getElementById(id); };
  var SUBJECT_NAME = { physics: "Physics", chemistry: "Chemistry", math: "Math" };
  var NOTE_HINT = "Why did you miss it? What should you remember?";
  var meta = { name_max: 40, note_max: 300 };
  var books = [];
  var loadId = 0;                       // a late answer for a page you already left is ignored
  var loadedBook = null;                // id of the notebook whose questions are in `entries`
  var entries = [];                     // the questions of that notebook, in the order they are shown

  function show(name) {
    ["booksScreen", "bookScreen", "questionScreen"].forEach(function (id) { $(id).hidden = id !== name; });
  }
  function showError(msg) { $("nbError").textContent = msg; $("nbError").hidden = !msg; }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function api(url, body) {
    var opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    return fetch(url, opt).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { return { status: r.status, data: d }; });
    });
  }
  function plural(n) { return n + (n === 1 ? " question" : " questions"); }

  /* The address says where you are:  #book-12 = that notebook,  #book-12/q-345 = its question (entry) 345 opened big. */
  function parseHash() {
    var m = /^#book-(\d+)(?:\/q-(\d+))?$/.exec(location.hash);
    return m ? { book: parseInt(m[1], 10), entry: m[2] ? parseInt(m[2], 10) : null } : { book: null, entry: null };
  }
  function questionHash(bookId, entryId) { return "#book-" + bookId + "/q-" + entryId; }

  /* ---------------------------------------------------------------- 1. your notebooks */
  function loadBooks() {
    var my = ++loadId;
    return api("/api/notebooks").then(function (res) {
      if (my !== loadId) return;
      $("nbLoading").hidden = true;
      if (res.status !== 200) { showError("Couldn't load your notebooks. Reload the page to try again."); return; }
      showError("");
      books = res.data.notebooks || [];
      meta.name_max = res.data.name_max || meta.name_max;
      meta.note_max = res.data.note_max || meta.note_max;
      renderBooks();
      show("booksScreen");
    }).catch(function () { if (my === loadId) { $("nbLoading").hidden = true; showError("Connection problem. Reload the page to try again."); } });
  }

  function renderBooks() {
    var box = $("bookList");
    box.textContent = "";
    books.forEach(function (b) {
      var a = el("a", "nb-bookcard");
      a.href = "#book-" + b.id;
      a.appendChild(el("span", "nb-bookcard-name", b.name));
      a.appendChild(el("span", "nb-bookcard-n", plural(b.count)));
      box.appendChild(a);
    });
    $("bookHint").hidden = books.length === 0;
  }

  function setupNewForm() {
    var plus = $("newBtn"), form = $("newForm"), inp = $("newName"), mk = $("newCreate"), err = $("newErr");
    inp.maxLength = meta.name_max;
    plus.addEventListener("click", function () { plus.hidden = true; form.hidden = false; inp.focus(); });
    $("newCancel").addEventListener("click", function () { form.hidden = true; plus.hidden = false; inp.value = ""; err.textContent = ""; });
    function create() {
      var name = inp.value.trim();
      if (!name) { err.textContent = "Give it a name."; inp.focus(); return; }
      mk.disabled = true; err.textContent = "";
      api("/api/notebooks", { name: name }).then(function (res) {
        mk.disabled = false;
        if (res.status === 201 && res.data.notebook) {
          books.push(res.data.notebook);
          renderBooks();
          inp.value = ""; form.hidden = true; plus.hidden = false;
        } else {
          err.textContent = res.status === 409 ? (res.data.error === "full" ? "You have too many notebooks." : "You already have a notebook with that name.")
                                               : "Couldn't create it. Try again.";
        }
      }).catch(function () { mk.disabled = false; err.textContent = "Couldn't create it. Try again."; });
    }
    mk.addEventListener("click", create);
    inp.addEventListener("keydown", function (ev) { if (ev.key === "Enter") { ev.preventDefault(); create(); } });
  }

  /* ---------------------------------------------------------------- 2. one notebook */
  // Resolves to true when the notebook was loaded and drawn, false otherwise.
  function loadBook(id) {
    var my = ++loadId;
    showError("");
    return api("/api/notebook?status=all&notebook=" + id).then(function (res) {
      if (my !== loadId) return false;
      $("nbLoading").hidden = true;
      if (res.status !== 200) { showError("Couldn't load this notebook. Reload the page to try again."); return false; }
      var d = res.data;
      books = d.notebooks || books;
      meta.note_max = d.note_max || meta.note_max;
      var book = null;
      books.forEach(function (b) { if (b.id === id) book = b; });
      if (!book) { location.hash = ""; return false; }     // not one of mine
      loadedBook = id;
      entries = d.entries || [];
      $("bookTitle").textContent = book.name;
      $("bookCount").textContent = plural(entries.length);
      var box = $("entries");
      box.textContent = "";
      $("emptyMsg").hidden = entries.length > 0;
      entries.forEach(function (e) { box.appendChild(entryCard(e, id)); });
      show("bookScreen");
      window.scrollTo(0, 0);
      return true;
    }).catch(function () {
      if (my === loadId) { $("nbLoading").hidden = true; showError("Connection problem. Reload the page to try again."); }
      return false;
    });
  }

  function entryCard(e, bookId) {
    var card = el("section", "card nb-entry");
    var head = el("div", "nb-meta");
    head.appendChild(el("span", "grow", (SUBJECT_NAME[e.subject] || e.subject) + " \u00b7 " + e.chapter));
    card.appendChild(head);

    // the picture opens the question big (a click, or Enter / Space with the keyboard)
    var board = el("div", "board nb-clickable");
    board.tabIndex = 0;
    board.setAttribute("role", "button");
    board.setAttribute("aria-label", "Open this question to practise it");
    var img = el("img", "nb-img"); img.src = e.image; img.alt = "Saved question"; img.loading = "lazy";
    board.appendChild(img);
    if (e.level === "advanced") { var ab = el("span", "adv-badge"); ab.textContent = "ADV"; board.appendChild(ab); }
    function openIt() { location.hash = questionHash(bookId, e.id); }
    board.addEventListener("click", openIt);
    board.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); openIt(); }
    });
    card.appendChild(board);

    var noteText = el("p", "nb-notetext");
    function showNote() { noteText.textContent = e.note || ""; noteText.hidden = !e.note; noteBtn.textContent = e.note ? "Edit note" : "Add a note"; }

    var acts = el("div", "nb-actions");
    var openBtn = el("button", "nb-notebtn", "Practice");
    openBtn.type = "button";
    openBtn.addEventListener("click", openIt);
    var noteBtn = el("button", "nb-notebtn");
    noteBtn.type = "button"; noteBtn.setAttribute("aria-haspopup", "dialog");
    noteBtn.addEventListener("click", function () {
      window.Notebook.editNote({
        title: "Your note", value: e.note || "", max: meta.note_max, placeholder: NOTE_HINT, saveLabel: "Save",
        onSave: function (v) {
          return api("/api/notebook/" + e.id + "/note", { note: v }).then(function (res) {
            if (res.status !== 200) return res.status === 400 ? "That note is too long." : "Couldn't save the note. Try again.";
            e.note = res.data.note || ""; showNote(); return true;
          });
        },
        onClose: function () { noteBtn.focus(); }
      });
    });
    var rm = el("button", "nb-removebtn", "Remove");
    rm.type = "button";
    var armed = 0;
    rm.addEventListener("click", function () {
      if (Date.now() > armed) {                         // first tap: ask again
        armed = Date.now() + 4000; rm.textContent = "Tap again to remove";
        setTimeout(function () { if (Date.now() >= armed) rm.textContent = "Remove"; }, 4100);
        return;
      }
      rm.disabled = true;
      api("/api/notebook/toggle", { question_id: e.question_id, saved: false }).then(function (res) {
        if (res.status === 200) loadBook(bookId);
        else { rm.disabled = false; rm.textContent = "Couldn't remove. Try again."; armed = 0; }
      }).catch(function () { rm.disabled = false; rm.textContent = "Couldn't remove. Try again."; armed = 0; });
    });
    acts.appendChild(openBtn); acts.appendChild(noteBtn); acts.appendChild(rm);
    card.appendChild(noteText);
    card.appendChild(acts);
    showNote();
    return card;
  }

  /* ---------------------------------------------------------------- 3. one question, big */
  // Answering asks the server (POST /api/notebook/<id>/result): it marks right or wrong and tells us the
  // correct option. The question always STAYS in the notebook. (The server counts right answers in a row
  // and marks the entry "mastered" after a few, but this page lists all of them, so nothing disappears.)
  var q = { index: -1, answered: false, busy: false, bookId: null, sel: "", num: "", pad: null };
  var OPTION_BTNS = [];

  function optionButtons() {
    if (!OPTION_BTNS.length) OPTION_BTNS = Array.prototype.slice.call($("qOptions").querySelectorAll(".opt"));
    return OPTION_BTNS;
  }

  function setFeedback(text, kind) {
    var f = $("qFeedback");
    f.textContent = text || "";
    f.className = "nb-feedback" + (kind ? " " + kind : "");
    f.hidden = !text;
  }

  function typeOf(e) { return (e && e.answer_type) || "single"; }

  // multiple correct: a Submit button after ticking; numerical: keypad + Submit; single: tap an option
  function updateSubmit() {
    var e = entries[q.index], t = typeOf(e), sb = $("qSubmit");
    sb.hidden = t === "single";
    var ready = t === "multiple" ? q.sel !== "" : t === "numerical" ? window.AdvAnswer.valid(q.num) : false;
    sb.disabled = q.answered || q.busy || !!(e && e.locked) || !ready;
  }

  function resetQuestion() {
    q.answered = false; q.busy = false; q.sel = ""; q.num = "";
    var e = entries[q.index], t = typeOf(e), isNum = t === "numerical";
    $("qOptions").style.display = isNum ? "none" : "";
    optionButtons().forEach(function (b) {
      b.classList.remove("correct", "wrong");
      b.setAttribute("aria-pressed", "false");
      b.disabled = !!e.locked;
    });
    if (q.pad) q.pad.update({ show: isNum, value: "", enabled: !e.locked });
    $("qHint").textContent = window.AdvAnswer.hint(t);
    $("qHint").hidden = t === "single";
    $("qRetry").hidden = true;
    $("qNote").hidden = true;                          // the note could give the answer away: shown after you answer
    setFeedback(e.locked ? "This question is in play right now, so its answer is hidden until you finish it." : "", "info");
    updateSubmit();
  }

  function drawStreak(e) {
    var need = 3;
    $("qStreak").textContent = e.status === "mastered" ? "Mastered" : "Streak " + (e.correct_streak || 0) + "/" + need;
    $("qStreak").hidden = false;
  }

  function openQuestion(entryId) {
    var i = -1;
    entries.forEach(function (e, n) { if (e.id === entryId) i = n; });
    if (i < 0) { location.replace("#book-" + loadedBook); return; }     // not in this notebook (any more)
    q.index = i; q.bookId = loadedBook;
    var e = entries[i];
    $("qTitle").textContent = (SUBJECT_NAME[e.subject] || e.subject) + " \u00b7 " + e.chapter;
    $("qCount").textContent = "Question " + (i + 1) + " of " + entries.length;
    $("qImg").src = e.image;
    setAdvBadge($("qImg"), e.level === "advanced");
    drawStreak(e);
    $("qPrev").disabled = i === 0;
    $("qNext").disabled = i === entries.length - 1;
    resetQuestion();
    show("questionScreen");
    window.scrollTo(0, 0);
  }

  function goTo(step) {
    var n = q.index + step;
    if (n < 0 || n >= entries.length) return;
    location.replace(questionHash(q.bookId, entries[n].id));      // replace: the Back button still goes to the notebook
  }

  function onOption(choice) {
    if (q.answered || q.busy || q.index < 0) return;
    var e = entries[q.index];
    if (e.locked) return;
    var t = typeOf(e);
    if (t === "single") { submit(choice); return; }
    if (t === "multiple") {
      q.sel = window.AdvAnswer.toggleLetter(q.sel, choice) || "";
      optionButtons().forEach(function (b) {
        b.setAttribute("aria-pressed", window.AdvAnswer.has(q.sel, b.getAttribute("data-choice")) ? "true" : "false");
      });
      updateSubmit();
    }
  }

  // choice is the answer text: "b", "acd" or "-1.5". The server checks it.
  function submit(choice) {
    if (q.answered || q.busy || q.index < 0) return;
    var e = entries[q.index];
    if (e.locked) return;
    var t = typeOf(e), isNum = t === "numerical";
    q.busy = true;
    var btns = optionButtons();
    btns.forEach(function (b) {
      b.disabled = true;
      if (!isNum) b.setAttribute("aria-pressed", window.AdvAnswer.has(choice, b.getAttribute("data-choice")) ? "true" : "false");
    });
    if (q.pad) q.pad.update({ show: isNum, value: isNum ? choice : "", enabled: false });
    updateSubmit();
    var index = q.index;
    function unlock() {
      q.busy = false;
      btns.forEach(function (b) { b.disabled = false; if (isNum || t === "single") b.setAttribute("aria-pressed", "false"); });
      if (q.pad && isNum) q.pad.update({ show: true, value: choice, enabled: true });
      updateSubmit();
    }
    api("/api/notebook/" + e.id + "/result", { choice: choice }).then(function (res) {
      if (q.index !== index) return;                              // you already moved to another question
      var d = res.data || {};
      if (res.status === 409) {                                   // in play right now
        q.busy = false; e.locked = true; resetQuestion(); return;
      }
      if (res.status !== 200 || (d.result !== "correct" && d.result !== "wrong")) {
        unlock();
        setFeedback("Couldn't check your answer. Try again.", "no");
        return;
      }
      q.busy = false; q.answered = true;
      var letters = d.correct_letters || String(d.correct_option || "").toLowerCase().replace(/[^a-d]/g, "");
      btns.forEach(function (b) {
        var c = b.getAttribute("data-choice");
        b.setAttribute("aria-pressed", "false");
        b.disabled = true;
        if (!isNum && letters.indexOf(c) !== -1) b.classList.add("correct");         // the right answer: green
        else if (!isNum && window.AdvAnswer.has(choice, c)) b.classList.add("wrong"); // your wrong pick: red
      });
      if (q.pad && isNum) q.pad.update({ show: true, value: choice, enabled: false, result: d.result,
                                         note: d.result === "wrong" ? "Correct answer: " + (d.correct_text || d.correct_option) : "" });
      e.status = d.status; e.correct_streak = d.streak; e.times_practiced = d.times_practiced;
      drawStreak(e);
      updateSubmit();
      var need = d.master_streak || 3;
      if (d.result === "correct") {
        setFeedback(d.just_mastered ? "Right! " + need + " in a row: this question is mastered."
                                    : "Right! " + d.streak + " of " + need + " in a row.", "ok");
      } else {
        setFeedback("Not quite. The right answer is " + (d.correct_text || String(d.correct_option || "").toUpperCase()) + ".", "no");
      }
      $("qNote").textContent = e.note || "";
      $("qNote").hidden = !e.note;
      $("qRetry").hidden = false;
      $("qRetry").focus();
    }).catch(function () {
      if (q.index !== index) return;
      unlock();
      setFeedback("Connection problem. Try again.", "no");
    });
  }

  function setupQuestionScreen() {
    optionButtons().forEach(function (b) {
      b.addEventListener("click", function () { onOption(b.getAttribute("data-choice")); });
    });
    q.pad = window.AdvAnswer ? window.AdvAnswer.keypad($("qOptions"), { onChange: function (v) { q.num = v; updateSubmit(); } }) : null;
    $("qSubmit").addEventListener("click", function () {
      var e = entries[q.index];
      if (!e) return;
      if (typeOf(e) === "numerical") { var n = window.AdvAnswer.cleanNumber(q.num); if (n !== null) submit(n); }
      else if (q.sel) submit(q.sel);
    });
    $("qBackBtn").addEventListener("click", function () { location.hash = "#book-" + q.bookId; });
    $("qPrev").addEventListener("click", function () { goTo(-1); });
    $("qNext").addEventListener("click", function () { goTo(1); });
    $("qRetry").addEventListener("click", function () { resetQuestion(); });
    document.addEventListener("keydown", function (ev) {
      if ($("questionScreen").hidden || ev.ctrlKey || ev.metaKey || ev.altKey) return;
      if (document.querySelector("dialog[open]")) return;         // the note box is open
      var t = ev.target && ev.target.tagName;
      if (t === "INPUT" || t === "TEXTAREA" || t === "SELECT") return;
      var k = ev.key.toLowerCase();
      if (k === "a" || k === "b" || k === "c" || k === "d") { ev.preventDefault(); if (typeOf(entries[q.index]) !== "numerical") onOption(k); }
      else if (ev.key === "ArrowLeft") { ev.preventDefault(); goTo(-1); }
      else if (ev.key === "ArrowRight") { ev.preventDefault(); goTo(1); }
      else if (ev.key === "Escape") { ev.preventDefault(); $("qBackBtn").click(); }
    });
  }

  /* ---------------------------------------------------------------- routing */
  function route() {
    var r = parseHash();
    if (r.book == null) { loadedBook = null; loadBooks(); return; }
    if (loadedBook === r.book) {                        // that notebook is already loaded: no need to ask the server again
      if (r.entry != null) openQuestion(r.entry);
      else { show("bookScreen"); window.scrollTo(0, 0); }
      return;
    }
    loadBook(r.book).then(function (ok) { if (ok && r.entry != null) openQuestion(r.entry); });
  }

  document.addEventListener("DOMContentLoaded", function () {
    setupNewForm();
    setupQuestionScreen();
    $("backBtn").addEventListener("click", function () { location.hash = ""; });
    window.addEventListener("hashchange", route);
    // coming back with the Back button: show the current counts, not a stale page
    window.addEventListener("pageshow", function (ev) { if (ev.persisted) { loadedBook = null; route(); } });
    route();
  });
})();