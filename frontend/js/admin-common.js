/* Shared admin / staff shell: auth guard, sidebar, realtime connection, helpers. */
(function () {
  const U = window.UC, A = (U.admin = {});
  const NAV = [
    ["dashboard.html", "📊", "Dashboard", ["admin"]], ["orders.html", "🧾", "Orders", ["admin", "kitchen", "counter"]],
    ["tables.html", "🪑", "Tables & QR", ["admin", "counter"]], ["payments.html", "💳", "Payments & Bills", ["admin", "counter"]],
    ["products.html", "🍔", "Products", ["admin"]], ["categories.html", "🗂", "Categories", ["admin"]], ["offers.html", "🏷", "Offers", ["admin"]],
    ["reports.html", "📈", "Reports", ["admin"]], ["settings.html", "⚙️", "Settings & Staff", ["admin"]], ["../kitchen/kitchen.html", "👨‍🍳", "Kitchen display", ["admin", "kitchen"]],
  ];
  A.user = () => U.store.get("uc_staff", null);
  A.logout = async () => { try { await U.api("/api/admin/logout", { method: "POST", staff: true }); } catch (e) {} U.store.del("uc_staff"); location.href = "login.html"; };

  A.init = (page, title, roles) => {
    const u = A.user();
    if (!u || u.exp < Date.now() || (roles && !roles.includes(u.role))) {
      if (u && u.exp >= Date.now()) { location.href = u.role === "admin" ? "dashboard.html" : "orders.html"; return null; }
      location.href = "login.html"; return null;
    }
    document.body.classList.add("admin");
    const links = NAV.filter((n) => n[3].includes(u.role)).map((n) => `<a href="${n[0]}" class="${n[0] === page ? "active" : ""}"><span>${n[1]}</span>${n[2]}</a>`).join("");
    document.body.innerHTML = `<div class="shell"><aside class="side" id="side"><a class="logo" href="../index.html" target="_blank">☕ Urban Café</a>${links}
      <div class="who">Signed in as<br><b>${U.esc(u.name)}</b> (${U.esc(u.role)})<br><button class="btn btn-sm btn-outline" style="margin-top:8px;color:#fff;border-color:#fff" id="lo">Log out</button></div></aside>
      <main class="main"><div class="topbar"><div style="display:flex;gap:10px;align-items:center"><button class="icon-btn menu-toggle" id="mt" aria-label="Menu">☰</button><h1>${U.esc(title)}</h1></div><div id="top-actions"></div></div><div id="content"></div></main></div><div class="overlay" id="ov"><div class="modal" id="modal"></div></div>`;
    U.$("#lo").onclick = A.logout; U.$("#mt").onclick = () => U.$("#side").classList.toggle("open");
    U.$("#ov").onclick = (e) => { if (e.target.id === "ov") A.closeModal(); };
    A.connect(u); return U.$("#content");
  };
  A.modal = (html) => { U.$("#modal").innerHTML = '<button class="close" onclick="UC.admin.closeModal()" aria-label="Close">×</button>' + html; U.$("#ov").classList.add("open"); };
  A.closeModal = () => U.$("#ov").classList.remove("open");
  A.err = (e) => { if (e.status === 401) { U.store.del("uc_staff"); location.href = "login.html"; } else U.toast(e.message, "err"); };
  A.api = (p, o = {}) => U.api(p, { ...o, staff: true });
  A.beep = () => { try { const c = new (window.AudioContext || window.webkitAudioContext)(), o = c.createOscillator(), g = c.createGain(); o.connect(g); g.connect(c.destination); o.frequency.value = 880; g.gain.value = 0.08; o.start(); setTimeout(() => { o.stop(); c.close(); }, 250); } catch (e) {} };
  A.connect = (u) => {
    if (typeof io === "undefined") return;
    const s = io(U.SOCKET_URL, { auth: { kind: "staff", token: u.token }, transports: ["websocket", "polling"] });
    ["new_order", "item_status_updated", "order_accepted", "bill_generated", "payment_received", "payment_failed", "payment_pending", "session_closed", "notification_created"].forEach((ev) => s.on(ev, (d) => {
      U.emit("rt:" + ev, d);
      if (ev === "notification_created" && d.type !== "item_ready") { A.beep(); U.toast(d.title + " – " + d.message); if ("Notification" in window && Notification.permission === "granted") try { new Notification(d.title, { body: d.message }); } catch (e) {} }
    }));
    s.on("connect", () => U.emit("rt:connected")); A.socket = s;
    if ("Notification" in window && Notification.permission === "default") Notification.requestPermission();
  };
  A.debounce = (fn, ms = 400) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
  A.badge = (s) => `<span class="badge b-${U.esc(s)}">${U.esc(String(s).replace("_", " "))}</span>`;
  A.table = (cols, rows, empty) => rows.length ? `<div class="tbl-wrap"><table class="t"><thead><tr>${cols.map((c) => `<th>${c[0]}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${cols.map((c) => `<td>${c[1](r)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>` : `<div class="empty">${empty || "Nothing here yet."}</div>`;
  A.ago = (iso) => { const m = Math.floor((Date.now() - new Date(iso).getTime()) / 60000); return m < 1 ? "just now" : m + " min ago"; };
})();
