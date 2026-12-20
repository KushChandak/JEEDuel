// JEE Advanced: a small ADV badge in the corner of the question board.
function setAdvBadge(img, on) {
  const board = img && img.closest(".board");
  if (!board) return;
  let b = board.querySelector(":scope > .adv-badge");
  if (on && !b) { b = document.createElement("span"); b.className = "adv-badge"; b.textContent = "ADV"; b.title = "JEE Advanced question"; board.appendChild(b); }
  else if (!on && b) b.remove();
}

// Solo practice: setup -> exam -> result, all drawn on one page.
// The SERVER owns the clock and the correct answers. This page only shows the time
// left that the server reports, saves each answer as it is picked, and shows the
// result the server sends once the run is over.

// Shown on the setup screen only. The exam and result use the numbers the server sends.
// Keep these equal to PRACTICE_MARKS_CORRECT / PRACTICE_MARKS_WRONG in app.py.
const MARKS_CORRECT = 4;
const MARKS_WRONG = -1;

const SUBJECT_LABEL = { physics: "Physics", chemistry: "Chemistry", math: "Math" };
const SYLLABUS_LABEL = { "11": "11th", "12": "12th", "JE": "Full JEE" };

const $ = (id) => document.getElementById(id);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// ---------------------------------------------------------------- helpers
// Builds an element. Text is always set as text (never as HTML), so names that
// come from the server can't inject markup.
function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  Object.entries(props || {}).forEach(([k, v]) => {
    if (v === false || v === null || v === undefined) return;
    if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? "" : v);
  });
  kids.flat().forEach((c) => {
    if (c === null || c === undefined || c === false) return;
    e.append(c.nodeType ? c : document.createTextNode(String(c)));
  });
  return e;
}

// Replaces everything inside an element. replaceChildren() does NOT unpack arrays (it would
// print "[object HTMLButtonElement]"), so lists are flattened here first.
function fill(parent, ...kids) {
  parent.replaceChildren(...kids.flat().filter((c) => c !== null && c !== undefined && c !== false));
}

async function api(path, opts) {
  const response = await fetch(path, opts);
  if (response.status === 401) {
    window.location.href = "/login";
    throw new Error("not logged in");
  }
  let data = null;
  try { data = await response.json(); } catch (err) { /* not JSON */ }
  return { ok: response.ok, status: response.status, data: data || {} };
}

function post(path, obj) {
  return api(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(obj || {}),
  });
}

function pad(n) { return String(n).padStart(2, "0"); }

function formatClock(secs) {                       // 75 -> "01:15", 3700 -> "1:01:40"
  const hrs = Math.floor(secs / 3600);
  const mins = Math.floor((secs % 3600) / 60);
  return (hrs > 0 ? hrs + ":" + pad(mins) : pad(mins)) + ":" + pad(secs % 60);
}

function formatDuration(secs) {                    // 75 -> "1m 15s"
  secs = Math.max(0, Math.round(secs));
  if (secs < 60) return secs + "s";
  const hrs = Math.floor(secs / 3600);
  const mins = Math.floor((secs % 3600) / 60);
  if (hrs > 0) return hrs + "h " + pad(mins) + "m";
  return mins + "m " + pad(secs % 60) + "s";
}

const screens = {
  loading: $("loading"),
  setup: $("setupScreen"),
  exam: $("examScreen"),
  result: $("resultScreen"),
};

function show(name) {
  Object.keys(screens).forEach((k) => { screens[k].hidden = k !== name; });
  document.body.dataset.screen = name;             // the CSS changes the page width from this
  window.scrollTo(0, 0);
}

// ================================================================ 1. SETUP
const countInput = $("count");
const minutesInput = $("minutes");
const startBtn = $("startBtn");
let chapterData = null;      // last answer of /api/practice/chapters
let chapterRequest = 0;      // lets a slow, old answer be ignored
let timeTouched = false;     // true once the player edits the minutes themselves

function checked(name) {
  return document.querySelector('input[name="' + name + '"]:checked').value;
}

function setupError(message) {
  const box = $("setupError");
  box.textContent = message || "";
  box.hidden = !message;
}

function minutesRange() {
  const lo = chapterData ? Math.ceil(chapterData.min_seconds / 60) : 1;
  const hi = chapterData ? Math.floor(chapterData.max_seconds / 60) : 180;
  return [lo, hi];
}

