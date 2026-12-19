// lobby-link.js -> static/js/lobby-link.js
// The host's waiting screen for a challenge link. The socket works like lobby.js: when the friend takes the guest
// seat the server pushes "playing" and this page moves to the duel. Also: the Copy button and the expiry countdown.
(function () {
  "use strict";
  var statusText = document.getElementById("statusText");
  var expiry = document.getElementById("glExpiry");
  var copyBtn = document.getElementById("glCopy");

  var socket = io({ withCredentials: true });
  document.addEventListener("visibilitychange", function () { if (socket.connected) socket.emit("visibility", { visible: !document.hidden }); });
  socket.on("connect", function () { socket.emit("join_lobby", { code: CODE, visible: !document.hidden }); });
  socket.on("lobby", function (data) {
    if (!data) return;
    if (data.status === "playing") { statusText.textContent = "Your friend joined!"; window.location.replace("/duel/" + CODE); }
    else if (data.status === "finished") window.location.replace("/result/" + CODE);
    else if (data.status === "closed") window.location.href = "/home";
  });
  socket.on("lobby_closed", function () { window.location.href = "/duel/friend"; });   // cancelled, or the lobby is gone
  socket.on("force_logout", function () { window.location.href = "/login"; });

  // Copy the link (clipboard API when the page is secure, a selection fallback otherwise)
  if (copyBtn) copyBtn.addEventListener("click", function () {
    var link = copyBtn.dataset.link, done = function () {
      copyBtn.textContent = "Copied!"; setTimeout(function () { copyBtn.textContent = "Copy link"; }, 1600);
    };
    if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(link).then(done, fallback); }
    else fallback();
    function fallback() {
      var ta = document.createElement("textarea"); ta.value = link; ta.setAttribute("readonly", "");
      ta.style.position = "fixed"; ta.style.opacity = "0"; document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy"); done(); } catch (e) { /* the link is on screen to copy by hand */ }
      document.body.removeChild(ta);
    }
  });

  // Expiry countdown (the server's number of seconds left, counted down here)
  var left = typeof SECONDS_LEFT === "number" ? SECONDS_LEFT : 0, t0 = Date.now();
  function tick() {
    var remaining = Math.max(0, left - Math.floor((Date.now() - t0) / 1000));
    if (remaining <= 0) {
      expiry.textContent = "This link has expired. Go back and make a new one.";
      if (copyBtn) copyBtn.disabled = true;
      var wa = document.getElementById("glWhatsapp"); if (wa) wa.setAttribute("aria-disabled", "true");
      return;
    }
    setTimeout(tick, 1000);
  }
  tick();
})();
