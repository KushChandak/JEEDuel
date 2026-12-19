// One socket per page. It keeps the player "online" and the other scripts on the page
// (invites.js, community-badge.js, alerts.js) use window.appSocket for their push updates.
//
// ONLINE = this tab is VISIBLE right now and the heartbeat is getting through.
// A tab in the background keeps its socket open, so the socket alone proves nothing. This file
// therefore tells the server when the tab becomes visible or hidden ("visibility"), and sends the
// heartbeat ("ping") only while it is visible. The server counts a player as online only while
// at least one of their tabs says it is visible.
(function () {
  "use strict";

  if (window.appSocket) return;

  var INTERVAL = 30000;

  function isVisible() { return document.visibilityState === "visible" && !document.hidden; }

  // The socket.io client script is loaded just before this file. If it failed to load, fall
  // back to the HTTP heartbeat (still only while the tab is visible).
  if (typeof window.io !== "function") {
    var httpPing = function () {
      if (!isVisible()) return;
      fetch("/api/ping", { method: "POST", credentials: "same-origin", keepalive: true })
        .catch(function () {});
    };
    setInterval(httpPing, INTERVAL);
    document.addEventListener("visibilitychange", httpPing);
    httpPing();
    return;
  }

  var lastPing = 0;
  var socket = window.io({ withCredentials: true });
  window.appSocket = socket;

  function ping() {
    if (!socket.connected) return;
    lastPing = Date.now();
    socket.emit("ping", { visible: isVisible() });
  }

  function reportVisibility() {
    if (!socket.connected) return;
    lastPing = Date.now();
    socket.emit("visibility", { visible: isVisible() });
  }

  function check() {
    if (isVisible() && Date.now() - lastPing >= INTERVAL) ping();
  }

  socket.on("connect", function () {
    reportVisibility();                         // the server learns this tab's state right after every (re)connect
    socket.emit("sync");                        // refresh invites + unread after a reconnect
  });
  socket.on("force_logout", function () { window.location.href = "/login"; });

  setInterval(check, 5000);
  document.addEventListener("visibilitychange", reportVisibility);   // switching tabs / minimising / locking the phone
  window.addEventListener("pagehide", function () {                 // closing the tab: say "hidden" right away
    if (socket.connected) socket.emit("visibility", { visible: false });
  });
  window.addEventListener("pageshow", function (e) { if (e.persisted) reportVisibility(); });
})();