// The chapter <select> is "multiple" (the side panel in chapter-picker.js drives it).
// No chapter picked = all chapters. The first option ("") is the "All chapters" entry.
function selectedChapters() {
  return Array.from($("chapter").selectedOptions).map((o) => o.value).filter(Boolean);
}

function availableQuestions() {
  if (!chapterData) return 0;
  const chosen = selectedChapters();
  if (!chosen.length) return chapterData.total;
  return chapterData.chapters.reduce((sum, c) => sum + (chosen.includes(c.chapter) ? c.count : 0), 0);
}

// "10 questions over 3 chapters" -> "3 or 4 from each chapter"
function splitHint() {
  const k = selectedChapters().length;
  const n = parseInt(countInput.value, 10);
  if (k < 2 || !Number.isInteger(n) || n < 1) return "";
  const lo = Math.floor(n / k);
  return " Split equally: " + (n % k ? lo + " or " + (lo + 1) : lo) + " from each of the " + k + " chapters.";
}

function maxQuestions() {
  return Math.min(chapterData ? chapterData.max_questions : 30, availableQuestions());
}

function updateLimits() {
  const [lo, hi] = minutesRange();
  const available = availableQuestions();
  const max = maxQuestions();

  countInput.max = String(Math.max(max, 1));
  const n = parseInt(countInput.value, 10);
  if (max > 0 && Number.isInteger(n) && n > max) countInput.value = String(max);
  $("countHint").textContent = available === 0
    ? "There are no questions for this choice yet."
    : splitHint().trim();

  minutesInput.min = String(lo);
  minutesInput.max = String(hi);
  if (!timeTouched) {                              // about 2 minutes a question, like the real paper
    const q = parseInt(countInput.value, 10);
    if (Number.isInteger(q) && q > 0) {
      minutesInput.value = String(Math.min(hi, Math.max(lo, q * 2)));
    }
  }
  $("minutesHint").textContent = "Between " + lo + " and " + hi + " minutes.";
  startBtn.disabled = available === 0;
}

async function loadChapters() {
  const mine = ++chapterRequest;
  startBtn.disabled = true;
  const query = "subject=" + encodeURIComponent(checked("subject")) +
                "&syllabus=" + encodeURIComponent(checked("syllabus"));
  let r;
  try {
    r = await api("/api/practice/chapters?" + query);
  } catch (err) {
    r = null;
  }
  if (mine !== chapterRequest) return;             // the player has already changed the choice
  if (!r || !r.ok) {
    setupError("Couldn't load the chapters. Check your connection and change a choice to try again.");
    return;
  }
  setupError("");
  chapterData = r.data;

  const select = $("chapter");
  const previous = selectedChapters();
  fill(select, 
    h("option", { value: "", text: "All chapters" }),
    chapterData.chapters.map((c) => h("option", { value: c.chapter, text: c.chapter }))
  );
  Array.from(select.options).forEach((o) => { o.selected = o.value !== "" && previous.includes(o.value); });
  if (!select.selectedOptions.length) select.options[0].selected = true;     // nothing left = all chapters
  updateLimits();
}

async function startRun(event) {
  event.preventDefault();
  setupError("");
  if (!chapterData) return;

  const n = Number(countInput.value);
  const mins = Number(minutesInput.value);
  const max = maxQuestions();
  const [lo, hi] = minutesRange();
  if (!Number.isInteger(n) || n < 1 || n > max) {
    setupError("Choose between 1 and " + max + " questions.");
    return;
  }
  if (!Number.isInteger(mins) || mins < lo || mins > hi) {
    setupError("Choose between " + lo + " and " + hi + " minutes.");
    return;
  }

  startBtn.disabled = true;
  try {
    const r = await post("/api/practice/start", {
      subject: checked("subject"),
      syllabus: checked("syllabus"),
      chapters: selectedChapters(),                // empty = all chapters; the server splits the questions equally
      num_questions: n,
      time_limit: mins * 60,
    });
    if (r.ok && (r.data.result === "started" || r.data.result === "active")) {
      await loadCurrent();                         // "active" = you already had a run: carry on with it
      return;
    }
    if (r.ok && r.data.result === "not_enough") {
      setupError("Not enough questions match that choice. Lower the number and try again.");
      loadChapters();
    } else {
      setupError("Couldn't start the run. Check your choices and try again.");
    }
  } catch (err) {
    setupError("Couldn't reach the server. Try again.");
  }
  startBtn.disabled = availableQuestions() === 0;
}

