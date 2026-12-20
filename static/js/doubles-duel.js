// JEE Advanced: a small ADV badge in the corner of the question board.
function setAdvBadge(img, on) {
  const board = img && img.closest(".board");
  if (!board) return;
  let b = board.querySelector(":scope > .adv-badge");
  if (on && !b) { b = document.createElement("span"); b.className = "adv-badge"; b.textContent = "ADV"; b.title = "JEE Advanced question"; board.appendChild(b); }
  else if (!on && b) b.remove();
}

// doubles-duel.js -> static/js/doubles-duel.js
// The 2v2 match screen. The server runs the game and pushes THIS player's state over the socket (their own team's
// picks only: the other team's selection never reaches this page). A tap on A-D is a PICK, not an answer:
//   - your pick turns yellow here and on your teammate's screen
//   - the team's answer is locked only when you both picked the SAME option (it then fills solid)
//   - different options: both stay yellow for a moment, reset to default, and you pick again
// There is no Submit button: the second matching pick is the submit.
const $ = (id) => document.getElementById(id);
const buttons = Array.from(document.querySelectorAll(".opt"));

// Doubles plays the V/S film and the question-count reel 1.5x slower than 1v1 (two players per side = more to read).
// Server side the countdown is DOUBLES_COUNTDOWN_SECONDS = 17: film 9 s + reel 4.5 s + the last 3 s ("3, 2, 1, Go!").
const DUEL_SLOW = 1.5;
const REEL_END = 3;                                  // the reel is gone with 3 s left (CountReel.END)
const VS_TAIL = 3 * DUEL_SLOW + REEL_END;            // the film is gone when the reel starts: 7.5 s left

let state = null;        // latest state from the server
let deadline = 0;        // browser time (ms) when the running countdown ends
let lockoutDeadline = 0; // browser time (ms) when the other team's solving window ends
let localPick = null;    // {q, choice, until}: my tap, shown at once until the server's state catches up
let feedbackMsg = "";    // result of my last pick ("Correct! ...")
let shownImage = "";
let lastQ = 0;
let qStartMs = 0;        // browser time (ms) when the current question was shown (for the clock)
let confettiQ = 0;       // last question I threw confetti for
let popQ = 0;            // last question the score pop was shown for
let soundQ = 0;          // last question I played the right / wrong sound for
let sending = false;

