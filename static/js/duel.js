<<<<<<< HEAD
// The server runs the game and decides everything; this page shows the state the server
// pushes over its socket and sends the player's answer.
// Flow for a question: pick A/B/C/D (you can change your mind), then press Submit.
const $ = (id) => document.getElementById(id);
const buttons = Array.from(document.querySelectorAll(".opt"));
const submitBtn = $("submit");
const skipBtn = $("skipBtn");
const skipNote = $("skipNote");
const awayNote = $("awayNote");
const reportBtn = $("reportBtn");
const reactBtn = $("reactBtn");
const reactTray = $("reactTray");
const reactButtons = Array.from(document.querySelectorAll(".react"));
const myBubble = $("myBubble");
const oppBubble = $("oppBubble");

let state = null;        // latest state from the server
let deadline = 0;        // browser time (ms) when the running countdown ends
let lockoutDeadline = 0; // browser time (ms) when the opponent's solving window ends
let selected = null;     // the option I have highlighted but not submitted yet
let submitted = null;    // {q, choice}: my submitted answer, kept until the server confirms
let feedbackMsg = "";    // result of my last answer ("You got the point!", ...)
let shownImage = "";
let shownFormula = "";   // "slot|question text" of the formula question on screen (Formula rapid fire)
let lastQ = 0;
let qStartMs = 0;        // browser time (ms) when the current question was shown (for the clock)
let confettiQ = 0;      // last question I threw confetti for
let popQ = 0;           // last question the score pop / "+1" was shown for
let sending = false;
let lockEnd = 0;        // browser time (ms) when the 10 s option lock ends (duels only; the server sends lock_left)
let reportArmedUntil = 0;  // "Tap again to confirm" is active until this time (ms)
let warnUntil = 0;        // show the "you left the tab" warning until this time (ms)
let leftDuringQuestion = false;
let skipSending = false;  // a skip request is on its way
const REACT_COOLDOWN = 2; // seconds between reactions (the server enforces this too)
const REACT_SHOW = 4;     // seconds a reaction bubble stays on screen
const seenReaction = { me: 0, opp: 0 };  // last reaction id shown for each side

// ---- sounds: made in the browser with Web Audio, so no sound files are needed
let soundOn = true;
// (stored as "On" / "Off", so compare case-insensitively: "Off" used to read back as on)
try { soundOn = (localStorage.getItem("duelSound") || "On").toLowerCase() !== "off"; } catch (err) {}
let audioCtx = null;
let audioUnlocked = false;                         // the audio clock stays frozen until a real gesture

function getAudio() {                              // browsers only allow sound after a click
  try {
    if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    if (audioCtx.state === "suspended") {
      audioCtx.resume();
      // A suspended clock does not move, so sounds scheduled now would all fire together later.
      // Skip them until the page has had a gesture instead of queueing them.
      if (!audioUnlocked) return null;
    }
  } catch (err) { audioCtx = null; }
  return audioCtx;
}

// The first tap or keypress anywhere unlocks sound for the rest of the page.
["pointerdown", "keydown", "touchstart"].forEach((type) =>
  document.addEventListener(type, () => { audioUnlocked = true; getAudio(); },
                            { once: true, passive: true }));

function beep(ctx, freq, start, length, type, volume) {
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  osc.type = type;
  osc.frequency.value = freq;
  const t = ctx.currentTime + start;
  gain.gain.setValueAtTime(0.0001, t);
  gain.gain.exponentialRampToValueAtTime(volume, t + 0.02);
  gain.gain.exponentialRampToValueAtTime(0.0001, t + length);
  osc.connect(gain);
  gain.connect(ctx.destination);
  osc.start(t);
  osc.stop(t + length + 0.05);
}

// a note that slides from one pitch to another (used for the soft "wrong" sound)
function slide(ctx, from, to, start, length, type, volume) {
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  osc.type = type;
  const t = ctx.currentTime + start;
  osc.frequency.setValueAtTime(from, t);
  osc.frequency.exponentialRampToValueAtTime(to, t + length);
  gain.gain.setValueAtTime(0.0001, t);
  gain.gain.exponentialRampToValueAtTime(volume, t + 0.03);
  gain.gain.exponentialRampToValueAtTime(0.0001, t + length);
  osc.connect(gain);
  gain.connect(ctx.destination);
  osc.start(t);
  osc.stop(t + length + 0.05);
}

// a burst of noise through a sweeping band-pass (the V/S intro's whoosh and impact)
function noise(ctx, start, length, from, to, volume) {
  const size = Math.max(1, Math.floor(ctx.sampleRate * length));
  const buf = ctx.createBuffer(1, size, ctx.sampleRate);
  const data = buf.getChannelData(0);
  for (let i = 0; i < size; i++) data[i] = Math.random() * 2 - 1;
  const src = ctx.createBufferSource();
  src.buffer = buf;
  const filter = ctx.createBiquadFilter();
  filter.type = "bandpass";
  filter.Q.value = 0.8;
  const t = ctx.currentTime + start;
  filter.frequency.setValueAtTime(from, t);
  filter.frequency.exponentialRampToValueAtTime(to, t + length);
  const gain = ctx.createGain();
  gain.gain.setValueAtTime(0.0001, t);
  gain.gain.exponentialRampToValueAtTime(volume, t + length * 0.35);
  gain.gain.exponentialRampToValueAtTime(0.0001, t + length);
  src.connect(filter);
  filter.connect(gain);
  gain.connect(ctx.destination);
  src.start(t);
  src.stop(t + length + 0.05);
}

function playSound(kind) {
  if (!soundOn) return;
  const ctx = getAudio();
  if (!ctx) return;
  if (kind === "correct") {                        // subtle soft chime: two quiet rising notes
    beep(ctx, 784, 0, 0.14, "sine", 0.09);
    beep(ctx, 1047, 0.09, 0.26, "sine", 0.09);
  } else if (kind === "wrong") {                   // soft two-step "uh-oh": a falling slide, no harsh buzz
    slide(ctx, 330, 247, 0, 0.22, "triangle", 0.2);
    slide(ctx, 247, 165, 0.2, 0.38, "triangle", 0.2);
  } else if (kind === "whoosh") {                  // V/S intro: the letters flying in
    noise(ctx, 0, 0.3, 300, 2600, 0.07);
  } else if (kind === "hit") {                     // V/S intro: the letters collide
    noise(ctx, 0, 0.16, 1800, 120, 0.16);
    slide(ctx, 190, 55, 0, 0.28, "sine", 0.26);
  } else if (kind === "card") {                    // round title card: a softer cousin of the "hit"
    noise(ctx, 0, 0.12, 1400, 140, 0.1);
    slide(ctx, 160, 60, 0, 0.22, "sine", 0.2);
  } else if (kind === "final") {                   // FINAL ROUND card: heavier hit plus a short rising note
    noise(ctx, 0, 0.2, 2000, 100, 0.15);
    slide(ctx, 190, 50, 0, 0.35, "sine", 0.26);
    beep(ctx, 523, 0.12, 0.35, "triangle", 0.07);
  } else if (kind === "tick") {                    // question-count reel: one click per number passing
    beep(ctx, 1100, 0, 0.035, "square", 0.035);
  } else if (kind === "land") {                    // question-count reel: it stops on the real number
    noise(ctx, 0, 0.12, 1400, 140, 0.1);
    slide(ctx, 160, 60, 0, 0.22, "sine", 0.2);
    beep(ctx, 659, 0.1, 0.3, "triangle", 0.08);
    beep(ctx, 880, 0.2, 0.4, "triangle", 0.07);
  }
}

const soundBtn = $("soundBtn");
function showSoundBtn() { soundBtn.textContent = "Sound: " + (soundOn ? "On" : "Off"); }
soundBtn.addEventListener("click", () => {
  soundOn = !soundOn;
  try { localStorage.setItem("duelSound", soundOn ? "On" : "Off"); } catch (err) {}
  showSoundBtn();
  if (soundOn) playSound("correct");               // short preview, also unlocks audio
});
showSoundBtn();