async function loadHistory() {
  let r;
  try { r = await api("/api/practice/history"); } catch (err) { return; }
  const runs = r.ok && Array.isArray(r.data.runs) ? r.data.runs : [];
  $("historyCard").hidden = runs.length === 0;
  fill($("historyBody"), runs.map((run) => h("tr", null,
    h("td", { text: run.date }),
    h("td", { text: SUBJECT_LABEL[run.subject] || run.subject }),
    h("td", { text: SYLLABUS_LABEL[run.syllabus] || run.syllabus }),
    h("td", { text: run.score + " / " + run.max_score }),
    h("td", { text: run.correct + " of " + run.num_questions }),
    h("td", { text: run.seconds_used === null ? "-" : formatDuration(run.seconds_used) }),
    h("td", { text: run.xp > 0 ? "+" + run.xp + " XP" : "-" }),
    h("td", null, h("button", {
      class: "navbtn", type: "button", text: "Review",
      "aria-label": "Review the " + (SUBJECT_LABEL[run.subject] || run.subject) + " run from " + run.date,
      onclick: () => showResult(run.session_id),
    }))
  )));
}

function showSetup() {
  show("setup");
  $("markingNote").textContent =
    "Marking: +" + MARKS_CORRECT + " for a right answer, " + MARKS_WRONG.toString().replace("-", "\u2212") +
    " for a wrong one, 0 if you leave it blank. You can change an answer until you finish.";
  loadChapters();
  loadHistory();
}

document.querySelectorAll('input[name="subject"], input[name="syllabus"]').forEach((input) => {
  input.addEventListener("change", () => { setupError(""); loadChapters(); });
});
$("chapter").addEventListener("change", updateLimits);
countInput.addEventListener("input", updateLimits);
minutesInput.addEventListener("input", () => { timeTouched = true; });
$("setupForm").addEventListener("submit", startRun);

// ================================================================ 2. EXAM
const examImg = $("examImg");
const optionButtons = Array.from(document.querySelectorAll(".opt"));
const prevBtn = $("prevBtn");
const nextBtn = $("nextBtn");
const clearBtn = $("clearBtn");
const finishDialog = $("finishDialog");

// JEE Advanced: "multiple correct" ticks options, "numerical" uses a keypad (see adv-answer.js)
const optionsEl = document.querySelector("#examScreen .options");
const advHint = document.createElement("p");
advHint.className = "adv-hint"; advHint.hidden = true;
optionsEl.parentNode.insertBefore(advHint, optionsEl);
const numPad = window.AdvAnswer ? window.AdvAnswer.keypad(optionsEl, { onChange: onNumChange }) : null;
const typeOf = (position) => (run && run.questions[position - 1] && run.questions[position - 1].answer_type) || "single";

let run = null;              // what /api/practice/current sent
let total = 0;               // number of questions in this run
let cur = 1;                 // question position on screen (1 to total)
let choices = {};            // position -> "b" / "acd" / "-1.5" (only answered ones)
let numText = {};            // position -> what is typed on the keypad (numerical questions)
let numTimer = null;         // a typed number is saved a moment after the last key
let pendingSpent = {};       // position -> seconds on screen not yet reported to the server
let shownAt = null;          // performance.now() when the current question appeared
let saveChain = Promise.resolve();   // saves go to the server one at a time, in order
let openedSent = new Set();  // positions already reported as opened
let finishing = false;
let tickId = null;
let secondsAtSync = 0;       // seconds left, as the server said, at the moment of syncAt
let syncAt = 0;
let announced = {};

const positionKey = () => "practicePos:" + run.session_id;

