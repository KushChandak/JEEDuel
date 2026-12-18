/* squad.js  ->  static/js/squad.js
 *
 * The streak popup in the top bar. Click the flame badge and a card opens with:
 *   1. your own streak and this week's calendar (Mon to Sun),
 *   2. "Squad streak": the squad's members in one horizontal row of circles, with plus circles for friends
 *      you can still add, and a "Create squad" button when you are not in one yet.
 * It also shows the "X invited you to join a squad" cards (Join / Decline) on every page.
 *
 * The SERVER decides everything (who is in the squad, whether the day counts, whether an invite is still
 * alive). This file only draws what /api/squad says and sends the buttons' clicks. Everything that comes
 * from the server goes in with textContent, never innerHTML.
 * Loaded by _nav.html after invites.js; it reads its settings from <div id="squadConfig">.
 */
(function () {
  "use strict";

  var cfg = document.getElementById("squadConfig");
  var btn = document.getElementById("streakBtn");
  if (!cfg || !btn) return;

  var URLS = {
    state: cfg.dataset.state, invites: cfg.dataset.invites, create: cfg.dataset.create,
    invite: cfg.dataset.invite, leave: cfg.dataset.leave, search: cfg.dataset.search
  };
  var CSRF = cfg.dataset.csrf;
  var NS = "http://www.w3.org/2000/svg";
  var FLAME = '<svg viewBox="0 0 24 24" aria-hidden="true"><path class="flame-outer" d="M12 2c0 0 .5 3.5-2 6.5C8 11 6 12.5 6 15.5a6 6 0 0 0 12 0c0-2-1-3.5-2-4.5-.3 1.2-1 2-2 2.3.7-3.3-.2-7.5-2-11.3z"/><path class="flame-inner" d="M12 21a3 3 0 0 1-3-3c0-1.5 1-2.5 3-4.5 2 2 3 3 3 4.5a3 3 0 0 1-3 3z"/></svg>';
  var CHECK = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';

  var state = null;          // the last answer of /api/squad
  var pop = null;            // the popup element (built the first time it opens)
  var parts = {};            // meBox, squadBox, panelBox inside the popup
  var isOpen = false;
  var panel = null;          // null, or { mode: "create" | "invite", picked: [], ... } while the form is open
  var flash = "";            // a short message under the member row (what happened to the last invites)
  var leaveArmed = false;

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  function api(url, body) {
    var opts = { credentials: "same-origin", cache: "no-store", headers: { "Accept": "application/json", "X-CSRF-Token": CSRF } };
    if (body !== undefined) {
      opts.method = "POST";
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    return fetch(url, opts).then(function (r) {
      return r.json().then(function (d) { d = d || {}; d.__status = r.status; return d; },
                           function () { return { error: "Something went wrong.", __status: r.status }; });
    });
  }

  function avatar(url, size) {
    var s = el("span", "av av-" + (size || "md"));
    var img = el("img");
    img.alt = "";
    img.src = url;
    s.appendChild(img);
    return s;
  }

  function timeLeft(seconds) {
    var h = Math.floor(seconds / 3600), m = Math.floor((seconds % 3600) / 60);
    return h > 0 ? h + "h " + m + "m" : Math.max(1, m) + "m";
  }

  /* ---------------------------------------------------------------- the popup */
  function build() {
    pop = el("div", "sq-pop");
    pop.setAttribute("role", "dialog");
    pop.setAttribute("aria-label", "Your streaks");
    pop.tabIndex = -1;
    pop.hidden = true;
    parts.meBox = el("section", "sq-me");
    parts.squadBox = el("section", "sq-squad");
    parts.panelBox = el("div", "sq-panelbox");
    pop.appendChild(parts.meBox);
    pop.appendChild(el("div", "sq-sep"));
    pop.appendChild(parts.squadBox);
    pop.appendChild(parts.panelBox);
    document.body.appendChild(pop);
  }

  function place() {
    if (!pop || !isOpen) return;
    var r = btn.getBoundingClientRect();
    var vw = document.documentElement.clientWidth;
    var w = Math.min(380, vw - 20);
    pop.style.width = w + "px";
    pop.style.left = Math.min(Math.max(10, r.right - w), vw - w - 10) + "px";
    pop.style.top = (r.bottom + 10) + "px";
    pop.style.maxHeight = Math.max(240, window.innerHeight - r.bottom - 24) + "px";
  }

  function openPop() {
    if (!pop) build();
    isOpen = true;
    pop.hidden = false;
    btn.setAttribute("aria-expanded", "true");
    place();
    if (state) renderAll();
    refresh();
  }

  function closePop() {
    if (!pop) return;
    isOpen = false;
    pop.hidden = true;
    btn.setAttribute("aria-expanded", "false");
    leaveArmed = false;
  }

  btn.addEventListener("click", function () { isOpen ? closePop() : openPop(); });
  document.addEventListener("click", function (e) {
    if (!isOpen) return;
    // A button inside the popup that redraws itself (Create, Leave) is already gone from the page when the
    // click reaches here, so "is the target inside the popup?" would say no. composedPath() remembers where it was.
    var path = e.composedPath ? e.composedPath() : [];
    if (path.indexOf(pop) !== -1 || path.indexOf(btn) !== -1) return;
    if (!e.target.isConnected) return;
    if (root && root.contains(e.target)) return;           // answering an invite card is not a click "away"
    if (pop.contains(e.target) || btn.contains(e.target)) return;
    closePop();
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && isOpen) { closePop(); btn.focus(); }
  });
  window.addEventListener("resize", place);
  window.addEventListener("scroll", place, { passive: true });

  function refresh() {
    return api(URLS.state).then(function (d) {
      if (d && d.me) { state = d; if (isOpen) renderAll(); updateBadge(); }
    }).catch(function () {});
  }

  /* the little flame number in the top bar follows what the server says */
  function updateBadge() {
    var n = btn.querySelector(".streak-count");
    var f = btn.querySelector(".streak-flame");
    if (n && state) n.textContent = state.me.current;
    if (f && state) {
      f.classList.toggle("active", !!state.me.active_today);
      f.classList.toggle("dim", !state.me.active_today);
    }
  }

  /* ---------------------------------------------------------------- 1. my streak + week */
  function renderMe() {
    var me = state.me, box = parts.meBox;
    box.textContent = "";
    var top = el("div", "sq-me-top");
    var fl = el("span", "sq-flame" + (me.active_today ? " on" : ""));
    fl.innerHTML = FLAME;                                   // a fixed icon, nothing from the server
    var txt = el("div", "sq-me-txt");
    var big = el("p", "sq-big");
    big.appendChild(el("b", null, String(me.current)));
    big.appendChild(document.createTextNode(" day streak"));
    var sub = el("p", "sq-sub", me.active_today
      ? "Done for today. Longest: " + me.longest
      : (me.current > 0 ? "Play today to keep it. Longest: " + me.longest : "Play today to start a streak."));
    txt.appendChild(big);
    txt.appendChild(sub);
    top.appendChild(fl);
    top.appendChild(txt);
    box.appendChild(top);

    var week = el("div", "sq-week");
    me.week.forEach(function (d) {
      var cell = el("div", "sq-day" + (d.active ? " done" : "") + (d.today ? " today" : "") + (d.future ? " future" : ""));
      var dot = el("span", "sq-dot");
      if (d.active) dot.innerHTML = CHECK;                  // a fixed icon
      cell.appendChild(dot);
      cell.appendChild(el("small", null, d.label));
      cell.title = d.date;
      week.appendChild(cell);
    });
    box.appendChild(week);
  }

  /* ---------------------------------------------------------------- 2. the squad */
  function slotsLeft() {
    var sq = state.squad;
    var used = sq ? sq.members.length + sq.pending.length : 0;
    return Math.max(0, state.max_members - used);
  }

  function renderSquad() {
    var box = parts.squadBox, sq = state.squad;
    box.textContent = "";

    var head = el("div", "sq-head");
    head.appendChild(el("h3", null, "Squad streak"));
    if (!sq) {
      var make = el("button", "sq-make", "Create squad");
      make.type = "button";
      make.addEventListener("click", function () { openPanel("create"); });
      head.appendChild(make);
    } else {
      var chip = el("span", "sq-chip" + (sq.streak > 0 ? " on" : ""));
      var f = el("span", "sq-chip-flame");
      f.innerHTML = FLAME;
      chip.appendChild(f);
      chip.appendChild(el("b", null, String(sq.streak)));
      head.appendChild(chip);
    }
    box.appendChild(head);
    if (sq) box.appendChild(el("p", "sq-name", sq.name));

    // the horizontal row of circles: members, then people we asked, then plus circles
    var row = el("div", "sq-members");
    if (sq) {
      sq.members.forEach(function (m) {
        var item = el("div", "sq-mem" + (m.done ? " done" : ""));
        var ring = el("span", "sq-ring");
        ring.appendChild(avatar(m.avatar, "md"));
        if (m.done) { var tick = el("span", "sq-tick"); tick.innerHTML = CHECK; ring.appendChild(tick); }
        item.appendChild(ring);
        item.appendChild(el("small", null, m.me ? "You" : m.username));
        item.title = m.username + (m.done ? " played today" : " has not played today");
        row.appendChild(item);
      });
      sq.pending.forEach(function (p) {
        var item = el("div", "sq-mem pending");
        var ring = el("span", "sq-ring");
        ring.appendChild(avatar(p.avatar, "md"));
        item.appendChild(ring);
        item.appendChild(el("small", null, p.username));
        item.title = p.username + " was invited";
        row.appendChild(item);
      });
    }
    var left = slotsLeft();
    var filled = sq ? sq.members.length + sq.pending.length : 0;
    var plus = left === 0 ? 0 : Math.max(1, Math.min(left, 5 - filled));
    for (var i = 0; i < plus; i++) {
      var p = el("button", "sq-plus");
      p.type = "button";
      p.setAttribute("aria-label", sq ? "Invite a friend to your squad" : "Create a squad and add friends");
      p.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>';
      p.addEventListener("click", function () { openPanel(sq ? "invite" : "create"); });
      row.appendChild(p);
    }
    box.appendChild(row);

    // one line about today
    var status = "";
    if (!sq) {
      status = "Keep a streak with your friends. Everyone has to play every day.";
    } else if (sq.members.length < 2) {
      status = "";                       // nothing to say yet: the plus circles already invite
    } else if (sq.complete_today) {
      status = "Everyone played. Squad streak is safe for today.";
    } else {
      var done = sq.members.filter(function (m) { return m.done; }).length;
      status = done + " of " + sq.members.length + " played today. " + timeLeft(state.seconds_left) + " left.";
    }
    if (status) box.appendChild(el("p", "sq-status", status));
    if (flash) box.appendChild(el("p", "sq-flash", flash));

    if (sq) {
      var leave = el("button", "sq-leave", leaveArmed ? "Tap again to leave" : "Leave squad");
      leave.type = "button";
      leave.addEventListener("click", function () {
        if (!leaveArmed) {
          leaveArmed = true;
          renderSquad();
          setTimeout(function () { if (leaveArmed) { leaveArmed = false; if (isOpen) renderSquad(); } }, 4000);
          return;
        }
        leaveArmed = false;
        api(URLS.leave, {}).then(function (d) {
          if (d.state) { state = d.state; flash = ""; closePanel(); renderAll(); }
        });
      });
      box.appendChild(leave);
    }
  }

  function renderAll() {
    if (!state || !pop) return;
    renderMe();
    renderSquad();
  }

  /* ---------------------------------------------------------------- the create / invite form */
  function closePanel() {
    panel = null;
    if (parts.panelBox) parts.panelBox.textContent = "";
  }

  function openPanel(mode) {
    if (panel && panel.mode === mode) { closePanel(); return; }
    var sq = state.squad;
    panel = { mode: mode, picked: [], timer: null };
    panel.cap = mode === "create" ? state.max_members - 1 : slotsLeft();
    var box = parts.panelBox;
    box.textContent = "";
    var form = el("div", "sq-panel");

    if (mode === "create") {
      form.appendChild(el("label", "sq-label", "Squad name"));
      panel.name = el("input", "sq-input");
      panel.name.type = "text";
      panel.name.maxLength = state.name_max;
      panel.name.autocomplete = "off";
      form.appendChild(panel.name);
    } else {
      form.appendChild(el("p", "sq-label", "Invite to " + sq.name));
    }

    form.appendChild(el("label", "sq-label", "Add friends (" + panel.cap + " more can join)"));
    panel.chips = el("div", "sq-chips");
    form.appendChild(panel.chips);
    panel.search = el("input", "sq-input");
    panel.search.type = "text";
    panel.search.autocomplete = "off";
    panel.search.maxLength = 20;
    form.appendChild(panel.search);
    panel.results = el("div", "sq-results");
    form.appendChild(panel.results);
    panel.msg = el("p", "sq-msg");
    panel.msg.setAttribute("role", "status");
    form.appendChild(panel.msg);

    var actions = el("div", "sq-actions");
    panel.go = el("button", "btn", mode === "create" ? "Create squad" : "Send invites");
    panel.go.type = "button";
    var cancel = el("button", "btn ghost", "Cancel");
    cancel.type = "button";
    actions.appendChild(panel.go);
    actions.appendChild(cancel);
    form.appendChild(actions);
    box.appendChild(form);

    panel.search.addEventListener("input", function () {
      clearTimeout(panel.timer);
      var p = panel;
      p.timer = setTimeout(function () { if (panel === p) runSearch(); }, 250);
    });
    cancel.addEventListener("click", closePanel);
    panel.go.addEventListener("click", submit);
    renderChips();
    runSearch();                                            // an empty search = the players you follow
    (mode === "create" ? panel.name : panel.search).focus();
    if (box.scrollIntoView) box.scrollIntoView({ block: "nearest" });
  }

  function isPicked(name) {
    return panel.picked.some(function (p) { return p.username === name; });
  }

  function renderChips() {
    panel.chips.textContent = "";
    panel.picked.forEach(function (p) {
      var chip = el("span", "sq-pick");
      chip.appendChild(avatar(p.avatar, "xs"));
      chip.appendChild(el("span", null, p.username));
      var x = el("button", null, "\u00d7");
      x.type = "button";
      x.setAttribute("aria-label", "Remove " + p.username);
      x.addEventListener("click", function () {
        panel.picked = panel.picked.filter(function (q) { return q.username !== p.username; });
        renderChips();
        runSearch();
      });
      chip.appendChild(x);
      panel.chips.appendChild(chip);
    });
    panel.chips.hidden = !panel.picked.length;
  }

  function runSearch() {
    var p = panel;
    if (!p) return;
    var q = p.search.value.trim();
    api(URLS.search + "?q=" + encodeURIComponent(q)).then(function (d) {
      if (panel !== p) return;
      var taken = {};
      if (state.squad) {
        state.squad.members.forEach(function (m) { taken[m.username] = true; });
        state.squad.pending.forEach(function (m) { taken[m.username] = true; });
      }
      p.results.textContent = "";
      var list = (d.players || []).filter(function (x) { return !taken[x.username] && !isPicked(x.username); });
      if (!list.length) {
        p.results.appendChild(el("p", "sq-none", q ? "No players found." : "Search for a player by username."));
        return;
      }
      list.forEach(function (x) {
        var row = el("button", "sq-row");
        row.type = "button";
        row.appendChild(avatar(x.avatar, "sm"));
        row.appendChild(el("span", "sq-row-name", x.username));
        if (x.online) row.appendChild(el("i", "sq-online"));
        row.appendChild(el("span", "sq-add", "Add"));
        row.addEventListener("click", function () {
          if (p.picked.length >= p.cap) { say("You can add " + p.cap + " more player" + (p.cap === 1 ? "" : "s") + "."); return; }
          p.picked.push({ username: x.username, avatar: x.avatar });
          say("");
          renderChips();
          runSearch();
        });
        p.results.appendChild(row);
      });
    }).catch(function () {});
  }

  function say(text) {
    if (panel) panel.msg.textContent = text || "";
  }

  function skippedText(skipped) {
    if (!skipped || !skipped.length) return "";
    return skipped.map(function (s) { return s.user + ": " + s.reason; }).join(". ") + ".";
  }

  function submit() {
    var p = panel;
    if (!p || p.busy) return;
    var names = p.picked.map(function (x) { return x.username; });
    var url, body;
    if (p.mode === "create") {
      var name = p.name.value.trim();
      if (name.length < 2) { say("Give your squad a name."); p.name.focus(); return; }
      url = URLS.create;
      body = { name: name, invite: names };
    } else {
      if (!names.length) { say("Pick at least one player."); return; }
      url = URLS.invite;
      body = { invite: names };
    }
    p.busy = true;
    p.go.disabled = true;
    api(url, body).then(function (d) {
      p.busy = false;
      p.go.disabled = false;
      if (d.error) { say(d.error); return; }
      if (d.state) state = d.state;
      var parts2 = [];
      if (d.sent && d.sent.length) parts2.push("Invited " + d.sent.join(", ") + ".");
      var sk = skippedText(d.skipped);
      if (sk) parts2.push(sk);
      flash = parts2.join(" ");
      closePanel();
      renderAll();
    }).catch(function () {
      p.busy = false;
      p.go.disabled = false;
      say("Something went wrong. Try again.");
    });
  }

  /* ---------------------------------------------------------------- invite cards (every page) */
  var cards = {};
  var root = document.querySelector(".invite-popups");
  if (!root) {
    root = el("section", "invite-popups");
    root.setAttribute("aria-label", "Invites");
    document.body.appendChild(root);
  }

  function removeCard(c) {
    if (!cards[c.id]) return;
    delete cards[c.id];
    c.el.classList.add("leaving");
    setTimeout(function () { if (c.el.parentNode) c.el.parentNode.removeChild(c.el); }, 180);
    refreshSquadAlert();
  }

  // shared tab alert (invites.js): dot on the logo + blinking title while a squad invite waits
  function refreshSquadAlert() {
    if (!window.TabAlert) return;
    var ids = Object.keys(cards).filter(function (id) { return !cards[id].resolved; });
    var from = "";
    if (ids.length) {
      var top = ids.reduce(function (a, b) { return Number(b) > Number(a) ? b : a; });
      from = (cards[top] && cards[top].from) || "";
    }
    window.TabAlert.set("squad", ids.length, from);
  }

  function makeCard(inv) {
    var c = { id: inv.id, from: inv.from || "", busy: false, resolved: false };
    c.el = el("article", "invite-card sq-invite");
    var head = el("div", "invite-head");
    var mark = el("span", "invite-mark");
    mark.setAttribute("aria-hidden", "true");
    var title = el("p", "invite-title");
    title.appendChild(el("strong", null, inv.from));
    title.appendChild(document.createTextNode(" invited you to a squad"));
    head.appendChild(mark);
    head.appendChild(title);
    c.el.appendChild(head);
    c.el.appendChild(el("p", "invite-detail", inv.squad + " \u00b7 " + inv.members + " of " + inv.max + " players"));
    c.msg = el("p", "invite-msg");
    c.msg.setAttribute("role", "status");
    c.msg.hidden = true;
    c.el.appendChild(c.msg);
    var actions = el("div", "invite-actions");
    c.join = el("button", "btn", "Join");
    c.join.type = "button";
    c.no = el("button", "btn ghost", "Decline");
    c.no.type = "button";
    actions.appendChild(c.join);
    actions.appendChild(c.no);
    c.el.appendChild(actions);
    c.join.addEventListener("click", function () { answer(c, "accept"); });
    c.no.addEventListener("click", function () { answer(c, "decline"); });
    return c;
  }

  function sayCard(c, text) {
    c.msg.textContent = text || "";
    c.msg.hidden = !text;
  }

  function answer(c, action) {
    if (c.busy) return;
    c.busy = true;
    c.join.disabled = c.no.disabled = true;
    sayCard(c, "");
    api(URLS.invites + "/" + c.id + "/" + action, {}).then(function (d) {
      c.busy = false;
      if (d.result === "accepted") {
        if (d.state) state = d.state;
        removeCard(c);
        updateBadge();
        if (isOpen) renderAll();
        toast("You joined " + (state && state.squad ? state.squad.name : "the squad") + ".");
        return;
      }
      if (d.result === "declined") { removeCard(c); return; }
      c.join.disabled = c.no.disabled = false;
      if (d.result === "in_squad") { sayCard(c, "You are already in a squad. Leave it first."); return; }
      if (d.result === "full") {
        c.resolved = true;
        refreshSquadAlert();
        sayCard(c, "That squad is full.");
        setTimeout(function () { removeCard(c); }, 2500);
        return;
      }
      if (d.result === "gone") {
        c.resolved = true;
        refreshSquadAlert();
        sayCard(c, "This invite is no longer available.");
        c.join.hidden = c.no.hidden = true;
        setTimeout(function () { removeCard(c); }, 2500);
        return;
      }
      sayCard(c, "Something went wrong. Try again.");
    }).catch(function () {
      c.busy = false;
      c.join.disabled = c.no.disabled = false;
      sayCard(c, "Something went wrong. Try again.");
    });
  }

  function syncInvites(data) {
    var seen = {};
    (data.invites || []).slice().reverse().forEach(function (inv) {
      seen[inv.id] = true;
      if (!cards[inv.id]) {
        var c = makeCard(inv);
        cards[inv.id] = c;
        root.insertBefore(c.el, root.firstChild);
      }
    });
    Object.keys(cards).forEach(function (id) { if (!seen[id]) removeCard(cards[id]); });
    refreshSquadAlert();
  }

  function loadInvites() {
    return api(URLS.invites).then(function (d) { if (d && d.invites) syncInvites(d); }).catch(function () {});
  }

  /* ---------------------------------------------------------------- small toast */
  function toast(text) {
    var t = el("div", "sq-toast", text);
    t.setAttribute("role", "status");
    document.body.appendChild(t);
    setTimeout(function () { t.classList.add("leaving"); }, 3200);
    setTimeout(function () { if (t.parentNode) t.parentNode.removeChild(t); }, 3600);
  }

  /* ---------------------------------------------------------------- live updates */
  var socket = window.appSocket || null;
  if (socket) {
    socket.on("squad_invites", syncInvites);
    socket.on("squad_update", function (msg) {
      refresh().then(function () {
        if (msg && msg.event === "streak_up" && state && state.squad) {
          toast("Squad streak: " + state.squad.streak + (state.squad.streak === 1 ? " day!" : " days!"));
        }
      });
    });
    socket.on("connect", function () { loadInvites(); if (isOpen) refresh(); });
  }
  window.addEventListener("pageshow", function (e) { if (e.persisted) { loadInvites(); if (isOpen) refresh(); } });

  loadInvites();
})();