function render(s) {
  state = s;
  if (s.phase === "finished") { window.location.replace("/result/" + CODE); return; }
  if (s.phase === "waiting")  { window.location.replace("/lobby/" + CODE);  return; }

  $("oppName").textContent = s.opponent;
  // a bot can't be reported, and a bot match gives no XP: hide the button, show the note
  reportBtn.hidden = !!s.vs_bot;
  $("botNote").hidden = !s.vs_bot;
  $("myScore").textContent = s.my_score;
  $("oppScore").textContent = s.opp_score;
  // display_no skips the skipped questions ("Question 2 of 3"); question_no is the
  // server's slot number and is only used for logic and for what we send back
  // (during the countdown the count is hidden until the reel has landed: see updateCountLabel)
  if (s.phase !== "countdown") $("qLabel").textContent = "Question " + (s.display_no || s.question_no) + " of " + s.total;

  if (s.phase === "countdown") {
    // cinematic V/S intro, synced to the server's countdown (see vs-intro.js)
    if (window.VSIntro) VSIntro.start(s.seconds_to_start, ME, s.opponent);
    $("countdownBox").hidden = false;
    $("questionBox").hidden = true;
    $("timer").textContent = "";
    deadline = Date.now() + s.seconds_to_start * 1000;
    updateCountLabel();
    return;
  }

  $("countdownBox").hidden = true;
  $("questionBox").hidden = false;
  if (window.VSIntro) VSIntro.end();               // safety: never leave the intro over a live question
  if (window.CountReel) CountReel.end();           // same for the question-count reel
  if (s.phase === "question" && window.RoundCard) RoundCard.end();   // the next question started: no card over it

  if (s.question_no !== lastQ) {                  // a new question started
    lastQ = s.question_no;
    // clock start: if the server sends s.elapsed (seconds since the question was
    // shown) use it, so a page reload does not reset the clock; otherwise start now
    qStartMs = Date.now() - (typeof s.elapsed === "number" ? Math.max(0, s.elapsed) * 1000 : 0);
    selected = null;
    submitted = null;
    feedbackMsg = "";
  }
  if (s.image && s.image !== shownImage) {
    shownImage = s.image;
    $("question_img").src = s.image;
  }
  paintFormulaQuestion(s);
  if (s.phase === "reveal") {
    deadline = Date.now() + s.seconds_to_next * 1000;
  }
  if (s.phase === "question" && s.lockout_active) {
    lockoutDeadline = Date.now() + Math.max(0, s.lockout_seconds_left || 0) * 1000;
  } else {
    lockoutDeadline = 0;
  }

  // what I have already submitted for this question (server is the truth)
  const mine = s.my_choice || (submitted && submitted.q === s.question_no ? submitted.choice : null);
  const lockedOut = s.phase === "question" && !!s.my_locked_out;
  const lockoutActive = s.phase === "question" && !!s.lockout_active;
  const optLocked = s.phase === "question" && Date.now() < lockEnd;      // first seconds of the question: options locked
  const canPick = s.phase === "question" && mine === null && !lockedOut && !optLocked;
  showOptionLock(optLocked && mine === null && !lockedOut);

  buttons.forEach((b) => {
    const c = b.dataset.choice;
    b.disabled = !canPick;
    b.classList.toggle("picked", (mine === null ? selected === c : mine === c) && s.phase === "question");
    b.classList.toggle("correct", s.phase === "reveal" && s.correct_option === c);
    b.classList.toggle("wrong", s.phase === "reveal" && mine === c && s.correct_option !== c);
  });
  submitBtn.disabled = !canPick || selected === null || sending;
  submitBtn.hidden = s.phase === "reveal" || lockedOut;

  // During a wrong-answer lockout, neither player can skip. The player who answered
  // incorrectly is locked out of every gameplay control; React remains available.
  const skipAvailable = s.phase === "question" && s.skips_left > 0 && !lockoutActive;
  skipBtn.hidden = !skipAvailable || lockedOut;
  skipBtn.disabled = mine !== null || skipSending;
  soundBtn.disabled = lockedOut;
  reportBtn.disabled = lockedOut || !!s.reported;
  reactBtn.disabled = false;
  skipBtn.textContent = s.my_skip ? "Cancel skip" : "Skip question";
  skipNote.textContent = !skipAvailable || mine !== null ? ""
    : s.my_skip ? "Waiting for opponent to skip."
    : s.opp_skip ? "Opponent wants to skip." : "";

  if (s.phase === "reveal" && s.q_winner === "me" && confettiQ !== s.question_no) {
    confettiQ = s.question_no;                     // once per question
    if (window.confetti) window.confetti();
  }
  if (s.phase === "reveal" && (s.q_winner === "me" || s.q_winner === "opponent") && popQ !== s.question_no) {
    popQ = s.question_no;                          // once per question, for either side
    if (s.q_winner === "me") flyScoreBonus($("myScore"), "+1", "good");   // "+1" flies up from my score
    else flyScoreBonus($("oppScore"), "", "bad");                         // their score pops (no +1 for me)
  }

  let msg = feedbackMsg;
  if (s.phase === "reveal" && s.away_loss) {
    // the server decided: the player whose tab was hidden too long loses the question
    msg = s.away_loss === "me" ? "You left the tab. Question lost."
        : s.away_loss === "opponent" ? "Opponent left the tab."
            + (s.q_winner === "me" ? " You got the point." : "")
        : "You both left the tab. No point.";
  } else if (s.phase === "reveal" && s.skipped) {
    msg = "Question skipped. An extra question is added.";
  } else if (s.phase === "reveal") {
    msg = s.q_winner === "me" ? "You got the point."
        : s.q_winner === "opponent" ? "Opponent got the point."
        : "No point.";
  } else if (lockoutActive && s.my_locked_out) {
    msg = "Wrong. Opponent is solving.";
  } else if (lockoutActive) {
    msg = "Opponent got it wrong. " +
          Math.ceil(s.lockout_seconds_left || 0) + " seconds to solve it.";
  } else if (!msg && mine) {
    msg = "Answer sent. Waiting for opponent.";
  }
  $("feedback").textContent = msg;
  renderAwayNote();
  renderReactions(s);

  if (s.reported) {                                // already reported this rival in this duel
    reportBtn.disabled = true;
    reportBtn.textContent = "Player reported";
  }
}

// Only a short warning after you come back to the tab (and a note when the opponent leaves).
// The rule and its time limit are never shown. The server does the real counting.
// Formula rapid fire: the question is text and each option reads "A  <formula>" (drawn by KaTeX).
// A normal duel has s.formula = null and keeps the image.
function paintFormulaQuestion(s) {
  const board = $("question_img").parentNode, box = $("formulaBox");
  if (!box) return;
  const f = s.formula;
  board.hidden = !!f;
  box.hidden = !f;
  document.querySelector(".options").classList.toggle("formula", !!f);
  if (!f) return;
  const key = s.question_no + "|" + f.question;
  if (key === shownFormula) return;                     // already drawn: state pushes arrive all the time
  shownFormula = key;
  $("formulaQ").textContent = f.question;
  buttons.forEach((b) => {
    const c = b.dataset.choice;
    if (!b.querySelector(".opt-l")) {                   // first time: letter circle + formula text (keeps the lock icon)
      if (b.firstChild && b.firstChild.nodeType === 3) b.removeChild(b.firstChild);
      const l = document.createElement("span"); l.className = "opt-l"; l.textContent = c.toUpperCase();
      const t = document.createElement("span"); t.className = "opt-f";
      b.insertBefore(t, b.firstChild); b.insertBefore(l, t);
      b.classList.add("has-formula");
    }
    b.querySelector(".opt-f").textContent = f.options[c];
  });
  if (window.renderMathInElement) {
    const opts = { delimiters: [{ left: "$$", right: "$$", display: true }, { left: "$", right: "$", display: false }], throwOnError: false };
    renderMathInElement($("formulaQ"), opts);
    buttons.forEach((b) => renderMathInElement(b.querySelector(".opt-f"), opts));
  }
}

function renderAwayNote() {
  let msg = "";
  if (state && state.phase === "question") {
    // No rule text and no time limit is ever shown, so nobody can plan around it.
    if (Date.now() < warnUntil) msg = "Don't leave the tab.";
    else if (state.opp_away) msg = "Opponent left the tab.";
  }
  if (awayNote.textContent !== msg) awayNote.textContent = msg;
}