let lockEnd = 0;         // browser time (ms) when the option lock ends (the server sends lock_left)
let warnUntil = 0;       // show the "don't leave the tab" warning until this time (ms)
let leftDuringQuestion = false;
const awayNote = $("awayNote");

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
  if (s.phase === "finished") { window.location.replace("/doubles/result/" + CODE); return; }

  $("myScore").textContent = s.my_score;
  $("oppScore").textContent = s.opp_score;
  if (s.phase !== "countdown") $("qLabel").textContent = "Question " + s.display_no + " of " + s.total;

  if (s.phase === "countdown") {
    // cinematic V/S intro, synced to the server's countdown (see vs-intro.js); always plays in full
    if (window.VSIntro) VSIntro.start(s.seconds_to_start, s.my_label, s.opp_label, { slow: DUEL_SLOW, tail: VS_TAIL });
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
  if (window.CountReel) CountReel.end();
  if (s.phase === "question" && window.RoundCard) RoundCard.end();

  if (s.question_no !== lastQ) {                   // a new question started
    lastQ = s.question_no;
    qStartMs = Date.now() - (typeof s.elapsed === "number" ? Math.max(0, s.elapsed) * 1000 : 0);
    localPick = null;
    feedbackMsg = "";
  }
  if (s.image && s.image !== shownImage) {
    shownImage = s.image;
    $("question_img").src = s.image;
  }
  setAdvBadge($("question_img"), s.level === "advanced");
  if (s.phase === "reveal") deadline = Date.now() + s.seconds_to_next * 1000;
  if (s.phase === "question" && s.lockout_active) {
    lockoutDeadline = Date.now() + Math.max(0, s.lockout_seconds_left || 0) * 1000;
  } else {
    lockoutDeadline = 0;
  }

  // my own tap shows at once; the server's state replaces it as soon as it agrees (or after a moment)
  if (localPick && (localPick.q !== s.question_no || s.my_pick === localPick.choice || s.mismatch
                    || s.team_choice || Date.now() > localPick.until)) localPick = null;
  const myPick = localPick ? localPick.choice : s.my_pick;
  const matePick = s.mate_pick;
  const inQ = s.phase === "question";
  const locked = s.team_choice || null;                                  // my team's FINAL answer
  const optLocked = inQ && Date.now() < lockEnd;                         // first seconds of the question
  const canPick = inQ && !locked && !optLocked && !s.mismatch;
  showOptionLock(optLocked && !locked);

  buttons.forEach((b) => {
    const c = b.dataset.choice;
    const mineHere = myPick === c, mateHere = matePick === c;
    const tentative = inQ && !locked && (mineHere || mateHere);          // yellow
    b.disabled = !canPick;
    b.classList.toggle("tentative", tentative);
    b.classList.toggle("clash", tentative && !!s.mismatch);
    b.classList.toggle("picked", inQ && locked === c);                   // final, solid
    b.classList.toggle("correct", s.phase === "reveal" && s.correct_option === c);
    b.classList.toggle("wrong", s.phase === "reveal" && locked === c && s.correct_option !== c);
    const who = b.querySelector(".opt-who");
    const label = tentative ? (mineHere && mateHere ? "You + " + s.mate : mineHere ? "You" : s.mate)
                : (inQ && locked === c ? "Your team" : "");
    if (who && who.textContent !== label) who.textContent = label;
  });

  if (s.phase === "reveal" && s.q_winner === "me" && confettiQ !== s.question_no) {
    confettiQ = s.question_no;
    if (window.confetti) window.confetti();
  }
  if (s.phase === "reveal" && (s.q_winner === "me" || s.q_winner === "opponent") && popQ !== s.question_no) {
    popQ = s.question_no;
    if (s.q_winner === "me") flyScoreBonus($("myScore"), "+1", "good");
    else flyScoreBonus($("oppScore"), "", "bad");
  }
  // the team's answer was locked (by me or by my teammate): both of us hear the right / wrong sound once
  if (s.team_choice && s.team_correct !== null && soundQ !== s.question_no) {
    soundQ = s.question_no;
    playSound(s.team_correct ? "correct" : "wrong");
  }

  let msg = feedbackMsg;
  if (s.phase === "reveal" && s.away_loss) {
    // the server decided: a team with a player whose tab was hidden too long loses the question
    msg = awayLossMessage(s);
  } else if (s.phase === "reveal") {
    msg = s.q_winner === "me" ? "Your team got the point."
        : s.q_winner === "opponent" ? (s.team_correct ? "Your team was right, but the other team was faster." : "The other team got the point.")
        : "No point.";
  } else if (inQ && locked && s.team_correct === false) {
    msg = s.lockout_active && s.my_locked_out ? "Wrong. The other team is solving." : "Wrong.";
  } else if (inQ && s.lockout_active && !s.my_locked_out) {
    msg = "The other team got it wrong. " + Math.ceil(s.lockout_seconds_left || 0) + " seconds to solve it.";
  }
  $("feedback").textContent = msg;
  renderAwayNote();

  // what the team is doing right now (under the options)
  const note = $("teamNote");
  let t = "", clash = false;
  if (inQ && !locked) {
    if (s.mismatch) { t = "You picked different options. Pick again."; clash = true; }
    else if (s.mate_gone) t = s.mate + " left. Your pick is your team's answer.";
    else if (myPick && !matePick) t = "Waiting for " + s.mate + " to pick the same option.";
    else if (matePick && !myPick) t = s.mate + " picked an option. Pick the same one to lock it in.";
    else if (!optLocked) t = "Pick an option. Your team locks in when you both pick the same one.";
  } else if (inQ && locked) {
    t = "Your team locked in " + locked.toUpperCase() + ".";
  }
  if (note.textContent !== t) note.textContent = t;
  note.classList.toggle("clash", clash);
}

