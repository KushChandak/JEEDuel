/* Duel invite popups: "X is inviting you to a duel" with Accept and Decline.
 *
 * Loaded by _nav.html, so every normal page has it. The duel and lobby pages do not include
 * the nav, so nobody gets a popup in the middle of a duel.
 *
 * How it works: presence.js opens one socket per page. The server pushes an "invites"
 * snapshot whenever the list changes (a new invite, a decline, an expiry). Each one becomes a
 * card. Accept / Decline are POSTs to /api/invites/<id>/accept and /decline. The SERVER decides
 * everything (is the invite still alive, who gets the seat); this file only shows what the
 * server says.
 * The countdown is only a display: it starts from the server's seconds_left, never from the
 * browser's clock. Everything from the server goes in with textContent, never innerHTML.
 */
(function () {
  "use strict";

  var cfg = document.getElementById("duelInviteConfig");
  if (!cfg) return;

  var POLL_URL = cfg.dataset.poll;                    // /api/invites (for accept / decline)
  var CSRF = cfg.dataset.csrf;
  var FALLBACK_MS = 15000;                            // only used if the socket is unavailable
  var GONE_SHOW_MS = 2500;                            // how long "no longer available" stays

  var SUBJECTS = { math: "math", physics: "physics", chemistry: "chemistry" };
  var SYLLABI = { "11": "11th", "12": "12th", JE: "Full JEE" };

  var cards = {};                                     // invite id -> card
  var stopped = false;                                // logged out, or we are leaving for the duel
  var polling = false;
  var socket = window.appSocket || null;

  /* ---------------------------------------------------------------- waiting-request alert
   * Shared tab alert (squad.js reports squad invites too): while a request is waiting, a red
   * dot sits on the site logo (browser-tab favicon + top-bar brand) and the page title blinks
   * between its normal text and the alert text. All of it clears when nothing is pending. */
  var alertSources = {};                               // "duel" / "squad" -> { count, from }
  var alertOn = false;
  var baseTitle = "";
  var titleTimer = null;
  var titleFlip = false;
  var faviconLink = null;
  var faviconBase = "/favicon.ico";
  var brandEl = document.querySelector(".topbar .brand");

  function drawFaviconDot() {
    var img = new Image();
    img.onload = function () {
      if (!alertOn) return;
      try {
        var size = 64;
        var canvas = document.createElement("canvas");
        canvas.width = canvas.height = size;
        var ctx = canvas.getContext("2d");
        ctx.drawImage(img, 0, 0, size, size);
        ctx.beginPath();
        ctx.arc(size - 15, 15, 12, 0, Math.PI * 2);
        ctx.fillStyle = "#ff2d2d";
        ctx.fill();
        ctx.lineWidth = 5;
        ctx.strokeStyle = "#ffffff";
        ctx.stroke();
        if (faviconLink) faviconLink.href = canvas.toDataURL("image/png");
      } catch (e) { /* canvas unavailable: the brand dot and title still show */ }
    };
    img.onerror = function () {};
    img.src = faviconBase;
  }

  function setFaviconDot(on) {
    if (!faviconLink) {
      faviconLink = document.querySelector('link[rel~="icon"]');
      if (faviconLink) {
        faviconBase = faviconLink.getAttribute("href") || "/favicon.ico";
      } else {
        faviconLink = document.createElement("link");
        faviconLink.rel = "icon";
        document.head.appendChild(faviconLink);
      }
    }
    if (on) drawFaviconDot();
    else faviconLink.href = faviconBase;
  }

  function alertTitle() {
    var duel = alertSources.duel;
    var squad = alertSources.squad;
    if (duel && duel.count > 0) {
      if (duel.count > 1) return duel.count + " duel invites waiting!";
      return (duel.from ? duel.from + " " : "Someone ") + "wants to duel!";
    }
    if (squad && squad.count > 0) {
      if (squad.count > 1) return squad.count + " squad invites waiting!";
      return (squad.from ? squad.from + " " : "Someone ") + "invited you to a squad!";
    }
    return "";
  }

  function paintTitle() {
    titleFlip = !titleFlip;
    document.title = titleFlip ? alertTitle() : baseTitle;
  }

  function refreshAlert() {
    var active = Object.keys(alertSources).some(function (k) { return alertSources[k].count > 0; });
    if (!active) {
      if (!alertOn) return;
      alertOn = false;
      clearInterval(titleTimer);
      titleTimer = null;
      document.title = baseTitle;
      if (brandEl) brandEl.classList.remove("has-alert");
      setFaviconDot(false);
      return;
    }
    if (!alertOn) {
      alertOn = true;
      baseTitle = document.title;
      titleFlip = false;
      if (brandEl) brandEl.classList.add("has-alert");
      setFaviconDot(true);
      paintTitle();                                    // show the alert title at once, then blink
      titleTimer = setInterval(paintTitle, 1000);
    }
  }

  window.TabAlert = {
    set: function (source, count, from) {
      if (count > 0) alertSources[source] = { count: count, from: from || "" };
      else delete alertSources[source];
      refreshAlert();
    }
  };

  function refreshDuelAlert() {
    var ids = stopped ? [] : Object.keys(cards).filter(function (id) { return !cards[id].resolved; });
    var from = "";
    if (ids.length) {
      var top = ids.reduce(function (a, b) { return Number(b) > Number(a) ? b : a; });
      from = (cards[top] && cards[top].from) || "";
    }
    window.TabAlert.set("duel", ids.length, from);
  }

  var root = document.createElement("section");
  root.className = "invite-popups";
  root.setAttribute("aria-label", "Duel invites");
  root.setAttribute("aria-live", "assertive");
  document.body.appendChild(root);

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  /* ---------------------------------------------------------------- cards */
  function detailText(inv) {
    // The question count is never shown: every duel draws 3 to 5 at random when it starts.
    var subject = SUBJECTS[inv.subject] || inv.subject;
    var syllabus = SYLLABI[inv.syllabus] || inv.syllabus;
    var text = subject + ", " + syllabus + " syllabus";
    return text;
  }

  function chaptersText(inv) {
    if (!Array.isArray(inv.chapters)) return "";
    if (!inv.chapters.length) return "All chapters";
    var shown = inv.chapters.slice(0, 3).join(", ");
    return (inv.chapters.length === 1 ? "Chapter: " : "Chapters: ") + shown +
           (inv.chapters.length > 3 ? " +" + (inv.chapters.length - 3) + " more" : "");
  }

  function makeCard(inv) {
    var c = { id: inv.id, from: inv.from, busy: false, resolved: false, total: inv.seconds_left || 1 };

    c.el = el("article", "invite-card");
    var head = el("div", "invite-head");
    var mark = el("span", "invite-mark");
    mark.setAttribute("aria-hidden", "true");
    c.title = el("p", "invite-title");
    c.title.appendChild(el("strong", null, inv.from));
    c.title.appendChild(document.createTextNode(" is inviting you to a duel"));
    head.appendChild(mark);
    head.appendChild(c.title);

    c.msg = el("p", "invite-msg");
    c.msg.setAttribute("role", "status");
    c.msg.hidden = true;

    var actions = el("div", "invite-actions");
    c.accept = el("button", "btn", "Accept");
    c.accept.type = "button";
    c.accept.setAttribute("aria-label", "Accept the duel invite from " + inv.from);
    c.decline = el("button", "btn ghost", "Decline");
    c.decline.type = "button";
    c.decline.setAttribute("aria-label", "Decline the duel invite from " + inv.from);
    actions.appendChild(c.accept);
    actions.appendChild(c.decline);

    c.time = el("p", "invite-time");
    c.bar = el("div", "invite-bar");
    c.barFill = el("i");
    c.bar.appendChild(c.barFill);

    c.el.appendChild(head);
    c.el.appendChild(el("p", "invite-detail", detailText(inv)));
    var chapters = chaptersText(inv);                  // textContent only: chapter names come from the server
    if (chapters) c.el.appendChild(el("p", "invite-detail", chapters));
    c.el.appendChild(c.msg);
    c.el.appendChild(actions);
    c.el.appendChild(c.time);
    c.el.appendChild(c.bar);

    c.accept.addEventListener("click", function () { answer(c, "accept"); });
    c.decline.addEventListener("click", function () { answer(c, "decline"); });

    setLeft(c, inv.seconds_left);
    paint(c);
    return c;
  }

  function setLeft(c, seconds) {
    c.endsAt = performance.now() + seconds * 1000;
    if (seconds > c.total) c.total = seconds;         // the bar is "time left out of the most we saw"
  }

  function leftSeconds(c) {
    return Math.max(0, Math.ceil((c.endsAt - performance.now()) / 1000));
  }

  function paint(c) {
    var s = leftSeconds(c);
    c.time.textContent = c.resolved ? "" : "Expires in " + s + "s";
    c.barFill.style.width = (c.resolved ? 0 : Math.min(100, (100 * s) / c.total)) + "%";
  }

  function say(c, text) {
    c.msg.textContent = text || "";
    c.msg.hidden = !text;
  }

  function enable(c, on) {
    c.accept.disabled = !on;
    c.decline.disabled = !on;
  }

  function remove(c) {
    if (!cards[c.id]) return;
    delete cards[c.id];
    c.el.classList.add("leaving");
    setTimeout(function () { if (c.el.parentNode) c.el.parentNode.removeChild(c.el); }, 180);
    refreshDuelAlert();
  }

  /* ---------------------------------------------------------------- answering */
  function goneText(c, reason) {
    if (reason === "expired") return "This invite has expired.";
    if (reason === "cancelled") return c.from + " cancelled the invite.";
    if (reason === "declined") return "You already declined this invite.";
    return "This invite is no longer available.";
  }

  function answer(c, action) {
    if (c.busy || c.resolved) return;
    c.busy = true;
    enable(c, false);
    say(c, "");
    fetch(POLL_URL.replace(/\/$/, "") + "/" + c.id + "/" + action, {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRF-Token": CSRF, "Accept": "application/json" }
    }).then(function (r) {
      return r.json().then(function (d) { return d; }, function () { return {}; });
    }).then(function (d) {
      if (d.result === "accepted" && d.url) {
        stopped = true;                               // leaving: keep the cards as they are
        refreshDuelAlert();                           // stop the logo dot / title blink now
        say(c, "Starting your duel...");
        window.location.href = d.url;
        return;
      }
      if (d.result === "declined") { remove(c); return; }
      if (d.result === "gone") {
        c.resolved = true;
        refreshDuelAlert();                           // this invite no longer counts
        say(c, goneText(c, d.reason));
        c.accept.hidden = true;
        c.decline.hidden = true;
        paint(c);
        setTimeout(function () { remove(c); }, GONE_SHOW_MS);
        return;
      }
      if (d.result === "busy") {
        c.busy = false;
        enable(c, true);
        say(c, "You are in another duel. Finish it first.");
        return;
      }
      throw new Error("unexpected answer");
    }).catch(function () {
      c.busy = false;
      enable(c, true);
      say(c, "Something went wrong. Try again.");
    });
  }

  /* ---------------------------------------------------------------- push / fallback */
  function sync(data) {
    var seen = {};
    var list = data.invites || [];
    // building oldest first puts the newest on top
    list.slice().reverse().forEach(function (inv) {
      seen[inv.id] = true;
      var c = cards[inv.id];
      if (!c) {
        c = cards[inv.id] = makeCard(inv);
        root.insertBefore(c.el, root.firstChild);     // newest on top
      } else if (!c.resolved) {
        setLeft(c, inv.seconds_left);                 // re-sync with the server's clock
      }
    });
    Object.keys(cards).forEach(function (id) {
      var c = cards[id];
      if (!seen[id] && !c.busy && !c.resolved) remove(c);   // cancelled or expired meanwhile
    });
    refreshDuelAlert();
  }

  function poll() {
    if (stopped || polling || document.hidden) return;
    polling = true;
    fetch(POLL_URL, {
      credentials: "same-origin",
      cache: "no-store",
      headers: { "Accept": "application/json" }
    }).then(function (r) {
      if (r.status === 401) { stopped = true; throw new Error("logged out"); }
      if (!r.ok) throw new Error("poll failed");
      return r.json();
    }).then(sync).catch(function () { /* try again next time */ }).then(function () {
      polling = false;
    });
  }

  /* the countdown text and bar, twice a second */
  setInterval(function () {
    if (stopped) return;
    Object.keys(cards).forEach(function (id) {
      var c = cards[id];
      if (c.resolved) return;
      paint(c);
      if (leftSeconds(c) === 0 && !c.busy) remove(c);  // ran out; the server expires it too
    });
  }, 500);

  if (socket) {
    socket.on("invites", function (data) { if (!stopped) sync(data || {}); });
    socket.on("connect", function () { poll(); });   // resync once after a reconnect
    socket.on("force_logout", function () { stopped = true; refreshDuelAlert(); });
    poll();                                          // one initial snapshot
  } else {
    setInterval(poll, FALLBACK_MS);
    document.addEventListener("visibilitychange", function () { if (!document.hidden) poll(); });
    poll();
  }
})();