function startExam(state) {
  run = state;
  total = state.questions.length;
  finishing = false;
  choices = {};
  numText = {};
  pendingSpent = {};
  announced = {};
  openedSent = new Set();
  saveChain = Promise.resolve();
  state.questions.forEach((q) => {
    if (q.choice) choices[q.position] = q.choice;
    if (q.choice && q.answer_type === "numerical") numText[q.position] = q.choice;
  });

  // carry on where you were (this tab), else at the first unanswered question
  let start = 0;
  try { start = parseInt(sessionStorage.getItem(positionKey()), 10); } catch (err) { /* private mode */ }
  if (!(start >= 1 && start <= total)) {
    const firstOpen = state.questions.find((q) => !q.choice);
    start = firstOpen ? firstOpen.position : 1;
  }
  cur = start;

  // The clock: the server says how many seconds are left. performance.now() cannot be
  // moved by changing the computer's clock, so we count from it.
  secondsAtSync = state.seconds_left;
  syncAt = performance.now();

  fill($("palette"), Array.from({ length: total }, (_, i) => h("button", {
    class: "pal", type: "button", text: String(i + 1), "aria-label": "Question " + (i + 1),
    onclick: () => go(i + 1),
  })));
  $("examConn").hidden = true;

  show("exam");
  renderQuestion();
  queueOpen(cur);
  shownAt = performance.now();
  clearInterval(tickId);
  tickId = setInterval(tick, 250);
  tick();
}

// Bookmark (saves the question to the notebook, every question type). Remember what the player did on the last question.
const examBM = $("examBookmark");
let bmQid = null;
function renderBookmark(q) {
  if (!examBM || !window.Notebook) return;
  if (bmQid !== null) {
    const prev = run.questions.find((x) => x.question_id === bmQid);
    if (prev) prev.bookmarked = examBM.dataset.saved === "1";
  }
  bmQid = q.question_id;
  window.Notebook.set(examBM, q.question_id, q.bookmarked, "solo");
}

function renderQuestion() {
  const q = run.questions[cur - 1];
  renderBookmark(q);
  if (examImg.dataset.src !== q.image) {
    examImg.dataset.src = q.image;
    examImg.src = q.image;
  }
  setAdvBadge(examImg, q.level === "advanced");
  examImg.alt = "Question " + cur;
  $("examQ").textContent = "Question " + cur + " of " + total;

  const mine = choices[cur] || null;
  const aType = typeOf(cur), isNum = aType === "numerical";
  optionsEl.style.display = isNum ? "none" : "";
  optionButtons.forEach((b) => {
    const on = window.AdvAnswer.has(mine, b.dataset.choice);
    b.classList.toggle("picked", on);
    b.setAttribute("aria-pressed", on ? "true" : "false");
  });
  if (numPad) numPad.update({ show: isNum, value: numText[cur] || "", enabled: !finishing });
  advHint.hidden = aType === "single";
  advHint.textContent = window.AdvAnswer.hint(aType);
  prevBtn.disabled = cur <= 1;
  nextBtn.disabled = cur >= total;
  clearBtn.disabled = !mine && !numText[cur];

  const answered = Object.keys(choices).length;
  $("examAnswered").textContent = answered + " of " + total + " answered";
  Array.from($("palette").children).forEach((b, i) => {
    b.classList.toggle("answered", Boolean(choices[i + 1]));
    b.classList.toggle("current", i + 1 === cur);
    if (i + 1 === cur) b.setAttribute("aria-current", "true"); else b.removeAttribute("aria-current");
  });

  [cur + 1, cur + 2].forEach((p) => {              // load the next images ahead of time
    if (p <= total) new Image().src = run.questions[p - 1].image;
  });
}

function flushTime() {                             // add the time on screen to this question
  if (shownAt === null) return;
  const now = performance.now();
  pendingSpent[cur] = (pendingSpent[cur] || 0) + (now - shownAt) / 1000;
  shownAt = now;
}

function go(position) {
  if (finishing || position < 1 || position > total || position === cur) return;
  flushTime();
  if (numTimer) { clearTimeout(numTimer); numTimer = null; queueSave(cur); }       // a number still waiting to be saved
  else if ((pendingSpent[cur] || 0) >= 1) queueSave(cur);   // report the time spent on the question we leave
  cur = position;
  try { sessionStorage.setItem(positionKey(), String(cur)); } catch (err) { /* ignore */ }
  renderQuestion();
  queueOpen(cur);
  shownAt = performance.now();
}