function clockText(secs) {                        // 75 -> "1:15"
  return Math.floor(secs / 60) + ":" + String(secs % 60).padStart(2, "0");
}

// The count is random and a surprise: the top bar stays empty during the countdown and shows
// "N questions" once the reel has landed (count-reel.js ends the same moment, END seconds before
// the start). If the reel could not run (reload late, no GSAP) the label still appears then.
const COUNT_REVEAL_AT = 2;
function updateCountLabel() {
  if (!state || state.phase !== "countdown") return;
  const secs = (deadline - Date.now()) / 1000;
  const text = secs <= COUNT_REVEAL_AT ? state.total + " questions" : "\u00a0";
  if ($("qLabel").textContent !== text) $("qLabel").textContent = text;
}

const LOCK_NOTE = $("lockNote");
const LOCK_TOTAL = 10;                             // seconds of the option lock (QUESTION_LOCK_SECONDS in app.py); only used for the thin bar
function paintLock() {                             // number + the thin bar that drains under it
  const left = Math.max(0, (lockEnd - Date.now()) / 1000);
  $("lockLeft").textContent = Math.max(1, Math.ceil(left));
  LOCK_NOTE.style.setProperty("--p", Math.min(1, left / LOCK_TOTAL).toFixed(3));
}
function showOptionLock(on) {
  buttons.forEach((b) => b.classList.toggle("dl-locked", on));
  if (!LOCK_NOTE) return;
  LOCK_NOTE.hidden = !on;
  if (on) paintLock();
}

function renderTimer() {                           // runs 5 times a second
  if (!state) return;
  if (lockEnd) {                                   // option lock: count down, then unlock everything
    if (Date.now() >= lockEnd) { lockEnd = 0; render(state); }
    else if (state.phase === "question" && LOCK_NOTE) paintLock();
  }
  renderBotBubble();
  renderAwayNote();
  if (reportArmedUntil && Date.now() > reportArmedUntil && !reportBtn.disabled) {
    reportArmedUntil = 0;                          // nobody confirmed: back to normal
    reportBtn.textContent = "Report player";
  }
  const left = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
  if (state.phase === "countdown") {
    const big = $("countdown");
    if (window.VSIntro) VSIntro.tick((deadline - Date.now()) / 1000);
    // slot-machine reveal of the question count (see count-reel.js)
    if (window.CountReel) CountReel.tick((deadline - Date.now()) / 1000, { key: CODE, total: state.total });
    updateCountLabel();
    big.textContent = left > 0 ? left : "Go!";
    big.classList.toggle("go", left <= 0);
  } else if (state.phase === "question") {
    if (state.lockout_active) {
      const lockLeft = Math.max(0, Math.ceil((lockoutDeadline - Date.now()) / 1000));
      $("timer").textContent = (state.my_locked_out ? "Opponent solving · " : "Your turn · ")
        + clockText(lockLeft);
    } else if (state.time_limit) {
      // Formula rapid fire: a countdown (the server closes the question at 0)
      const t = qStartMs ? Math.max(0, Math.ceil(state.time_limit - (Date.now() - qStartMs) / 1000)) : state.time_limit;
      $("timer").textContent = "Time left " + clockText(t);
      $("timer").classList.toggle("urgent", t <= 5);
    } else {
      // no time limit on a normal question: show how long it has been open
      $("timer").textContent = qStartMs
        ? "Time " + clockText(Math.max(0, Math.floor((Date.now() - qStartMs) / 1000))) : "";
    }
  } else if (state.phase === "reveal") {
    $("timer").classList.remove("urgent");
    // round title card in the last second or so of the pause (not after the final question: the result follows)
    if (window.RoundCard && state.has_next) {
      RoundCard.tick((deadline - Date.now()) / 1000, {
        key: state.question_no,
        next: state.skipped ? state.display_no : state.display_no + 1,   // a skipped slot doesn't use up a number
        total: state.total,
        me: ME, opp: state.opponent, myScore: state.my_score, oppScore: state.opp_score,
      });
    }
    $("timer").textContent = state.has_next
      ? "Next question in " + left + "s" : "Result in " + left + "s";
  }
}

// ---- score pop: "+1" flies up out of the score when a point is won
// The "+1" lives on <body> (not inside the score), because render() rewrites the score's text on every
// state push, which would delete anything placed inside it halfway through the animation.
function flyScoreBonus(scoreEl, text, tone) {
  if (!scoreEl || typeof gsap === "undefined") return;       // no GSAP: skip, never break render()
  const reduced = false;                                       // the score pop always plays (reduced-motion is ignored on purpose)
  gsap.fromTo(scoreEl, { scale: 1 },
    { scale: reduced ? 1.1 : 1.18, duration: 0.15, ease: "power2.out", yoyo: true, repeat: 1, overwrite: "auto" });
  if (reduced || !text) return;                              // calm mode / opponent: just the pop
  const r = scoreEl.getBoundingClientRect();
  const fly = document.createElement("span");
  fly.textContent = text;
  fly.setAttribute("aria-hidden", "true");
  fly.style.cssText = "position:fixed; left:" + (r.left + r.width / 2) + "px; top:" + r.top + "px; "
    + "transform:translate(-50%,-100%); pointer-events:none; z-index:2000; white-space:nowrap; "
    + "font:700 28px var(--font-display); text-shadow:0 0 12px currentColor; "
    + "color:" + (tone === "bad" ? "var(--bad)" : "var(--good)") + ";";
  document.body.appendChild(fly);
  gsap.fromTo(fly, { y: 0, opacity: 1, scale: 1 },
    { y: -44, opacity: 0, scale: 1.5, duration: 0.8, ease: "power2.out", onComplete: () => fly.remove() });
}

function selectOption(choice) {
  if (!state || state.phase !== "question" || sending || Date.now() < lockEnd) return;
  if (state.my_choice || (submitted && submitted.q === state.question_no)) return;
  selected = choice;
  render(state);                                   // update the highlight and the Submit button
}

async function submitAnswer() {
  if (!state || state.phase !== "question" || sending || selected === null) return;
  if (state.my_choice || (submitted && submitted.q === state.question_no)) return;
  sending = true;
  getAudio();                                      // unlock sound while we are inside the click
  const q = state.question_no;
  const choice = selected;
  submitted = { q: q, choice: choice };
  render(state);                                   // lock everything right away
  try {
    const response = await fetch("/api/duel/" + CODE + "/answer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ q_no: q, choice: choice }),
    });
    const data = await response.json();
    feedbackMsg = {
      won:          "Correct! You got the point.",
      late:         "Correct, but opponent was faster.",
      wrong_lockout:"Wrong. Opponent is solving.",
      wrong_draw:   "Both wrong. No point.",
      closed:       "Too late. Question over.",
      locked:       "Options are locked.",
      already:      "You already answered.",
    }[data.result] || "";
    if (data.result === "won" || data.result === "late") playSound("correct");
    else if (data.result === "wrong") playSound("wrong");
  } catch (err) {
    submitted = null;                              // didn't go through: let them try again
    feedbackMsg = "Couldn't send. Try again.";
  } finally {
    sending = false;
  }
}

async function toggleSkip() {
  if (!state || state.phase !== "question" || skipSending || state.skips_left < 1) return;
  if (state.my_choice || (submitted && submitted.q === state.question_no)) return;
  skipSending = true;
  render(state);                                   // disable the button while sending
  try {
    // the server decides: one vote shows "waiting", the second vote skips the question
    await fetch("/api/duel/" + CODE + "/skip", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ q_no: state.question_no }),
    });
  } catch (err) {
    $("conn").hidden = false;
  } finally {
    skipSending = false;
  }
}

// ---- make the question harder to copy or save. Screenshots and developer tools
// still work, so this only stops casual attempts.
["contextmenu", "copy", "cut", "dragstart", "selectstart"].forEach((type) =>
  document.addEventListener(type, (e) => e.preventDefault()));
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && ["a", "c", "x", "s", "p"].includes(e.key.toLowerCase())) {
    e.preventDefault();                            // select all, copy, cut, save, print
  }
});

// ---- quick reactions: fixed messages and emojis only (no free typing).
// The server keeps each player's latest reaction and sends it back in the state.
function reactionSource(key) {
  const el = document.querySelector('.react[data-react="' + key + '"]');
  return el ? el : null;
}