function nameList(names) {                         // ["a"] -> "a", ["a","b"] -> "a and b"
  return names.join(" and ");
}

function awayLossMessage(s) {
  const mine = s.away_loss.mine || [], theirs = s.away_loss.theirs || [];
  if (mine.length && theirs.length && !s.q_winner) return "Both teams left the tab. No point.";
  const parts = [];
  if (mine.length) parts.push(mine.length > 1 ? "You both left the tab."
    : mine[0] === ME ? "You left the tab." : mine[0] + " left the tab.");
  if (theirs.length) parts.push(nameList(theirs) + " left the tab.");
  if (mine.length && s.q_winner !== "me") parts.push("Your team lost the question.");
  parts.push(s.q_winner === "me" ? "Your team got the point."
           : s.q_winner === "opponent" ? "The other team got the point." : "No point.");
  return parts.join(" ");
}

function renderAwayNote() {
  let msg = "";
  if (state && state.phase === "question") {
    // No rule text and no time limit is ever shown, so nobody can plan around it.
    const parts = [];
    if (Date.now() < warnUntil) parts.push("Don't leave the tab.");
    if (state.mate_away && state.mate) parts.push(state.mate + " left the tab.");
    if (state.opp_away && state.opp_away.length) parts.push(nameList(state.opp_away) + " left the tab.");
    msg = parts.join(" ");
  }
  if (awayNote.textContent !== msg) awayNote.textContent = msg;
}

function clockText(secs) {                        // 75 -> "1:15"
  return Math.floor(secs / 60) + ":" + String(secs % 60).padStart(2, "0");
}

// The question count is a surprise: the top bar stays empty during the countdown and shows "N questions"
// once the reel has landed (count-reel.js ends the same moment).
const COUNT_REVEAL_AT = 2;
function updateCountLabel() {
  if (!state || state.phase !== "countdown") return;
  const secs = (deadline - Date.now()) / 1000;
  const text = secs <= COUNT_REVEAL_AT ? state.total + " questions" : "\u00a0";
  if ($("qLabel").textContent !== text) $("qLabel").textContent = text;
}

const LOCK_NOTE = $("lockNote");
function paintLock() {                             // number + the thin bar that drains under it
  const total = (state && state.lock_seconds) || 10;
  const left = Math.max(0, (lockEnd - Date.now()) / 1000);
  $("lockLeft").textContent = Math.max(1, Math.ceil(left));
  LOCK_NOTE.style.setProperty("--p", Math.min(1, left / total).toFixed(3));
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
  renderAwayNote();                                // lets the "don't leave the tab" warning run out
  const left = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
  if (state.phase === "countdown") {
    const big = $("countdown");
    if (window.VSIntro) VSIntro.tick((deadline - Date.now()) / 1000);
    if (window.CountReel) CountReel.tick((deadline - Date.now()) / 1000, { key: CODE, total: state.total, slow: DUEL_SLOW });
    updateCountLabel();
    big.textContent = left > 0 ? left : "Go!";
    big.classList.toggle("go", left <= 0);
  } else if (state.phase === "question") {
    if (state.lockout_active) {
      const lockLeft = Math.max(0, Math.ceil((lockoutDeadline - Date.now()) / 1000));
      $("timer").textContent = (state.my_locked_out ? "Other team solving \u00b7 " : "Your turn \u00b7 ") + clockText(lockLeft);
    } else {
      $("timer").textContent = qStartMs
        ? "Time " + clockText(Math.max(0, Math.floor((Date.now() - qStartMs) / 1000))) : "";
    }
  } else if (state.phase === "reveal") {
    $("timer").classList.remove("urgent");
    // round title card in the last second or so of the pause (not after the final question: the result follows)
    if (window.RoundCard && state.has_next) {
      RoundCard.tick((deadline - Date.now()) / 1000, {
        key: state.question_no, next: state.display_no + 1, total: state.total,
        me: "Your team", opp: "Rival team", myScore: state.my_score, oppScore: state.opp_score,
      });
    }
    $("timer").textContent = state.has_next ? "Next question in " + left + "s" : "Result in " + left + "s";
  }
}
setInterval(renderTimer, 200);

