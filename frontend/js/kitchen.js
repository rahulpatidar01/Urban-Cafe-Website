
/* Kitchen display: its own login (kitchen staff or admin), live tickets, per-item status buttons. */
(function () {
  const U = UC, app = U.$("#app"); let orders = [], me = null;
  const NEXT = { NEW: ["ACCEPTED", "Accept"], ACCEPTED: ["PREPARING", "Start"], PREPARING: ["READY", "Ready"], READY: ["SERVED", "Served"] };
  function user() { const s = U.store.get("uc_staff", null); return s && s.exp > Date.now() && (s.role === "kitchen" || s.role === "admin") ? s : null; }
  function loginView() {
    app.innerHTML = `<div class="login-card"><h1>👨‍🍳 Kitchen login</h1><p class="sub">Urban Café · Kitchen display</p><form id="f"><div class="field"><label for="u">Username</label><input id="u" required autocomplete="username"></div><div class="field"><label for="p">Password</label><input id="p" type="password" required autocomplete="current-password"></div><button class="btn btn-block">Sign in</button><div id="out"></div></form><p style="margin-top:14px;font-size:.8rem">Admins can sign in from the <a href="../admin/login.html" style="color:var(--caramel-d);font-weight:600">admin login page</a>.</p></div>`;
    U.$("#f").onsubmit = async (e) => { e.preventDefault(); try { const r = await U.api("/api/staff/login", { method: "POST", body: { username: U.$("#u").value, password: U.$("#p").value } }); if (r.user.role !== "kitchen") throw new Error("This login is not a kitchen account"); U.store.set("uc_staff", { token: r.token, name: r.user.name, role: r.user.role, exp: Date.now() + 11 * 3600e3 }); start(); } catch (err) { U.$("#out").innerHTML = `<div class="banner err">${U.esc(err.message)}</div>`; } };
  }
  const col = (title, list) => `<section class="k-col"><h2><span>${title}</span><span>${list.length}</span></section>`;
  function ticket(o) {
    const age = Math.floor((Date.now() - new Date(o.created_at).getTime()) / 60000), isNew = o.status === "PLACED";
    return `<div class="k-ticket ${isNew ? "new" : ""}"><header><div><span class="big">#${o.order_number}</span> <b>Table ${U.esc(o.table_number)}</b><div class="age ${age >= 15 ? "late" : ""}">${U.time(o.created_at)} · ${age} min ago</div></div>
      <span>${isNew ? `<button class="btn btn-sm btn-ok" data-a="accept" data-id="${o.id}">Accept</button> <button class="btn btn-sm btn-bad" data-a="reject" data-id="${o.id}">Reject</button>` : ""}</span></header>
      ${o.notes ? `<div class="banner" style="margin:6px 0">📝 ${U.esc(o.notes)}</div>` : ""}
      ${o.items.filter((i) => i.status !== "CANCELLED").map((i) => `<div class="k-item"><div><span class="nm">${i.quantity}× ${U.esc(i.product_name)}${i.variant_name ? " – " + U.esc(i.variant_name) : ""}</span>${i.instructions ? `<small>⚠ ${U.esc(i.instructions)}</small>` : ""}</div>
        <div class="actions" style="align-items:center"><span class="badge b-${i.status}">${i.status}</span>${!isNew && NEXT[i.status] ? `<button class="btn btn-sm" data-i="${i.id}" data-s="${NEXT[i.status][0]}">${NEXT[i.status][1]}</button>` : ""}</div></div>`).join("")}</div>`;
  }
  function draw() {
    const inc = orders.filter((o) => ["PLACED", "ACCEPTED"].includes(o.status)), prep = orders.filter((o) => o.status === "PREPARING"), rdy = orders.filter((o) => o.status === "READY");
    const colHtml = (t, l) => `<section class="k-col"><h2><span>${t}</span><span>${l.length}</span></h2>${l.length ? l.map(ticket).join("") : '<div class="k-empty">—</div>'}</section>`;
    app.innerHTML = `<div class="k-top"><h1>👨‍🍳 Kitchen · ${U.esc(me.name)}</h1><div class="actions"><span id="conn" class="badge">live</span><button class="btn btn-sm btn-outline" style="color:#fff;border-color:#fff" id="out">Log out</button></div></div>
      <div class="k-board">${colHtml("New / Accepted", inc)}${colHtml("Preparing", prep)}${colHtml("Ready to serve", rdy)}</div>`;
    U.$("#out").onclick = () => { U.store.del("uc_staff"); location.reload(); };
    U.$$("[data-a]").forEach((b) => (b.onclick = async () => { let body; if (b.dataset.a === "reject") { const r = prompt("Reason for rejecting (customer will see this):"); if (!r) return; body = { reason: r }; } try { await U.api(`/api/admin/orders/${b.dataset.id}/${b.dataset.a}`, { method: "POST", body, staff: true }); load(); } catch (e) { U.toast(e.message, "err"); } }));
    U.$$("[data-i]").forEach((b) => (b.onclick = async () => { try { await U.api(`/api/admin/order-items/${b.dataset.i}/status`, { method: "PUT", body: { status: b.dataset.s }, staff: true }); load(); } catch (e) { U.toast(e.message, "err"); } }));
  }
  async function load() { try { orders = (await U.api("/api/admin/orders?active=1&limit=100", { staff: true })).reverse(); draw(); } catch (e) { if (e.status === 401) { U.store.del("uc_staff"); loginView(); } } }
  function start() {
    me = user(); if (!me) return loginView();
    load(); setInterval(load, 15000);
    if (typeof io !== "undefined") {
      const s = io(U.SOCKET_URL, { auth: { kind: "staff", token: me.token }, transports: ["websocket", "polling"] });
      ["new_order", "item_status_updated", "order_accepted"].forEach((e) => s.on(e, () => { if (e === "new_order") { U.toast("🔔 New order!"); try { const c = new AudioContext(), o = c.createOscillator(); o.connect(c.destination); o.frequency.value = 880; o.start(); setTimeout(() => o.stop(), 300); } catch (x) {} } load(); }));
      s.on("connect", load);
    }
  }
  start();
})();