function onNumChange(text) {                          // a key on the numerical keypad
  if (finishing || typeOf(cur) !== "numerical") return;
  if (text === "") delete numText[cur]; else numText[cur] = text;
  const v = window.AdvAnswer.cleanNumber(text);
  if (v === null) delete choices[cur]; else choices[cur] = v;       // "-" or "" is not an answer yet
  renderQuestion();
  clearTimeout(numTimer);
  const position = cur;
  numTimer = setTimeout(() => { numTimer = null; queueSave(position); }, 600);
}

function pick(choice) {
  if (finishing || typeOf(cur) === "numerical") return;
  if (typeOf(cur) === "multiple") {                    // tick / untick: the answer is the exact set
    const next = window.AdvAnswer.toggleLetter(choices[cur], choice);
    if (next === null) delete choices[cur]; else choices[cur] = next;
  } else if (choices[cur] === choice) delete choices[cur];    // pressing the same option again clears it
  else choices[cur] = choice;
  flushTime();
  renderQuestion();
  queueSave(cur);
}

function clearAnswer() {
  if (finishing || (!choices[cur] && !numText[cur])) return;
  delete choices[cur];
  delete numText[cur];
  flushTime();
  renderQuestion();
  queueSave(cur);
}

// Saving. Each job sends whatever the choice for that question is AT THAT MOMENT, so
// a retry can never save something older. Jobs run one after another.
function queueSave(position) {
  saveChain = saveChain.then(() => doSave(position)).catch(() => {});
}

// Tell the server a question was shown. Only opened questions can count as skipped.
function queueOpen(position) {
  if (openedSent.has(position)) return;
  const sid = run.session_id;
  saveChain = saveChain.then(async () => {
    for (let attempt = 0; attempt < 4; attempt++) {
      try {
        const r = await post("/api/practice/" + sid + "/open", { position: position });
        if (r.ok) { openedSent.add(position); return; }
        if (r.status === 400 || r.status === 404) return;
      } catch (err) { /* network problem: try again below */ }
      await sleep(1500);
    }
  }).catch(() => {});
}

async function doSave(position) {
  const sid = run.session_id;
  for (let attempt = 0; attempt < 4; attempt++) {
    const spent = pendingSpent[position] || 0;
    try {
      const r = await post("/api/practice/" + sid + "/answer", {
        position: position,
        choice: choices[position] || null,
        time_spent: Math.round(spent * 10) / 10,
      });
      if (r.ok) {
        pendingSpent[position] = Math.max(0, (pendingSpent[position] || 0) - spent);
        $("examConn").hidden = true;
        if (r.data.result === "closed" && !finishing && run && run.session_id === sid) {
          finishing = true;                        // the server already ended the run (time ran out)
          clearInterval(tickId);
          showResult(sid);
        }
        return;
      }
      if (r.status === 400 || r.status === 404) return;   // retrying can't fix these
    } catch (err) { /* network problem: try again below */ }
    $("examConn").hidden = false;
    await sleep(1500);
  }
}

function tick() {
  const left = secondsAtSync - (performance.now() - syncAt) / 1000;
  const secs = Math.max(0, Math.ceil(left));
  const timer = $("examTimer");
  timer.textContent = formatClock(secs);
  timer.classList.toggle("low", secs <= 60);

  // a spoken warning for screen readers, twice per run
  if (run.time_limit > 600 && secs <= 300 && !announced.five) {
    announced.five = true;
    $("timeAnnounce").textContent = "Five minutes left.";
  }
  if (run.time_limit > 120 && secs <= 60 && !announced.one) {
    announced.one = true;
    $("timeAnnounce").textContent = "One minute left.";
  }
  if (left <= 0) finishRun();
}

function askFinish() {
  if (finishing) return;
  const answered = Object.keys(choices).length;
  const open = total - answered;
  $("finishText").textContent = open > 0
    ? "You have answered " + answered + " of " + total + ". The " + open + " unanswered " +
      (open === 1 ? "question scores" : "questions score") + " 0."
    : "You have answered all " + total + " questions.";
  if (typeof finishDialog.showModal === "function") finishDialog.showModal();
  else if (window.confirm("Finish this run now?")) finishRun();
}