function showBubble(bubble, key, secondsLeft) {
  const src = reactionSource(key);
  if (!src) return;
  bubble.textContent = src.textContent;
  bubble.classList.toggle("emoji", src.classList.contains("emoji"));
  bubble.hidden = false;
  clearTimeout(bubble._timer);
  bubble._timer = setTimeout(() => { bubble.hidden = true; }, Math.max(500, secondsLeft * 1000));
}

function renderReactions(s) {
  [["my_reaction", myBubble, "me"], ["opp_reaction", oppBubble, "opp"]].forEach(([field, bubble, who]) => {
    const r = s[field];
    if (!r || r.id === seenReaction[who]) return;
    seenReaction[who] = r.id;                      // show each reaction once
    const left = REACT_SHOW - r.age;               // age is measured by the server
    if (left > 0) showBubble(bubble, r.key, left);
  });
}

// ---- the bot's bubble. A bot has no reaction buttons, so its bubble shows what it is "doing":
// a message that changes every few seconds while the question is open, then a short remark
// when the question is over. It is only a look: the server decides the bot's answer and time.
const BOT_WORKING = ["Reading the question", "Thinking", "Applying the concept", "Calculating",
                     "Eliminating options", "Double-checking"];
const BOT_WON  = ["Got it!", "Easy one", "Yes!"];
const BOT_LOST = ["Well played", "Nice one", "Ah, you got me"];
const BOT_NONE = ["Tough one", "Hmm..."];
const BOT_FIRST = 8;       // seconds "Reading the question" stays (the first message)
const BOT_STEP = 9;        // seconds each later "working" message stays (was 4: too fast)

function botMessage() {
  const s = state;
  if (!s || !s.vs_bot) return "";
  const pick = (list) => list[s.question_no % list.length];     // same question = same remark
  if (s.phase === "question") {
    if (s.lockout_active && !s.my_locked_out) return "Oops, your turn!";
    const secs = Math.max(0, Date.now() - qStartMs) / 1000;
    const step = secs < BOT_FIRST ? 0 : 1 + Math.floor((secs - BOT_FIRST) / BOT_STEP);
    // always start with "Reading the question", then go through the others in turn
    const i = step === 0 ? 0 : 1 + ((step - 1 + s.question_no) % (BOT_WORKING.length - 1));
    return BOT_WORKING[i] + "...";
  }
  if (s.phase === "reveal") {
    if (s.skipped) return "Okay, skipping";
    if (s.q_winner === "opponent") return pick(BOT_WON);
    if (s.q_winner === "me") return pick(BOT_LOST);
    return pick(BOT_NONE);
  }
  return "";                                                    // countdown: nothing yet
}

function renderBotBubble() {
  if (!state || !state.vs_bot) return;
  const msg = botMessage();
  if (!msg) { oppBubble.hidden = true; oppBubble._bot = ""; return; }
  if (oppBubble._bot === msg && !oppBubble.hidden) return;      // nothing changed
  oppBubble._bot = msg;
  clearTimeout(oppBubble._timer);
  oppBubble.textContent = msg;
  oppBubble.classList.remove("emoji");
  oppBubble.hidden = false;
  oppBubble.style.animation = "none";                           // replay the little pop so a new
  void oppBubble.offsetWidth;                                   // message is noticed
  oppBubble.style.animation = "";
}

function toggleTray(open) {
  const show = open === undefined ? reactTray.hidden : open;
  reactTray.hidden = !show;
  reactBtn.setAttribute("aria-expanded", show ? "true" : "false");
}

async function sendReaction(key) {
  if (!state || (state.phase !== "question" && state.phase !== "reveal")) return;
  toggleTray(false);
  reactButtons.forEach((b) => { b.disabled = true; });
  setTimeout(() => { reactButtons.forEach((b) => { b.disabled = false; }); }, REACT_COOLDOWN * 1000);
  showBubble(myBubble, key, REACT_SHOW);           // show it straight away
  try {
    const response = await fetch("/api/duel/" + CODE + "/react", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key: key }),
    });
    const data = await response.json();
    if (data.result !== "sent") myBubble.hidden = true;   // the server said no
  } catch (err) {
    myBubble.hidden = true;                        // didn't go through
  }
}

reactBtn.addEventListener("click", () => toggleTray());
reactButtons.forEach((b) => b.addEventListener("click", () => sendReaction(b.dataset.react)));
document.addEventListener("keydown", (e) => { if (e.key === "Escape") toggleTray(false); });

// ---- report the rival: two taps (no pop-up, because a pop-up would pause the
// page and stop the heartbeat). The server only logs it for later review.
async function reportPlayer() {
  if (!state || reportBtn.disabled) return;
  if (Date.now() > reportArmedUntil) {             // first tap: ask to confirm
    reportArmedUntil = Date.now() + 5000;
    reportBtn.textContent = "Tap again to report " + state.opponent;
    return;
  }
  reportArmedUntil = 0;
  reportBtn.disabled = true;
  try {
    const response = await fetch("/api/duel/" + CODE + "/report", { method: "POST" });
    const data = await response.json();
    if (data.result === "reported" || data.result === "already") {
      reportBtn.textContent = "Player reported";
      return;
    }
  } catch (err) {}
  reportBtn.disabled = false;                      // didn't go through: allow another try
  reportBtn.textContent = "Couldn't report. Try again.";
}
reportBtn.addEventListener("click", reportPlayer);

document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    if (state && state.phase === "question") leftDuringQuestion = true;
  } else if (leftDuringQuestion) {
    leftDuringQuestion = false;
    warnUntil = Date.now() + 8000;                 // warn the player on return
  }
  socket.emit("away", { code: CODE, away: document.hidden });
});

buttons.forEach((b) => b.addEventListener("click", () => selectOption(b.dataset.choice)));
skipBtn.addEventListener("click", toggleSkip);
submitBtn.addEventListener("click", submitAnswer);

// ---- the server pushes the duel state; answers / skips / reactions stay normal HTTP POSTs
const socket = io({ withCredentials: true });
if (window.bindPresence) window.bindPresence(socket);   // visible tab = online, hidden or closed = offline
socket.on("connect", () => {
  $("conn").hidden = true;
  socket.emit("join_duel", { code: CODE, away: document.hidden });
});
socket.on("state", (s) => {
  $("conn").hidden = true;
  // the server says how many seconds of the option lock are left (0 once it is over, and always 0 outside a duel question)
  lockEnd = (s.phase === "question" && s.lock_left > 0) ? Date.now() + s.lock_left * 1000 : 0;
  render(s);
});
socket.on("disconnect", () => { $("conn").hidden = false; });
socket.on("duel_waiting", () => { window.location.replace("/lobby/" + CODE); });
socket.on("duel_gone", () => { window.location.href = "/home"; });
socket.on("force_logout", () => { window.location.href = "/login"; });
socket.on("connect_error", (err) => {
  $("conn").hidden = false;
  if (String((err && err.message) || "").toLowerCase().indexOf("login") !== -1) {
    window.location.href = "/login";
  }
});

setInterval(renderTimer, 200);
=======
// JEE Advanced: a small ADV badge in the corner of the question board.
function setAdvBadge(img, on) {
  const board = img && img.closest(".board");
  if (!board) return;
  let b = board.querySelector(":scope > .adv-badge");
  if (on && !b) { b = document.createElement("span"); b.className = "adv-badge"; b.textContent = "ADV"; b.title = "JEE Advanced question"; board.appendChild(b); }
  else if (!on && b) b.remove();
}

