/* The waiting screen of a DUEL INVITE (the lobby you land on after pressing Challenge).
 *
 * lobby.html loads this INSTEAD of lobby.js when the lobby was made for an invite, because
 * here there are more things to wait for than a joining player: the invited player can also
 * decline, or not answer in time. The socket pushes the same payload GET /api/lobby/<code>
 * used to return. The open socket is also the heartbeat that tells the server you are still
 * here: if you close this page, the server cancels the invite (so a friend can't accept an
 * invite from somebody who left).
 *
 * What the server says (see lobby_payload in app.py):
 *   status "playing"                    -> they accepted: go to the duel
 *   status "waiting" + invite pending   -> keep waiting, invite.seconds_left counts down
 *   status "closed" + invite.status     -> "declined", "expired" or "cancelled"
 */
(function () {
  "use strict";

  var root = document.getElementById("inviteLobby");
  if (!root) return;

  var CODE = root.dataset.code;
  var DUEL = root.dataset.duel;
  var NAME = root.dataset.name;

  var title = document.getElementById("statusText");
  var left = document.getElementById("inviteLeft");
  var intro = document.getElementById("inviteIntro");
  var dots = document.getElementById("lobbyDots");
  var cancel = document.getElementById("lobbyCancel");
  var timerLine = document.getElementById("inviteTimer");
  var result = document.getElementById("inviteResult");
  var actions = document.getElementById("inviteActions");

  var endsAt = null;
  var finished = false;
  var timer = null;

  function showLeft() {
    if (endsAt === null || !left) return;
    left.textContent = Math.max(0, Math.ceil((endsAt - performance.now()) / 1000)) + "s";
  }

  function close(kind) {
    if (finished) return;
    finished = true;
    clearInterval(timer);
    var heading, text;
    if (kind === "declined") {
      heading = NAME + " declined";
      text = "They are not up for a duel right now. You can send another invite from their profile.";
    } else if (kind === "expired") {
      heading = NAME + " didn't answer";
      text = "The invite ran out of time. They may be offline or on another page.";
    } else {
      heading = "Invite cancelled";
      text = "This invite is no longer active.";
    }
    title.textContent = heading;
    result.textContent = text;
    result.hidden = false;
    [intro, dots, cancel, timerLine].forEach(function (e) { if (e) e.hidden = true; });
    actions.hidden = false;
  }

  function handle(d) {
    if (finished || !d) return;
    if (d.status === "playing") {
      finished = true;
      clearInterval(timer);
      title.textContent = NAME + " accepted";
      window.location.replace(DUEL);
      return;
    }
    if (d.status === "closed") { close((d.invite && d.invite.status) || "cancelled"); return; }
    if (d.invite && d.invite.status === "pending") {
      endsAt = performance.now() + d.invite.seconds_left * 1000;
      showLeft();
    }
  }

  var socket = io({ withCredentials: true });
  document.addEventListener("visibilitychange", function () { if (socket.connected) socket.emit("visibility", { visible: !document.hidden }); });
  socket.on("connect", function () { socket.emit("join_lobby", { code: CODE, visible: !document.hidden }); });
  socket.on("lobby", handle);
  socket.on("lobby_closed", function () { close("cancelled"); });
  socket.on("force_logout", function () { window.location.href = "/login"; });

  timer = setInterval(showLeft, 500);
})();