async function finishRun() {
  if (finishing) return;
  finishing = true;
  clearInterval(tickId);
  if (finishDialog.open) finishDialog.close();
  flushTime();
  if (numTimer) { clearTimeout(numTimer); numTimer = null; }
  queueSave(cur);
  await saveChain;                                 // let the last answers reach the server first

  const sid = run.session_id;
  for (;;) {
    try {
      const r = await post("/api/practice/" + sid + "/finish");
      if (r.ok) break;
      if (r.status === 404) { showSetup(); return; }
    } catch (err) { /* network problem: try again */ }
    $("examConn").hidden = false;
    await sleep(2000);
  }
  $("examConn").hidden = true;
  await showResult(sid);
}

optionButtons.forEach((b) => b.addEventListener("click", () => pick(b.dataset.choice)));
prevBtn.addEventListener("click", () => go(cur - 1));
nextBtn.addEventListener("click", () => go(cur + 1));
clearBtn.addEventListener("click", clearAnswer);
$("finishBtn").addEventListener("click", askFinish);
$("keepGoingBtn").addEventListener("click", () => finishDialog.close());
$("finishNowBtn").addEventListener("click", finishRun);

document.addEventListener("keydown", (e) => {
  if (screens.exam.hidden || finishing || finishDialog.open) return;
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  const tag = e.target && e.target.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || document.querySelector("dialog[open]")) return;   // typing a notebook note
  const k = e.key.toLowerCase();
  const isNum = typeOf(cur) === "numerical";         // on a numerical question the keypad (adv-answer.js) takes the keys
  if (!isNum && k.length === 1 && "abcd".includes(k)) pick(k);
  else if (!isNum && k.length === 1 && "1234".includes(k)) pick("abcd"[Number(k) - 1]);
  else if (k === "arrowright") go(cur + 1);
  else if (k === "arrowleft") go(cur - 1);
  else if (!isNum && (k === "backspace" || k === "delete")) clearAnswer();
  else if (isNum && k === "delete") clearAnswer();
});

// Only count time while the tab is visible.
document.addEventListener("visibilitychange", () => {
  if (!run || finishing || screens.exam.hidden) return;
  if (document.hidden) { flushTime(); shownAt = null; }
  else shownAt = performance.now();
});

// ================================================================ 3. RESULT
let reviewRows = [];

// "units_dimensions" -> "Units Dimensions" (display only)
function prettyChapter(name) {
  return String(name).replace(/_/g, " ").replace(/(^|\s)(\S)/g, (m, sp, c) => sp + c.toUpperCase());
}

function chapterLabel(stored) {                    // the server stores several chapters as "A; B; C"
  if (!stored) return "All chapters";
  const list = stored.split("; ");
  return list.length > 2 ? list.length + " chapters" : list.map(prettyChapter).join(" + ");
}

async function showResult(sid) {
  let r = null;
  try { r = await api("/api/practice/" + sid + "/result"); } catch (err) { r = null; }
  if (!r || !r.ok) {
    showSetup();
    setupError("Couldn't load that result.");
    return;
  }
  const d = r.data;
  if (d.result === "active") { await loadCurrent(); return; }   // not over yet: go back to the exam

  const where = (SUBJECT_LABEL[d.subject] || d.subject) + " \u00b7 " + (SYLLABUS_LABEL[d.syllabus] || d.syllabus) +
                " \u00b7 " + chapterLabel(d.chapter) + " \u00b7 " + d.num_questions +
                " question" + (d.num_questions === 1 ? "" : "s");
  const how = d.finish_reason === "time_up" ? "Time's up." : "You finished the run.";
  $("resultInfo").textContent = how + " " + where;

  const score = $("resultScore");
  score.className = "score" + (d.score > 0 ? " win" : d.score < 0 ? " loss" : "");
  score.replaceChildren(String(d.score), h("small", { text: "out of " + d.max_score + " marks" }));

  const attempted = d.correct + d.wrong;
  $("rsCorrect").textContent = d.correct;
  $("rsWrong").textContent = d.wrong;
  $("rsSkipped").textContent = d.skipped;
  $("rsUnopened").textContent = d.unopened || 0;
  $("rsAccuracy").textContent = attempted > 0 ? Math.round((d.correct / attempted) * 100) + "%" : "-";
  $("rsTime").textContent = d.seconds_used === null ? "-" : formatDuration(d.seconds_used);

  // XP row (only on finished runs)
  if (typeof d.xp === "number" && d.xp > 0) {
    const xpRow = document.createElement("div");
    xpRow.className = "stats";
    xpRow.innerHTML = '<div><strong>+' + d.xp + '</strong><small>XP earned</small></div>' +
                      '<div><strong>' + d.correct + '</strong><small>correct @ 1.5 XP each</small></div>';
    if (typeof d.xp_full === "number" && d.xp_full > d.xp) {
      xpRow.innerHTML += '<div class="stats-cap">Daily cap (' + d.xp_cap + ' XP/24h) reached — ' +
                         (d.xp_full - d.xp) + ' XP was held back.</div>';
    }
    $("resultStats").appendChild(xpRow);
  }

  reviewRows = d.review;
  buildReview("all");
  show("result");
}

