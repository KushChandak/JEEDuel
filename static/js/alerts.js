/* alerts.js  ->  static/js/alerts.js
 *
 * When something needs the player's attention while the tab is in the background, this
 *   1. puts a small red dot on the tab icon (the favicon), and
 *   2. makes the tab title flash between the normal title and a message like "(1) Duel challenge!".
 * Coming back to the tab clears both.
 *
 * What counts: a duel challenge (also doubles teammate invites, they ride in the same list),
 * a friend request (somebody followed you: the server pushes an "alert" event), and a squad invite.
 * presence.js opens the socket (window.appSocket); this file only listens to it.
 * Everything from the server goes in with textContent, never innerHTML.
 */
(function () {
  "use strict";

  var socket = window.appSocket;
  if (!socket) return;

  var FLASH_MS = 1000;
  var baseTitle = document.title;
  var pending = 0;                 // how many things happened while the tab was hidden
  var label = "";                  // the message of the newest one
  var flashTimer = null;
  var showAlt = false;

  /* ---------------------------------------------------------------- favicon dot */
  var iconLink = document.querySelector('link[rel~="icon"]');
  var origHref = iconLink ? iconLink.getAttribute("href") : null;
  var dotHref = null;              // the icon with the dot, drawn once
  var dotBuilding = false;

  function setIcon(href) {
    if (!iconLink) {
      iconLink = document.createElement("link");
      iconLink.rel = "icon";
      document.head.appendChild(iconLink);
    }
    iconLink.removeAttribute("type");
    iconLink.setAttribute("href", href);
  }

  function drawDot(ctx, size) {
    var r = size * 0.22, cx = size - r - 1, cy = r + 1;
    ctx.beginPath(); ctx.arc(cx, cy, r + 2, 0, Math.PI * 2); ctx.fillStyle = "#ffffff"; ctx.fill();
    ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.fillStyle = "#e5333f"; ctx.fill();
  }

  function buildDot(done) {
    if (dotHref) return done(dotHref);
    if (dotBuilding) return;
    dotBuilding = true;
    var size = 64;
    var canvas = document.createElement("canvas");
    canvas.width = canvas.height = size;
    var ctx = canvas.getContext("2d");
    var img = new Image();
    function finish() {
      drawDot(ctx, size);
      try { dotHref = canvas.toDataURL("image/png"); } catch (e) { dotHref = null; }
      dotBuilding = false;
      if (dotHref) done(dotHref);
    }
    img.onload = function () { ctx.drawImage(img, 0, 0, size, size); finish(); };
    img.onerror = function () {                           // no icon found: a plain "J" tile, so the dot still shows
      ctx.fillStyle = "#1b2538"; ctx.fillRect(0, 0, size, size);
      ctx.fillStyle = "#ffffff"; ctx.font = "bold 40px sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText("J", size / 2, size / 2 + 2);
      finish();
    };
    img.src = origHref || "/favicon.ico";
  }

  /* ---------------------------------------------------------------- title flash */
  function render() {
    document.title = showAlt ? "(" + pending + ") " + label : baseTitle;
  }

  function start() {
    if (flashTimer) return;
    showAlt = true;
    render();
    flashTimer = setInterval(function () { showAlt = !showAlt; render(); }, FLASH_MS);
    buildDot(function (href) { if (pending > 0) setIcon(href); });
  }

  function clear() {
    pending = 0;
    if (flashTimer) { clearInterval(flashTimer); flashTimer = null; }
    showAlt = false;
    document.title = baseTitle;
    if (origHref) setIcon(origHref);
    else if (iconLink) setIcon("/favicon.ico");
  }

  function notify(text) {
    if (!document.hidden) return;                         // the person is looking: the popup / toast is enough
    pending += 1;
    label = text;
    start();
    if (flashTimer) { showAlt = true; render(); }
  }

  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) clear();
    else baseTitle = document.title;                      // remember the title as it is when the tab is left
  });
  window.addEventListener("focus", function () { if (!document.hidden) clear(); });

  /* ---------------------------------------------------------------- a small toast for friend requests */
  function toast(text) {
    var t = document.createElement("div");
    t.className = "jd-toast";
    t.setAttribute("role", "status");
    t.textContent = text;
    t.style.cssText = "position:fixed;left:50%;bottom:24px;transform:translateX(-50%);z-index:9999;" +
      "max-width:min(92vw,420px);padding:12px 18px;border-radius:12px;background:var(--surface,#171b22);" +
      "color:var(--text,#f2f4f7);border:1px solid var(--border-strong,#3a4352);box-shadow:0 8px 28px rgba(0,0,0,.35);" +
      "font:600 16px var(--font-body,system-ui,sans-serif);";
    document.body.appendChild(t);
    setTimeout(function () { if (t.parentNode) t.parentNode.removeChild(t); }, 4000);
  }

  /* ---------------------------------------------------------------- what to listen to */
  function watchList(eventName, text, pick) {
    var known = null;                                     // ids already seen; the first snapshot is the baseline
    socket.on(eventName, function (payload) {
      var list = pick(payload);
      if (!Array.isArray(list)) return;
      var ids = {};
      var fresh = 0;
      list.forEach(function (inv) {
        if (!inv || inv.id === undefined) return;
        ids[inv.id] = true;
        if (known && !known[inv.id]) fresh += 1;
      });
      known = ids;
      for (var i = 0; i < fresh; i += 1) notify(text);
    });
  }

  watchList("invites", "Duel challenge!", function (p) { return p && p.invites; });
  watchList("squad_invites", "Squad invite!", function (p) { return Array.isArray(p) ? p : (p && p.invites); });

  socket.on("alert", function (d) {
    if (!d || d.kind !== "friend") return;
    var who = typeof d.from === "string" ? d.from : "Someone";
    if (document.hidden) notify("New friend request!");
    else toast(who + " sent you a friend request");
  });
})();
