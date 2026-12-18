// One socket per page. It keeps the player "online" ONLY while this tab is visible and still
// heartbeating: the server is told when the tab hides / returns ("presence"), and a visible
// tab sends a "ping" every 30 seconds. A hidden tab that keeps polling is offline. The other
// scripts on the page (invites.js, community-badge.js) use window.appSocket for push updates.
(function () {
  "use strict";

  // Attach presence + heartbeat to a socket the page already opened (the standalone duel,
  // doubles and lobby pages create their own). Returns nothing; safe to call once per socket.
  function bindPresence(socket) {
    var INTERVAL = 30000;
    var lastPing = 0;

    function report() {
      socket.emit("presence", { hidden: document.hidden });
    }

    function ping() {
      lastPing = Date.now();
      socket.emit("ping");
    }

    function check() {
      if (!document.hidden && Date.now() - lastPing >= INTERVAL) ping();
    }

    socket.on("connect", function () {
      lastPing = document.hidden ? 0 : Date.now();
      report();                                     // hidden tab -> offline; visible -> online
      if (window.appSocket === socket) socket.emit("sync");   // refresh invites + unread after a reconnect
    });
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden) lastPing = Date.now();
      report();
    });
    setInterval(check, 5000);
  }
  window.bindPresence = bindPresence;

  // The page script opens its own socket and calls window.bindPresence(socket).
  if (window.PRESENCE_EXTERNAL) return;

  // The socket.io client script is loaded just before this file. If it failed to load, fall
  // back to the heartbeat endpoint so presence keeps working. Each tab sends its own id, so
  // hiding or closing one tab does not mark the player offline while another visible tab is
  // open (the server tracks these ids like it tracks socket ids).
  if (typeof window.io !== "function") {
    var tabId = (window.crypto && crypto.randomUUID)
      ? crypto.randomUUID()
      : String(Date.now()) + Math.random().toString(36).slice(2);

    function send(hidden) {
      fetch("/api/ping", {
        method: "POST",
        credentials: "same-origin",
        keepalive: true,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ hidden: hidden, tab: tabId })
      }).catch(function () {});
    }

    function beat() { send(document.hidden); }
    function leave() { send(true); }

    beat();                                         // visible -> online now, hidden -> not counted
    setInterval(function () { if (!document.hidden) send(false); }, 30000);
    document.addEventListener("visibilitychange", beat);
    window.addEventListener("pagehide", leave);     // closing the tab goes offline at once
    window.addEventListener("pageshow", function (e) { if (e.persisted) beat(); });
    return;
  }

  if (window.appSocket) return;
  var socket = window.io({ withCredentials: true });
  window.appSocket = socket;
  socket.on("force_logout", function () { window.location.href = "/login"; });
  bindPresence(socket);
})();