function buildReview(filter) {
  const counts = { all: reviewRows.length, wrong: 0, skipped: 0, correct: 0, unopened: 0 };
  reviewRows.forEach((q) => { counts[q.status] += 1; });

  const names = [["all", "All"], ["wrong", "Wrong"], ["skipped", "Skipped"], ["correct", "Correct"], ["unopened", "Not opened"]];
  fill($("reviewFilters"), names.map(([key, label]) => h("button", {
    class: "navbtn", type: "button", text: label + " (" + counts[key] + ")",
    "aria-pressed": key === filter ? "true" : "false",
    onclick: () => buildReview(key),
  })));

  // your answer green when right / red when wrong, the correct answer always green
  const reviewOpts = (q) => {
    const m = q.marks || {};
    if (q.answer_type === "numerical") {
      const box = (cls, label, val) => h("div", { class: "rv-numbox " + cls }, h("small", { text: label }), h("b", { text: val }));
      return h("div", { class: "rv-num" },
        box(m.answered ? (m.ok ? "correct" : "wrong") : "none", "Your answer", m.answered ? m.mine_text : "-"),
        box("correct", "Correct answer", m.correct_text || "-"));
    }
    return h("div", { class: "options rv-options" }, "abcd".split("").map((c) => {
      const right = (m.correct_letters || "").includes(c), pick = (m.mine || "").includes(c);
      return h("div", { class: "opt rv-opt" + (right ? " correct" : "") + (pick && !right ? " wrong" : "") + (pick ? " yours" : "") },
        h("span", { text: c.toUpperCase() }),
        pick ? h("span", { class: "rv-mine", text: "Your answer" }) : null);
    }));
  };
  const bookmarkBtn = (q) => {
    const b = h("button", { type: "button", class: "bookmark", "data-qid": String(q.question_id), "data-saved": q.bookmarked ? "1" : "0", "data-source": "solo" });
    if (window.Notebook) window.Notebook.init(b);
    return b;
  };
  const mine = (q) => q.your_text || (q.your_choice ? q.your_choice.toUpperCase() : "-");
  const right = (q) => q.correct_text || (q.correct ? q.correct.toUpperCase() : "-");
  fill($("reviewList"), reviewRows.map((q) => h("div", { class: "row", hidden: filter !== "all" && q.status !== filter },
    h("div", { class: "rowhead" },
      h("strong", { text: "Question " + q.position }),
      h("span", { class: "chapter", text: prettyChapter(q.chapter) }),
      window.AdvAnswer.label(q.answer_type) ? h("span", { class: "adv-tag", text: window.AdvAnswer.label(q.answer_type) }) : null,
      h("span", { class: "tag " + q.status, text: q.status === "correct" ? "Correct" : q.status === "wrong" ? "Wrong" : q.status === "unopened" ? "Not opened" : "Skipped" }),
      bookmarkBtn(q)
    ),
    h("p", { text: "Time on it: " + formatDuration(q.time_spent) }),
    h("div", { class: "board" }, h("img", { src: q.image, alt: "Question " + q.position, loading: "lazy" }),
      q.level === "advanced" ? h("span", { class: "adv-badge", text: "ADV", title: "JEE Advanced question" }) : null),
    reviewOpts(q)
  )));
}

$("againBtn").addEventListener("click", showSetup);

// ================================================================ start
async function loadCurrent() {
  let r;
  try {
    r = await api("/api/practice/current");
  } catch (err) {
    showSetup();
    setupError("Couldn't reach the server. Try again.");
    return;
  }
  if (r.ok && r.data.active) startExam(r.data);
  else if (r.ok && r.data.finished_id) showResult(r.data.finished_id);   // its time ran out while you were away
  else showSetup();
}

loadCurrent();