// The server runs the game and decides everything; this page shows the state the server
// pushes over its socket and sends the player's answer.
// Flow for a question: pick A/B/C/D (you can change your mind), then press Submit.
const $ = (id) => document.getElementById(id);
const buttons = Array.from(document.querySelectorAll(".opt"));
// JEE Advanced: multiple correct (tick options) and numerical (keypad). selected = "b" / "acd" / "-1.5".
const optionsEl = document.querySelector(".options");
const advHint = document.createElement("p");
advHint.className = "adv-hint"; advHint.hidden = true;
optionsEl.parentNode.insertBefore(advHint, optionsEl);
const numPad = window.AdvAnswer ? window.AdvAnswer.keypad(optionsEl, {
  onChange: function (v) {
    if (!state || state.answer_type !== "numerical" || state.phase !== "question") return;
    selected = v === "" ? null : v;
    render(state);
  },
}) : null;
const submitBtn = $("submit");
const skipBtn = $("skipBtn");
const skipNote = $("skipNote");
const awayNote = $("awayNote");
const reportBtn = $("reportBtn");
const reactBtn = $("reactBtn");
const reactTray = $("reactTray");
const reactButtons = Array.from(document.querySelectorAll(".react"));
const myBubble = $("myBubble");
const oppBubble = $("oppBubble");

let state = null;        // latest state from the server
let deadline = 0;        // browser time (ms) when the running countdown ends
let lockoutDeadline = 0; // browser time (ms) when the opponent's solving window ends
let selected = null;     // the option I have highlighted but not submitted yet
let submitted = null;    // {q, choice}: my submitted answer, kept until the server confirms
let feedbackMsg = "";    // result of my last answer ("You got the point!", ...)
let shownImage = "";
let shownFormula = "";   // "slot|question text" of the formula question on screen (Formula rapid fire)
let lastQ = 0;
let qStartMs = 0;        // browser time (ms) when the current question was shown (for the clock)
let confettiQ = 0;      // last question I threw confetti for
let popQ = 0;           // last question the score pop / "+1" was shown for
let sending = false;
let lockEnd = 0;        // browser time (ms) when the 10 s option lock ends (duels only; the server sends lock_left)
let reportArmedUntil = 0;  // "Tap again to confirm" is active until this time (ms)
let warnUntil = 0;        // show the "you left the tab" warning until this time (ms)
let leftDuringQuestion = false;
let skipSending = false;  // a skip request is on its way
const REACT_COOLDOWN = 2; // seconds between reactions (the server enforces this too)
const REACT_SHOW = 4;     // seconds a reaction bubble stays on screen
const seenReaction = { me: 0, opp: 0 };  // last reaction id shown for each side

// ---- sounds: made in the browser with Web Audio, so no sound files are needed
let soundOn = true;
// (stored as "On" / "Off", so compare case-insensitively: "Off" used to read back as on)
try { soundOn = (localStorage.getItem("duelSound") || "On").toLowerCase() !== "off"; } catch (err) {}
let audioCtx = null;
let audioUnlocked = false;                         // the audio clock stays frozen until a real gesture

function getAudio() {                              // browsers only allow sound after a click
  try {
    if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    if (audioCtx.state === "suspended") {
      audioCtx.resume();
      // A suspended clock does not move, so sounds scheduled now would all fire together later.
      // Skip them until the page has had a gesture instead of queueing them.
      if (!audioUnlocked) return null;
    }
  } catch (err) { audioCtx = null; }
  return audioCtx;
}

// The first tap or keypress anywhere unlocks sound for the rest of the page.
["pointerdown", "keydown", "touchstart"].forEach((type) =>
  document.addEventListener(type, () => { audioUnlocked = true; getAudio(); },
                            { once: true, passive: true }));

function beep(ctx, freq, start, length, type, volume) {
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  osc.type = type;
  osc.frequency.value = freq;
  const t = ctx.currentTime + start;
  gain.gain.setValueAtTime(0.0001, t);
  gain.gain.exponentialRampToValueAtTime(volume, t + 0.02);
  gain.gain.exponentialRampToValueAtTime(0.0001, t + length);
  osc.connect(gain);
  gain.connect(ctx.destination);
  osc.start(t);
  osc.stop(t + length + 0.05);
}

// a note that slides from one pitch to another (used for the soft "wrong" sound)
function slide(ctx, from, to, start, length, type, volume) {
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  osc.type = type;
  const t = ctx.currentTime + start;
  osc.frequency.setValueAtTime(from, t);
  osc.frequency.exponentialRampToValueAtTime(to, t + length);
  gain.gain.setValueAtTime(0.0001, t);
  gain.gain.exponentialRampToValueAtTime(volume, t + 0.03);
  gain.gain.exponentialRampToValueAtTime(0.0001, t + length);
  osc.connect(gain);
  gain.connect(ctx.destination);
  osc.start(t);
  osc.stop(t + length + 0.05);
}

// a burst of noise through a sweeping band-pass (the V/S intro's whoosh and impact)
function noise(ctx, start, length, from, to, volume) {
  const size = Math.max(1, Math.floor(ctx.sampleRate * length));
  const buf = ctx.createBuffer(1, size, ctx.sampleRate);
  const data = buf.getChannelData(0);
  for (let i = 0; i < size; i++) data[i] = Math.random() * 2 - 1;
  const src = ctx.createBufferSource();
  src.buffer = buf;
  const filter = ctx.createBiquadFilter();
  filter.type = "bandpass";
  filter.Q.value = 0.8;
  const t = ctx.currentTime + start;
  filter.frequency.setValueAtTime(from, t);
  filter.frequency.exponentialRampToValueAtTime(to, t + length);
  const gain = ctx.createGain();
  gain.gain.setValueAtTime(0.0001, t);
  gain.gain.exponentialRampToValueAtTime(volume, t + length * 0.35);
  gain.gain.exponentialRampToValueAtTime(0.0001, t + length);
  src.connect(filter);
  filter.connect(gain);
  gain.connect(ctx.destination);
  src.start(t);
  src.stop(t + length + 0.05);
}

function playSound(kind) {
  if (!soundOn) return;
  const ctx = getAudio();
  if (!ctx) return;
  if (kind === "correct") {                        // subtle soft chime: two quiet rising notes
    beep(ctx, 784, 0, 0.14, "sine", 0.09);
    beep(ctx, 1047, 0.09, 0.26, "sine", 0.09);
  } else if (kind === "wrong") {                   // soft two-step "uh-oh": a falling slide, no harsh buzz
    slide(ctx, 330, 247, 0, 0.22, "triangle", 0.2);
    slide(ctx, 247, 165, 0.2, 0.38, "triangle", 0.2);
  } else if (kind === "whoosh") {                  // V/S intro: the letters flying in
    noise(ctx, 0, 0.3, 300, 2600, 0.07);
  } else if (kind === "hit") {                     // V/S intro: the letters collide
    noise(ctx, 0, 0.16, 1800, 120, 0.16);
    slide(ctx, 190, 55, 0, 0.28, "sine", 0.26);
  } else if (kind === "card") {                    // round title card: a softer cousin of the "hit"
    noise(ctx, 0, 0.12, 1400, 140, 0.1);
    slide(ctx, 160, 60, 0, 0.22, "sine", 0.2);
  } else if (kind === "final") {                   // FINAL ROUND card: heavier hit plus a short rising note
    noise(ctx, 0, 0.2, 2000, 100, 0.15);
    slide(ctx, 190, 50, 0, 0.35, "sine", 0.26);
    beep(ctx, 523, 0.12, 0.35, "triangle", 0.07);
  } else if (kind === "tick") {                    // question-count reel: one click per number passing
    beep(ctx, 1100, 0, 0.035, "square", 0.035);
  } else if (kind === "land") {                    // question-count reel: it stops on the real number
    noise(ctx, 0, 0.12, 1400, 140, 0.1);
    slide(ctx, 160, 60, 0, 0.22, "sine", 0.2);
    beep(ctx, 659, 0.1, 0.3, "triangle", 0.08);
    beep(ctx, 880, 0.2, 0.4, "triangle", 0.07);
  }
}

const soundBtn = $("soundBtn");
function showSoundBtn() { soundBtn.textContent = "Sound: " + (soundOn ? "On" : "Off"); }
soundBtn.addEventListener("click", () => {
  soundOn = !soundOn;
  try { localStorage.setItem("duelSound", soundOn ? "On" : "Off"); } catch (err) {}
  showSoundBtn();
  if (soundOn) playSound("correct");               // short preview, also unlocks audio
});
showSoundBtn();

