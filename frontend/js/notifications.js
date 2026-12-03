/* Notification centre: history from the DB + live Socket.IO pushes + optional browser notifications. */
(function () {
  const U = window.UC;
  let list = [];
  const drawerHtml = `<aside class="drawer" id="notif-drawer" aria-label="Notifications"><header><h3>Notifications</h3><button class="icon-btn" id="notif-close" aria-label="Close">✕</button></header>
    <div style="padding:10px 16px;border-bottom:1px solid var(--line)" id="notif-perm"></div><div class="list" id="notif-list"></div></aside>`;

  function render() {
    const box = U.$("#notif-list"); if (!box) return;
    box.innerHTML = list.length ? list.map((n) => `<div class="notif ${n.is_read ? "" : "unread"}"><b>${U.esc(n.title)}</b>${U.esc(n.message)}<br><small>${U.dt(n.created_at)}</small></div>`).join("")
      : '<div class="empty">No notifications yet.</div>';
    const unread = list.filter((n) => !n.is_read).length; const d = U.$("#bell-dot");
    if (d) { d.textContent = unread; d.style.display = unread ? "" : "none"; }
  }
  function perm() {
    const el = U.$("#notif-perm"); if (!el) return;
    if (!("Notification" in window)) { el.innerHTML = '<small>Browser notifications are not supported on this device.</small>'; return; }
    if (Notification.permission === "default") { el.innerHTML = '<button class="btn btn-sm" id="enable-notif">Enable browser notifications</button>'; U.$("#enable-notif").onclick = async () => { await Notification.requestPermission(); perm(); }; }
    else el.innerHTML = `<small>Browser notifications: <b>${Notification.permission === "granted" ? "on" : "blocked in browser settings"}</b></small>`;
  }
  async function load() {
    try { const r = await U.api("/api/customer/notifications"); list = r.notifications; render(); } catch (e) { /* no session yet */ }
  }
  U.initNotifications = async () => {
    if (!U.getSession()) return;
    document.body.insertAdjacentHTML("beforeend", drawerHtml);
    U.$("#bell-btn").onclick = async () => {
      U.$("#notif-drawer").classList.add("open"); perm();
      if (list.some((n) => !n.is_read)) { try { await U.api("/api/customer/notifications/read", { method: "POST", body: {} }); list.forEach((n) => (n.is_read = 1)); render(); } catch (e) {} }
    };
    U.$("#notif-close").onclick = () => U.$("#notif-drawer").classList.remove("open");
    await load();
    U.on("rt:notification_created", (n) => {
      if (list.some((x) => x.id === n.id)) return;
      list.unshift({ ...n, is_read: 0 }); render(); U.toast(n.title + ": " + n.message);
      if ("Notification" in window && Notification.permission === "granted") { try { new Notification("Urban Café – " + n.title, { body: n.message, icon: "assets/icons/icon.svg" }); } catch (e) {} }
      if (navigator.vibrate) navigator.vibrate(120);
    });
    U.on("rt:connected", load); // after reconnect, pull anything we missed
  };
})();