// ---- score pop: "+1" flies up out of the score when a point is won (always plays: reduced-motion is ignored)
function flyScoreBonus(scoreEl, text, tone) {
  if (!scoreEl || typeof gsap === "undefined") return;       // no GSAP: skip, never break render()
  gsap.fromTo(scoreEl, { scale: 1 },
    { scale: 1.18, duration: 0.15, ease: "power2.out", yoyo: true, repeat: 1, overwrite: "auto" });
  if (!text) return;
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

// ---- picking: tap an option to pick it, tap it again to take the pick back
const RESULT_TEXT = {
  won: "Correct! Your team got the point.",
  late: "Correct, but the other team was faster.",
  wrong_lockout: "Wrong. The other team is solving.",
  wrong_draw: "Both teams wrong. No point.",
  closed: "Too late. Question over.",
  locked: "Options are locked.",
  already: "Your team already answered.",
  wait: "Hold on, the picks are resetting.",
};
async function selectOption(choice) {
  if (!state || state.phase !== "question" || sending || Date.now() < lockEnd) return;
  if (state.team_choice || state.mismatch) return;
  const q = state.question_no;
  const current = localPick && localPick.q === q ? localPick.choice : state.my_pick;
  const next = current === choice ? null : choice;
  sending = true;
  getAudio();                                      // unlock sound while we are inside the click
  localPick = { q: q, choice: next, until: Date.now() + 2500 };
  feedbackMsg = "";
  render(state);                                   // yellow at once
  try {
    const response = await fetch("/api/doubles/" + CODE + "/pick", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ q_no: q, choice: next }),
    });
    const data = await response.json();
    feedbackMsg = RESULT_TEXT[data.result] || "";
    if (["closed", "locked", "already", "wait"].indexOf(data.result) >= 0) localPick = null;   // the server said no
  } catch (err) {
    localPick = null;
    feedbackMsg = "Couldn't send. Try again.";
  }
  sending = false;
  render(state);
}
buttons.forEach((b) => b.addEventListener("click", () => selectOption(b.dataset.choice)));
document.addEventListener("keydown", (e) => {      // A-D and 1-4 pick too
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.target && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;   // typing in the chat is not a pick
  const i = "abcd".indexOf(e.key.toLowerCase());
  const n = "1234".indexOf(e.key);
  const k = i >= 0 ? i : n;
  if (k >= 0) selectOption("abcd"[k]);
});

// ---- the server pushes this player's state; picks stay normal HTTP POSTs
const socket = io({ withCredentials: true });
if (window.bindPresence) window.bindPresence(socket);   // visible tab = online, hidden or closed = offline
socket.on("connect", () => {
  $("conn").hidden = true;
  socket.emit("join_doubles", { code: CODE, away: document.hidden });
});
socket.on("state", (s) => {
  $("conn").hidden = true;
  lockEnd = (s.phase === "question" && s.lock_left > 0) ? Date.now() + s.lock_left * 1000 : 0;
  render(s);
  renderReactions(s);
});
socket.on("disconnect", () => { $("conn").hidden = false; });
socket.on("doubles_gone", () => { window.location.href = "/home"; });
socket.on("force_logout", () => { window.location.href = "/login"; });
socket.on("connect_error", (err) => {
  $("conn").hidden = false;
  if (String((err && err.message) || "").toLowerCase().indexOf("login") !== -1) window.location.href = "/login";
});