function render(s) {
  state = s;
  if (s.phase === "finished") { window.location.replace("/result/" + CODE); return; }
  if (s.phase === "waiting")  { window.location.replace("/lobby/" + CODE);  return; }

  $("oppName").textContent = s.opponent;
  // a bot can't be reported, and a bot match gives no XP: hide the button, show the note
  reportBtn.hidden = !!s.vs_bot;
  $("botNote").hidden = !s.vs_bot;
  $("myScore").textContent = s.my_score;
  $("oppScore").textContent = s.opp_score;
  // display_no skips the skipped questions ("Question 2 of 3"); question_no is the
  // server's slot number and is only used for logic and for what we send back
  // (during the countdown the count is hidden until the reel has landed: see updateCountLabel)
  if (s.phase !== "countdown") $("qLabel").textContent = "Question " + (s.display_no || s.question_no) + " of " + s.total;

  if (s.phase === "countdown") {
    // cinematic V/S intro, synced to the server's countdown (see vs-intro.js)
    if (window.VSIntro) VSIntro.start(s.seconds_to_start, ME, s.opponent);
    $("countdownBox").hidden = false;
    $("questionBox").hidden = true;
    $("timer").textContent = "";
    deadline = Date.now() + s.seconds_to_start * 1000;
    updateCountLabel();
    return;
  }

  $("countdownBox").hidden = true;
  $("questionBox").hidden = false;
  if (window.VSIntro) VSIntro.end();               // safety: never leave the intro over a live question
  if (window.CountReel) CountReel.end();           // same for the question-count reel
  if (s.phase === "question" && window.RoundCard) RoundCard.end();   // the next question started: no card over it

  if (s.question_no !== lastQ) {                  // a new question started
    lastQ = s.question_no;
    // clock start: if the server sends s.elapsed (seconds since the question was
    // shown) use it, so a page reload does not reset the clock; otherwise start now
    qStartMs = Date.now() - (typeof s.elapsed === "number" ? Math.max(0, s.elapsed) * 1000 : 0);
    selected = null;
    submitted = null;
    feedbackMsg = "";
  }
  if (s.image && s.image !== shownImage) {
    shownImage = s.image;
    $("question_img").src = s.image;
  }
  setAdvBadge($("question_img"), !s.formula && s.level === "advanced");
  paintFormulaQuestion(s);
  if (s.phase === "reveal") {
    deadline = Date.now() + s.seconds_to_next * 1000;
  }
  if (s.phase === "question" && s.lockout_active) {
    lockoutDeadline = Date.now() + Math.max(0, s.lockout_seconds_left || 0) * 1000;
  } else {
    lockoutDeadline = 0;
  }

  // what I have already submitted for this question (server is the truth)
  const mine = s.my_choice || (submitted && submitted.q === s.question_no ? submitted.choice : null);
  const lockedOut = s.phase === "question" && !!s.my_locked_out;
  const lockoutActive = s.phase === "question" && !!s.lockout_active;
  const optLocked = s.phase === "question" && Date.now() < lockEnd;      // first seconds of the question: options locked
  const canPick = s.phase === "question" && mine === null && !lockedOut && !optLocked;
  showOptionLock(optLocked && mine === null && !lockedOut);

  const aType = s.answer_type || "single";
  const isNum = aType === "numerical" && !s.formula;
  const A = window.AdvAnswer;
  const rightLetters = s.correct_letters || s.correct_option || "";     // every letter that is part of the key
  optionsEl.style.display = isNum ? "none" : "";
  buttons.forEach((b) => {
    const c = b.dataset.choice;
    const pickedNow = mine === null ? selected : mine;
    b.disabled = !canPick;
    b.classList.toggle("picked", A.has(pickedNow, c) && s.phase === "question");
    b.classList.toggle("correct", s.phase === "reveal" && A.has(rightLetters, c));
    b.classList.toggle("wrong", s.phase === "reveal" && A.has(mine, c) && !A.has(rightLetters, c));
  });
  if (numPad) {
    const shown = mine !== null ? mine : (selected === null ? "" : selected);
    numPad.update({
      show: isNum, value: shown, enabled: canPick,
      result: isNum && s.phase === "reveal" && mine !== null ? (s.my_correct ? "correct" : "wrong") : "",
      note: isNum && s.phase === "reveal" ? "Correct answer: " + (s.correct_text || "") : "",
    });
  }
  advHint.hidden = !(s.phase === "question" && mine === null && !lockedOut && aType !== "single" && !s.formula);
  advHint.textContent = A.hint(aType);
  submitBtn.disabled = !canPick || selected === null || sending || (isNum && !A.valid(selected));
  submitBtn.hidden = s.phase === "reveal" || lockedOut;

  // During a wrong-answer lockout, neither player can skip. The player who answered
  // incorrectly is locked out of every gameplay control; React remains available.
  const skipAvailable = s.phase === "question" && s.skips_left > 0 && !lockoutActive;
  skipBtn.hidden = !skipAvailable || lockedOut;
  skipBtn.disabled = mine !== null || skipSending;
  soundBtn.disabled = lockedOut;
  reportBtn.disabled = lockedOut || !!s.reported;
  reactBtn.disabled = false;
  skipBtn.textContent = s.my_skip ? "Cancel skip" : "Skip question";
  skipNote.textContent = !skipAvailable || mine !== null ? ""
    : s.my_skip ? "Waiting for opponent to skip."
    : s.opp_skip ? "Opponent wants to skip." : "";

  if (s.phase === "reveal" && s.q_winner === "me" && confettiQ !== s.question_no) {
    confettiQ = s.question_no;                     // once per question
    if (window.confetti) window.confetti();
  }
  if (s.phase === "reveal" && (s.q_winner === "me" || s.q_winner === "opponent") && popQ !== s.question_no) {
    popQ = s.question_no;                          // once per question, for either side
    if (s.q_winner === "me") flyScoreBonus($("myScore"), "+1", "good");   // "+1" flies up from my score
    else flyScoreBonus($("oppScore"), "", "bad");                         // their score pops (no +1 for me)
  }

  let msg = feedbackMsg;
  if (s.phase === "reveal" && s.away_loss) {
    // the server decided: the player whose tab was hidden too long loses the question
    msg = s.away_loss === "me" ? "You left the tab. Question lost."
        : s.away_loss === "opponent" ? "Opponent left the tab."
            + (s.q_winner === "me" ? " You got the point." : "")
        : "You both left the tab. No point.";
  } else if (s.phase === "reveal" && s.skipped) {
    msg = "Question skipped. An extra question is added.";
  } else if (s.phase === "reveal") {
    msg = s.q_winner === "me" ? "You got the point."
        : s.q_winner === "opponent" ? "Opponent got the point."
        : "No point.";
  } else if (lockoutActive && s.my_locked_out) {
    msg = "Wrong. Opponent is solving.";
  } else if (lockoutActive) {
    msg = "Opponent got it wrong. " +
          Math.ceil(s.lockout_seconds_left || 0) + " seconds to solve it.";
  } else if (!msg && mine) {
    msg = "Answer sent. Waiting for opponent.";
  }
  $("feedback").textContent = msg;
  renderAwayNote();
  renderReactions(s);

  if (s.reported) {                                // already reported this rival in this duel
    reportBtn.disabled = true;
    reportBtn.textContent = "Player reported";
  }
}

// Only a short warning after you come back to the tab (and a note when the opponent leaves).
// The rule and its time limit are never shown. The server does the real counting.
// Formula rapid fire: the question is text and each option reads "A  <formula>" (drawn by KaTeX).
// A normal duel has s.formula = null and keeps the image.
function paintFormulaQuestion(s) {
  const board = $("question_img").parentNode, box = $("formulaBox");
  if (!box) return;
  const f = s.formula;
  board.hidden = !!f;
  box.hidden = !f;
  document.querySelector(".options").classList.toggle("formula", !!f);
  if (!f) return;
  const key = s.question_no + "|" + f.question;
  if (key === shownFormula) return;                     // already drawn: state pushes arrive all the time
  shownFormula = key;
  $("formulaQ").textContent = f.question;
  buttons.forEach((b) => {
    const c = b.dataset.choice;
    if (!b.querySelector(".opt-l")) {                   // first time: letter circle + formula text (keeps the lock icon)
      if (b.firstChild && b.firstChild.nodeType === 3) b.removeChild(b.firstChild);
      const l = document.createElement("span"); l.className = "opt-l"; l.textContent = c.toUpperCase();
      const t = document.createElement("span"); t.className = "opt-f";
      b.insertBefore(t, b.firstChild); b.insertBefore(l, t);
      b.classList.add("has-formula");
    }
    b.querySelector(".opt-f").textContent = f.options[c];
  });
  if (window.renderMathInElement) {
    const opts = { delimiters: [{ left: "$$", right: "$$", display: true }, { left: "$", right: "$", display: false }], throwOnError: false };
    renderMathInElement($("formulaQ"), opts);
    buttons.forEach((b) => renderMathInElement(b.querySelector(".opt-f"), opts));
  }
}

