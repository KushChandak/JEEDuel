// JEE Duels: registers the service worker and offers "Install JEE Duels" at the right moments only.
// It never pops up by itself. It waits until the app calls  window.jdInstall.ready("<moment>")  and each
// moment is offered at most once:
//   "first-duel"  : set automatically after a player's very first finished duel (server cookie jd_first_duel)
//   "onboarding"  : call it when the first-time setup is finished:  window.jdInstall && jdInstall.ready("onboarding")
(function () {
  var SEEN = "jd-install-seen", PENDING = "jd-install-pending";
  var deferred = null, bar = null;

  function get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  function del(k) { try { localStorage.removeItem(k); } catch (e) {} }
  function seen() { try { return JSON.parse(get(SEEN) || "[]"); } catch (e) { return []; } }

  var standalone = (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) || navigator.standalone;
  var ua = navigator.userAgent;
  var iosSafari = /iPad|iPhone|iPod/.test(ua) && /Safari/.test(ua) && !/CriOS|FxiOS|EdgiOS/.test(ua);
  var busy = /^\/(duel|doubles|practice)\//.test(location.pathname);      // never interrupt a live duel or practice session

  window.jdInstall = {
    ready: function (moment) {
      if (standalone || seen().indexOf(moment) !== -1) return;            // already installed, or already offered for this moment
      set(PENDING, moment);
      tryShow();
    }
  };

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js").catch(function () {});
    });
  }
  if (standalone) return;

  // the server sets this cookie once, right after a player's first finished duel
  if (document.cookie.indexOf("jd_first_duel=1") !== -1) {
    document.cookie = "jd_first_duel=; Max-Age=0; path=/";
    window.jdInstall.ready("first-duel");
  }

  function hide() { if (bar) { bar.remove(); bar = null; } }

  function build(message, canInstall) {
    bar = document.createElement("div");
    bar.setAttribute("role", "dialog");
    bar.setAttribute("aria-label", "Install JEE Duels");
    bar.style.cssText =
      "position:fixed;left:12px;right:12px;bottom:calc(12px + env(safe-area-inset-bottom,0px));max-width:440px;margin:0 auto;" +
      "z-index:9999;display:flex;align-items:center;gap:12px;padding:12px 14px;border-radius:12px;" +
      "background:var(--surface,#171b22);color:var(--text,#f2f4f7);border:1px solid var(--border-strong,#3a4250);" +
      "box-shadow:0 8px 28px rgba(0,0,0,.4);font:500 15px/1.35 Inter,system-ui,sans-serif";
    var mark = document.createElement("span");
    mark.style.cssText = "flex:none;width:14px;height:14px;background:var(--brand,#ffb547)";
    var text = document.createElement("span");
    text.style.cssText = "flex:1;min-width:0";
    var strong = document.createElement("strong");
    strong.textContent = "Install JEE Duels";
    strong.style.cssText = "display:block;font-weight:700";
    var sub = document.createElement("span");
    sub.textContent = message;
    sub.style.cssText = "color:var(--muted,#9aa4b2);font-size:13px";
    text.appendChild(strong); text.appendChild(sub);
    bar.appendChild(mark); bar.appendChild(text);
    if (canInstall) {
      var btn = document.createElement("button");
      btn.type = "button"; btn.textContent = "Install";
      btn.style.cssText = "flex:none;border:0;border-radius:8px;padding:9px 16px;cursor:pointer;" +
        "background:var(--accent,#e9b44c);color:var(--bg,#0e1116);font:600 15px Inter,system-ui,sans-serif";
      btn.addEventListener("click", function () {
        if (!deferred) return;
        deferred.prompt();                                                // Chrome's own install dialog
        deferred.userChoice.then(function () { deferred = null; hide(); });
      });
      bar.appendChild(btn);
    }
    var later = document.createElement("button");
    later.type = "button"; later.textContent = "Not now";
    later.style.cssText = "flex:none;border:0;background:transparent;cursor:pointer;padding:9px 6px;" +
      "color:var(--muted,#9aa4b2);font:500 14px Inter,system-ui,sans-serif";
    later.addEventListener("click", hide);
    bar.appendChild(later);
    document.body.appendChild(bar);
  }

  // Shows the card only if a moment is waiting AND the browser is able to install. Using it up marks that moment as done.
  function tryShow() {
    var moment = get(PENDING);
    if (!moment || bar || busy || !document.body) return;
    if (deferred) {
      build("Keep your streak going. Open it from your home screen in one tap.", true);
    } else if (iosSafari) {
      build("Tap the Share button, then \u201cAdd to Home Screen\u201d.", false);
    } else {
      return;                       // Chrome has not said it can install yet: keep waiting, nothing is lost
    }
    var list = seen(); list.push(moment); set(SEEN, JSON.stringify(list));
    del(PENDING);
  }

  // Chrome, Edge, Samsung Internet and other Chromium browsers fire this on each page once the site is installable.
  window.addEventListener("beforeinstallprompt", function (e) {
    e.preventDefault();             // hold the event; we only fire Chrome's dialog from our own Install button
    deferred = e;
    tryShow();
  });
  window.addEventListener("appinstalled", function () { deferred = null; del(PENDING); hide(); });
  window.addEventListener("load", function () { setTimeout(tryShow, 1500); });
})();