// leaving the tab: the server marks this player away; after a few seconds on an open question their team loses it.
// The teammate and the other team are told straight away (state.mate_away / state.opp_away).
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    if (state && state.phase === "question") leftDuringQuestion = true;
  } else if (leftDuringQuestion) {
    leftDuringQuestion = false;
    warnUntil = Date.now() + 8000;                 // warn the player on return
  }
  socket.emit("doubles_away", { code: CODE, away: document.hidden });
});

// make the question harder to copy or save (only stops casual attempts, same as the 1v1 page)
document.addEventListener("contextmenu", (e) => { if (e.target && e.target.id === "question_img") e.preventDefault(); });

// ---- team chat: only my team. The server sends a message to the two teammates' pages and to nobody else.
// New messages arrive over the socket; the history comes when the page joins; if the socket is down a slow poll fills in.
const chatLog = $("chatLog"), chatInput = $("chatInput"), chatSend = $("chatSend"), chatPanel = $("chat");
const chatToggle = $("chatToggle"), chatBadge = $("chatBadge"), chatNote = $("chatNote");
const chatSeen = new Set();
let chatLast = 0, chatUnread = 0;
const chatDocked = window.matchMedia("(min-width: 1000px)");      // wide screens: the chat is always on the left
function chatVisible() { return chatDocked.matches || chatPanel.classList.contains("open"); }
function chatSay(text) { chatNote.textContent = text || ""; chatNote.hidden = !text; }
function chatBadgeShow() { chatBadge.textContent = chatUnread; chatBadge.hidden = chatUnread === 0; }

function addChat(m, quiet) {
  if (!m || chatSeen.has(m.id)) return;                           // the same message can come by socket and by my own send
  chatSeen.add(m.id);
  chatLast = Math.max(chatLast, m.id);
  const mine = m.user === ME;
  const li = document.createElement("li");
  li.className = "dbl-msg" + (mine ? " me" : "");
  if (!mine) { const who = document.createElement("b"); who.textContent = m.user; li.appendChild(who); }
  const text = document.createElement("span");
  text.textContent = m.text;                                      // textContent: a message can never inject HTML
  li.appendChild(text);
  const nearBottom = chatLog.scrollHeight - chatLog.scrollTop - chatLog.clientHeight < 60;
  chatLog.appendChild(li);
  if (mine || nearBottom || quiet) chatLog.scrollTop = chatLog.scrollHeight;
  if (!mine && !quiet && !chatVisible()) { chatUnread++; chatBadgeShow(); }
}

async function sendChat() {
  const text = chatInput.value.trim();
  if (!text || chatSend.disabled) return;
  chatSend.disabled = true;
  chatSay("");
  try {
    const r = await fetch("/api/doubles/" + CODE + "/chat", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: text }),
    });
    const data = await r.json().catch(() => ({}));
    if (r.ok && data.message) {
      addChat(data.message);
      chatInput.value = "";
      if (data.censored) chatSay("Some words were hidden.");      // sexual / abusive words are replaced with ***
    }
    else chatSay(data.error || "Couldn't send. Try again.");
  } catch (err) {
    chatSay("Connection problem. Try again.");
  }
  chatSend.disabled = false;
  chatInput.focus();
}
chatSend.addEventListener("click", sendChat);
chatInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") { e.preventDefault(); sendChat(); }
  else if (e.key === "Escape") chatInput.blur();
});
chatInput.addEventListener("input", () => chatSay(""));

function chatOpenPanel(open) {                                    // narrow screens: the Chat button opens / closes the panel
  chatPanel.classList.toggle("open", open);
  chatToggle.setAttribute("aria-expanded", open ? "true" : "false");
  if (open) { chatUnread = 0; chatBadgeShow(); chatLog.scrollTop = chatLog.scrollHeight; chatInput.focus(); }
}
chatToggle.addEventListener("click", () => chatOpenPanel(!chatPanel.classList.contains("open")));
$("chatClose").addEventListener("click", () => chatOpenPanel(false));