function renderAwayNote() {
  let msg = "";
  if (state && state.phase === "question") {
    // No rule text and no time limit is ever shown, so nobody can plan around it.
    if (Date.now() < warnUntil) msg = "Don't leave the tab.";
    else if (state.opp_away) msg = "Opponent left the tab.";
  }
  if (awayNote.textContent !== msg) awayNote.textContent = msg;
}

function clockText(secs) {                        // 75 -> "1:15"
  return Math.floor(secs / 60) + ":" + String(secs % 60).padStart(2, "0");
}

// The count is random and a surprise: the top bar stays empty during the countdown and shows
// "N questions" once the reel has landed (count-reel.js ends the same moment, END seconds before
// the start). If the reel could not run (reload late, no GSAP) the label still appears then.
const COUNT_REVEAL_AT = 2;
function updateCountLabel() {
  if (!state || state.phase !== "countdown") return;
  const secs = (deadline - Date.now()) / 1000;
  const text = secs <= COUNT_REVEAL_AT ? state.total + " questions" : "\u00a0";
  if ($("qLabel").textContent !== text) $("qLabel").textContent = text;
}

const LOCK_NOTE = $("lockNote");
const LOCK_TOTAL = 10;                             // seconds of the option lock (QUESTION_LOCK_SECONDS in app.py); only used for the thin bar
function paintLock() {                             // number + the thin bar that drains under it
  const left = Math.max(0, (lockEnd - Date.now()) / 1000);
  $("lockLeft").textContent = Math.max(1, Math.ceil(left));
  LOCK_NOTE.style.setProperty("--p", Math.min(1, left / LOCK_TOTAL).toFixed(3));
}
function showOptionLock(on) {
  buttons.forEach((b) => b.classList.toggle("dl-locked", on));
  if (!LOCK_NOTE) return;
  LOCK_NOTE.hidden = !on;
  if (on) paintLock();
}

function renderTimer() {                           // runs 5 times a second
  if (!state) return;
  if (lockEnd) {                                   // option lock: count down, then unlock everything
    if (Date.now() >= lockEnd) { lockEnd = 0; render(state); }
    else if (state.phase === "question" && LOCK_NOTE) paintLock();
  }
  renderBotBubble();
  renderAwayNote();
  if (reportArmedUntil && Date.now() > reportArmedUntil && !reportBtn.disabled) {
    reportArmedUntil = 0;                          // nobody confirmed: back to normal
    reportBtn.textContent = "Report player";
  }
  const left = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
  if (state.phase === "countdown") {
    const big = $("countdown");
    if (window.VSIntro) VSIntro.tick((deadline - Date.now()) / 1000);
    // slot-machine reveal of the question count (see count-reel.js)
    if (window.CountReel) CountReel.tick((deadline - Date.now()) / 1000, { key: CODE, total: state.total });
    updateCountLabel();
    big.textContent = left > 0 ? left : "Go!";
    big.classList.toggle("go", left <= 0);
  } else if (state.phase === "question") {
    if (state.lockout_active) {
      const lockLeft = Math.max(0, Math.ceil((lockoutDeadline - Date.now()) / 1000));
      $("timer").textContent = (state.my_locked_out ? "Opponent solving · " : "Your turn · ")
        + clockText(lockLeft);
    } else if (state.time_limit) {
      // Formula rapid fire: a countdown (the server closes the question at 0)
      const t = qStartMs ? Math.max(0, Math.ceil(state.time_limit - (Date.now() - qStartMs) / 1000)) : state.time_limit;
      $("timer").textContent = "Time left " + clockText(t);
      $("timer").classList.toggle("urgent", t <= 5);
    } else {
      // no time limit on a normal question: show how long it has been open
      $("timer").textContent = qStartMs
        ? "Time " + clockText(Math.max(0, Math.floor((Date.now() - qStartMs) / 1000))) : "";
    }
  } else if (state.phase === "reveal") {
    $("timer").classList.remove("urgent");
    // round title card in the last second or so of the pause (not after the final question: the result follows)
    if (window.RoundCard && state.has_next) {
      RoundCard.tick((deadline - Date.now()) / 1000, {
        key: state.question_no,
        next: state.skipped ? state.display_no : state.display_no + 1,   // a skipped slot doesn't use up a number
        total: state.total,
        me: ME, opp: state.opponent, myScore: state.my_score, oppScore: state.opp_score,
      });
    }
    $("timer").textContent = state.has_next
      ? "Next question in " + left + "s" : "Result in " + left + "s";
  }
}

// ---- score pop: "+1" flies up out of the score when a point is won
// The "+1" lives on <body> (not inside the score), because render() rewrites the score's text on every
// state push, which would delete anything placed inside it halfway through the animation.
function flyScoreBonus(scoreEl, text, tone) {
  if (!scoreEl || typeof gsap === "undefined") return;       // no GSAP: skip, never break render()
  const reduced = false;                                       // the score pop always plays (reduced-motion is ignored on purpose)
  gsap.fromTo(scoreEl, { scale: 1 },
    { scale: reduced ? 1.1 : 1.18, duration: 0.15, ease: "power2.out", yoyo: true, repeat: 1, overwrite: "auto" });
  if (reduced || !text) return;                              // calm mode / opponent: just the pop
  const r = scoreEl.getBoundingClientRect();
  const fly = document.createElement("span");
  fly.textContent = text;
  fly.setAttribute("aria-hidden", "true");
  fly.style.cssText = "position:fixed; left:" + (r.left + r.width / 2) + "px; top:" + r.top + "px; "
    + "transform:translate(-50%,-100%); pointer-events:none; z-index:2000; white-space:nowrap; "
    + "font:700 28px var(--font-display); text-shadow:0 0 12px currentColor; "
    + "color:" + (tone === "bad" ? "var(--bad)" : "var(--good)") + ";";
  document.body.appendChild(fly);
  gsap.fromTo(fly, { y: 0, opacity: 1, scale: 1 },
    { y: -44, opacity: 0, scale: 1.5, duration: 0.8, ease: "power2.out", onComplete: () => fly.remove() });
}

function selectOption(choice) {
  if (!state || state.phase !== "question" || sending || Date.now() < lockEnd) return;
  if (state.my_choice || (submitted && submitted.q === state.question_no)) return;
  selected = (state.answer_type === "multiple") ? window.AdvAnswer.toggleLetter(selected, choice) : choice;
  render(state);                                   // update the highlight and the Submit button
}

async function submitAnswer() {
  if (!state || state.phase !== "question" || sending || selected === null) return;
  if (state.my_choice || (submitted && submitted.q === state.question_no)) return;
  sending = true;
  getAudio();                                      // unlock sound while we are inside the click
  const q = state.question_no;
  const choice = selected;
  submitted = { q: q, choice: choice };
  render(state);                                   // lock everything right away
  try {
    const response = await fetch("/api/duel/" + CODE + "/answer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ q_no: q, choice: choice }),
    });
    const data = await response.json();
    feedbackMsg = {
      won:          "Correct! You got the point.",
      late:         "Correct, but opponent was faster.",
      wrong_lockout:"Wrong. Opponent is solving.",
      wrong_draw:   "Both wrong. No point.",
      closed:       "Too late. Question over.",
      locked:       "Options are locked.",
      already:      "You already answered.",
    }[data.result] || "";
    if (data.result === "won" || data.result === "late") playSound("correct");
    else if (data.result === "wrong") playSound("wrong");
  } catch (err) {
    submitted = null;                              // didn't go through: let them try again
    feedbackMsg = "Couldn't send. Try again.";
  } finally {
    sending = false;
  }
}

