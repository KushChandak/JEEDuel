// Waiting screen: the server pushes the lobby state over the socket. When an opponent takes
// the guest seat it sends "playing" and this page moves to the duel.
const statusText = document.getElementById("statusText");

const socket = io({ withCredentials: true });
document.addEventListener("visibilitychange", function () { if (socket.connected) socket.emit("visibility", { visible: !document.hidden }); });

socket.on("connect", () => {
  socket.emit("join_lobby", { code: CODE, visible: !document.hidden });
});

socket.on("lobby", (data) => {
  if (!data) return;
  if (data.status === "playing") {
    statusText.textContent = "Opponent found!";
    window.location.replace("/duel/" + CODE);
  } else if (data.status === "finished") {
    window.location.replace("/result/" + CODE);
  } else if (data.status === "closed") {
    window.location.href = "/home";                 // the lobby or invite is gone
  }
});

socket.on("lobby_closed", () => { window.location.href = "/home"; });
socket.on("force_logout", () => { window.location.href = "/login"; });