socket.on("doubles_chat", (m) => addChat(m));
socket.on("doubles_chat_history", (d) => ((d && d.messages) || []).forEach((m) => addChat(m, true)));
setInterval(() => {                                               // only while the socket is down
  if (socket.connected || document.hidden) return;
  fetch("/api/doubles/" + CODE + "/chat?after=" + chatLast, { credentials: "same-origin", cache: "no-store" })
    .then((r) => (r.ok ? r.json() : { messages: [] }))
    .then((d) => (d.messages || []).forEach((m) => addChat(m)))
    .catch(() => {});
}, 5000);

// ---- quick reactions: fixed messages and emojis only (no free typing), same as the 1v1 duel.
// The server keeps each of the four players' latest reaction and sends all of them in the state, so the other team
// sees them too. A reaction pops up above the profile picture of whoever sent it.
const reactBtn = $("reactBtn");
const reactTray = $("reactTray");
const reactButtons = Array.from(document.querySelectorAll(".react"));
const REACT_COOLDOWN = 2;     // seconds between reactions (the server enforces this too)
const REACT_SHOW = 4;         // seconds a reaction bubble stays on screen
const seenReaction = {};      // username -> id of the last reaction shown for them
const bubbles = {};           // username -> their bubble

function reactionSource(key) {
  return document.querySelector('.react[data-react="' + key + '"]');
}

function bubbleFor(user) {
  if (bubbles[user]) return bubbles[user];
  const av = document.querySelector('.scorebar .av[data-user="' + String(user).replace(/"/g, "") + '"]');
  const player = av && av.closest(".player");
  if (!player) return null;
  const b = document.createElement("span");
  b.className = "bubble" + (player.classList.contains("right") ? " theirs" : "");
  b.hidden = true;
  b._av = av;
  b._player = player;
  player.appendChild(b);
  bubbles[user] = b;
  return b;
}

function showBubble(user, key, secondsLeft) {
  const src = reactionSource(key);
  const bubble = bubbleFor(user);
  if (!src || !bubble) return;
  bubble.textContent = src.textContent;
  bubble.classList.toggle("emoji", src.classList.contains("emoji"));
  bubble.hidden = false;
  // centre it under the sender's picture (the picture sits at a different place for each of the four players)
  const pr = bubble._player.getBoundingClientRect();
  const ar = bubble._av.getBoundingClientRect();
  const w = bubble.offsetWidth;
  const x = Math.max(8, Math.min(window.innerWidth - w - 8, ar.left + ar.width / 2 - w / 2));
  bubble.style.right = "auto";
  bubble.style.left = (x - pr.left) + "px";
  bubble.style.animation = "none";                 // replay the little pop so a new message is noticed
  void bubble.offsetWidth;
  bubble.style.animation = "";
  clearTimeout(bubble._timer);
  bubble._timer = setTimeout(() => { bubble.hidden = true; }, Math.max(500, secondsLeft * 1000));
}

function renderReactions(s) {
  Object.keys(s.reactions || {}).forEach((user) => {
    const r = s.reactions[user];
    if (!r || r.id === seenReaction[user]) return;
    seenReaction[user] = r.id;                     // show each reaction once
    const left = REACT_SHOW - r.age;               // age is measured by the server
    if (left > 0) showBubble(user, r.key, left);
  });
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
  showBubble(ME, key, REACT_SHOW);                 // show it straight away
  try {
    const response = await fetch("/api/doubles/" + CODE + "/react", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key: key }),
    });
    const data = await response.json();
    if (data.result !== "sent" && bubbles[ME]) bubbles[ME].hidden = true;   // the server said no
  } catch (err) {
    if (bubbles[ME]) bubbles[ME].hidden = true;    // didn't go through
  }
}

reactBtn.addEventListener("click", () => toggleTray());
reactButtons.forEach((b) => b.addEventListener("click", () => sendReaction(b.dataset.react)));
document.addEventListener("keydown", (e) => { if (e.key === "Escape") toggleTray(false); });