async function toggleSkip() {
  if (!state || state.phase !== "question" || skipSending || state.skips_left < 1) return;
  if (state.my_choice || (submitted && submitted.q === state.question_no)) return;
  skipSending = true;
  render(state);                                   // disable the button while sending
  try {
    // the server decides: one vote shows "waiting", the second vote skips the question
    await fetch("/api/duel/" + CODE + "/skip", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ q_no: state.question_no }),
    });
  } catch (err) {
    $("conn").hidden = false;
  } finally {
    skipSending = false;
  }
}

// ---- make the question harder to copy or save. Screenshots and developer tools
// still work, so this only stops casual attempts.
["contextmenu", "copy", "cut", "dragstart", "selectstart"].forEach((type) =>
  document.addEventListener(type, (e) => e.preventDefault()));
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && ["a", "c", "x", "s", "p"].includes(e.key.toLowerCase())) {
    e.preventDefault();                            // select all, copy, cut, save, print
  }
});

// ---- quick reactions: fixed messages and emojis only (no free typing).
// The server keeps each player's latest reaction and sends it back in the state.
function reactionSource(key) {
  const el = document.querySelector('.react[data-react="' + key + '"]');
  return el ? el : null;
}

function showBubble(bubble, key, secondsLeft) {
  const src = reactionSource(key);
  if (!src) return;
  bubble.textContent = src.textContent;
  bubble.classList.toggle("emoji", src.classList.contains("emoji"));
  bubble.hidden = false;
  clearTimeout(bubble._timer);
  bubble._timer = setTimeout(() => { bubble.hidden = true; }, Math.max(500, secondsLeft * 1000));
}

function renderReactions(s) {
  [["my_reaction", myBubble, "me"], ["opp_reaction", oppBubble, "opp"]].forEach(([field, bubble, who]) => {
    const r = s[field];
    if (!r || r.id === seenReaction[who]) return;
    seenReaction[who] = r.id;                      // show each reaction once
    const left = REACT_SHOW - r.age;               // age is measured by the server
    if (left > 0) showBubble(bubble, r.key, left);
  });
}

// ---- the bot's bubble. A bot has no reaction buttons, so its bubble shows what it is "doing":
// a message that changes every few seconds while the question is open, then a short remark
// when the question is over. It is only a look: the server decides the bot's answer and time.
const BOT_WORKING = ["Reading the question", "Thinking", "Applying the concept", "Calculating",
                     "Eliminating options", "Double-checking"];
const BOT_WON  = ["Got it!", "Easy one", "Yes!"];
const BOT_LOST = ["Well played", "Nice one", "Ah, you got me"];
const BOT_NONE = ["Tough one", "Hmm..."];
const BOT_FIRST = 8;       // seconds "Reading the question" stays (the first message)
const BOT_STEP = 9;        // seconds each later "working" message stays (was 4: too fast)

function botMessage() {
  const s = state;
  if (!s || !s.vs_bot) return "";
  const pick = (list) => list[s.question_no % list.length];     // same question = same remark
  if (s.phase === "question") {
    if (s.lockout_active && !s.my_locked_out) return "Oops, your turn!";
    const secs = Math.max(0, Date.now() - qStartMs) / 1000;
    const step = secs < BOT_FIRST ? 0 : 1 + Math.floor((secs - BOT_FIRST) / BOT_STEP);
    // always start with "Reading the question", then go through the others in turn
    const i = step === 0 ? 0 : 1 + ((step - 1 + s.question_no) % (BOT_WORKING.length - 1));
    return BOT_WORKING[i] + "...";
  }
  if (s.phase === "reveal") {
    if (s.skipped) return "Okay, skipping";
    if (s.q_winner === "opponent") return pick(BOT_WON);
    if (s.q_winner === "me") return pick(BOT_LOST);
    return pick(BOT_NONE);
  }
  return "";                                                    // countdown: nothing yet
}

function renderBotBubble() {
  if (!state || !state.vs_bot) return;
  const msg = botMessage();
  if (!msg) { oppBubble.hidden = true; oppBubble._bot = ""; return; }
  if (oppBubble._bot === msg && !oppBubble.hidden) return;      // nothing changed
  oppBubble._bot = msg;
  clearTimeout(oppBubble._timer);
  oppBubble.textContent = msg;
  oppBubble.classList.remove("emoji");
  oppBubble.hidden = false;
  oppBubble.style.animation = "none";                           // replay the little pop so a new
  void oppBubble.offsetWidth;                                   // message is noticed
  oppBubble.style.animation = "";
}

function toggleTray(open) {
  const show = open === undefined ? reactTray.hidden : open;
  reactTray.hidden = !show;
  reactBtn.setAttribute("aria-expanded", show ? "true" : "false");
}

async function sendReaction(key) {
  if (!state || (state.phase !== "question" && state.phase !== "reveal")) return;
  toggleTray(false);
  reactButtons.forEach((b) => { b.disabled = true; });
  setTimeout(() => { reactButtons.forEach((b) => { b.disabled = false; }); }, REACT_COOLDOWN * 1000);
  showBubble(myBubble, key, REACT_SHOW);           // show it straight away
  try {
    const response = await fetch("/api/duel/" + CODE + "/react", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key: key }),
    });
    const data = await response.json();
    if (data.result !== "sent") myBubble.hidden = true;   // the server said no
  } catch (err) {
    myBubble.hidden = true;                        // didn't go through
  }
}

reactBtn.addEventListener("click", () => toggleTray());
reactButtons.forEach((b) => b.addEventListener("click", () => sendReaction(b.dataset.react)));
document.addEventListener("keydown", (e) => { if (e.key === "Escape") toggleTray(false); });

// ---- report the rival: two taps (no pop-up, because a pop-up would pause the
// page and stop the heartbeat). The server only logs it for later review.
async function reportPlayer() {
  if (!state || reportBtn.disabled) return;
  if (Date.now() > reportArmedUntil) {             // first tap: ask to confirm
    reportArmedUntil = Date.now() + 5000;
    reportBtn.textContent = "Tap again to report " + state.opponent;
    return;
  }
  reportArmedUntil = 0;
  reportBtn.disabled = true;
  try {
    const response = await fetch("/api/duel/" + CODE + "/report", { method: "POST" });
    const data = await response.json();
    if (data.result === "reported" || data.result === "already") {
      reportBtn.textContent = "Player reported";
      return;
    }
  } catch (err) {}
  reportBtn.disabled = false;                      // didn't go through: allow another try
  reportBtn.textContent = "Couldn't report. Try again.";
}
reportBtn.addEventListener("click", reportPlayer);

document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    if (state && state.phase === "question") leftDuringQuestion = true;
  } else if (leftDuringQuestion) {
    leftDuringQuestion = false;
    warnUntil = Date.now() + 8000;                 // warn the player on return
  }
  socket.emit("away", { code: CODE, away: document.hidden });
});

buttons.forEach((b) => b.addEventListener("click", () => selectOption(b.dataset.choice)));
skipBtn.addEventListener("click", toggleSkip);
submitBtn.addEventListener("click", submitAnswer);

// ---- the server pushes the duel state; answers / skips / reactions stay normal HTTP POSTs
const socket = io({ withCredentials: true });
socket.on("connect", () => {
  $("conn").hidden = true;
  socket.emit("join_duel", { code: CODE, away: document.hidden });
});
socket.on("state", (s) => {
  $("conn").hidden = true;
  // the server says how many seconds of the option lock are left (0 once it is over, and always 0 outside a duel question)
  lockEnd = (s.phase === "question" && s.lock_left > 0) ? Date.now() + s.lock_left * 1000 : 0;
  render(s);
});
socket.on("disconnect", () => { $("conn").hidden = false; });
socket.on("duel_waiting", () => { window.location.replace("/lobby/" + CODE); });
socket.on("duel_gone", () => { window.location.href = "/home"; });
socket.on("force_logout", () => { window.location.href = "/login"; });
socket.on("connect_error", (err) => {
  $("conn").hidden = false;
  if (String((err && err.message) || "").toLowerCase().indexOf("login") !== -1) {
    window.location.href = "/login";
  }
});

setInterval(renderTimer, 200);
>>>>>>> c2be6cc42d0d7dd01e629b39d54f6e63753dce6a
