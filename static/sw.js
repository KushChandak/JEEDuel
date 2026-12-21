// JEE Duels service worker. It exists so Chrome treats the site as an installable app.
// It deliberately caches NOTHING: duels, sockets, logins and scores always come live from the server,
// so nobody can ever be shown a stale page. The only thing it adds is a friendly page when the phone is offline.
self.addEventListener("install", function () { self.skipWaiting(); });
self.addEventListener("activate", function (event) { event.waitUntil(self.clients.claim()); });

var OFFLINE_HTML =
  '<!doctype html><html lang="en"><head><meta charset="utf-8">' +
  '<meta name="viewport" content="width=device-width, initial-scale=1"><title>Offline | JEE Duels</title>' +
  '<style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#0e1116;' +
  'color:#f2f4f7;font-family:Inter,system-ui,sans-serif;text-align:center;padding:24px}' +
  'h1{font-size:28px;margin:0 0 8px}p{color:#9aa4b2;margin:0 0 24px}' +
  'button{background:#e9b44c;color:#0e1116;border:0;border-radius:8px;padding:12px 24px;font:600 18px Inter,system-ui,sans-serif}' +
  '</style></head><body><div><h1>You are offline</h1><p>Duels need an internet connection. Check your network and try again.</p>' +
  '<button onclick="location.reload()">Try again</button></div></body></html>';

self.addEventListener("fetch", function (event) {
  var req = event.request;
  if (req.mode !== "navigate") return;            // images, scripts, API calls and sockets are never touched
  event.respondWith(
    fetch(req).catch(function () {
      return new Response(OFFLINE_HTML, { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } });
    })
  );
});
