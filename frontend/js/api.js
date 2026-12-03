/* Urban Café – shared helpers (API client, session, cart, UI utilities). */
(function () {
  const U = (window.UC = window.UC || {});
  const CFG = window.UC_CONFIG || {};
  U.API = (CFG.API_BASE || "").replace(/\/$/, "");
  U.SOCKET_URL = (CFG.SOCKET_URL || CFG.API_BASE || "").replace(/\/$/, "") || window.location.origin;

  /* ---------- tiny utils ---------- */
  U.esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  U.money = (n) => "₹" + Number(n || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  U.dt = (iso) => (iso ? new Date(iso).toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) : "");
  U.time = (iso) => (iso ? new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : "");
  U.$ = (s, r) => (r || document).querySelector(s);
  U.$$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  U.safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "");
  U.store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} },
    del(k) { try { localStorage.removeItem(k); } catch (e) {} },
  };

  /* ---------- tiny event bus ---------- */
  const handlers = {};
  U.on = (ev, fn) => ((handlers[ev] = handlers[ev] || []).push(fn));
  U.emit = (ev, data) => (handlers[ev] || []).forEach((f) => { try { f(data); } catch (e) { console.error(e); } });

  /* ---------- toast ---------- */
  U.toast = (msg, type) => {
    let box = document.querySelector(".toasts");
    if (!box) { box = document.createElement("div"); box.className = "toasts"; document.body.appendChild(box); }
    const t = document.createElement("div");
    t.className = "toast " + (type || ""); t.textContent = msg; box.appendChild(t);
    setTimeout(() => t.remove(), 4500);
  };

  /* ---------- API ---------- */
  U.getSession = () => U.store.get("uc_session", null);
  U.setSession = (s) => U.store.set("uc_session", s);
  U.clearSession = () => { U.store.del("uc_session"); U.store.del("uc_cart"); };
  U.staffToken = () => { const s = U.store.get("uc_staff", null); return s && s.exp > Date.now() ? s.token : null; };

  U.api = async (path, opt = {}) => {
    const headers = { Accept: "application/json" };
    let body;
    if (opt.form) body = opt.form;
    else if (opt.body !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(opt.body); }
    if (opt.staff) { const t = U.staffToken(); if (t) headers.Authorization = "Bearer " + t; }
    else { const s = U.getSession(); if (s && s.access_token) headers["X-Session-Token"] = s.access_token; }
    let res;
    try { res = await fetch(U.API + path, { method: opt.method || "GET", headers, body }); }
    catch (e) { const err = new Error("Network error – please check your connection."); err.network = true; throw err; }
    if (opt.raw) return res;
    let data = null;
    try { data = await res.json(); } catch (e) {}
    if (!res.ok || (data && data.success === false)) {
      const err = new Error((data && data.error) || "Request failed (" + res.status + ")");
      err.status = res.status; err.code = data && data.code;
      throw err;
    }
    return data ? data.data : null;
  };

  /* ---------- cart (display only – the server re-prices every order) ---------- */
  const CK = "uc_cart";
  const cartRead = () => U.store.get(CK, []);
  U.cart = {
    items: cartRead,
    count: () => cartRead().reduce((a, i) => a + i.qty, 0),
    subtotal: () => cartRead().reduce((a, i) => a + i.qty * i.unit_price, 0),
    add(it) {
      const c = cartRead(); const key = it.product_id + "|" + (it.variant_id || 0) + "|" + (it.instructions || "");
      const f = c.find((x) => x.key === key);
      if (f) f.qty = Math.min(20, f.qty + it.qty); else c.push({ ...it, key });
      U.store.set(CK, c); U.emit("cart");
    },
    setQty(key, q) {
      let c = cartRead(); c = q <= 0 ? c.filter((x) => x.key !== key) : c.map((x) => (x.key === key ? { ...x, qty: Math.min(20, q) } : x));
      U.store.set(CK, c); U.emit("cart");
    },
    note(key, text) { U.store.set(CK, cartRead().map((x) => (x.key === key ? { ...x, instructions: text.slice(0, 300) } : x))); },
    clear() { U.store.del(CK); U.emit("cart"); },
  };

  /* ---------- table / session ---------- */
  U.initTable = async () => {
    const params = new URLSearchParams(location.search);
    const tok = params.get("table");
    if (tok) {
      try {
        const r = await U.api("/api/sessions/join", { method: "POST", body: { table_token: tok } });
        const old = U.getSession();
        if (!old || old.session_id !== r.session_id) U.store.del(CK);
        U.setSession({
          session_id: r.session_id, table_number: r.table.number, table_label: r.table.label, table_token: tok,
          access_token: r.access_token || (old && old.session_id === r.session_id ? old.access_token : null),
        });
        params.delete("table");
        history.replaceState(null, "", location.pathname + (params.toString() ? "?" + params : "") + location.hash);
      } catch (e) {
        U.invalidQr = e.message; U.clearSession(); return null;
      }
    }
    const s = U.getSession();
    if (!s) return null;
    try {
      const st = await U.api("/api/sessions/" + s.session_id + "/status");
      U.sessionStatus = st;
      if (st.status === "CLOSED" && !/(bill|payment|order-tracking)/.test(location.pathname)) { U.clearSession(); return null; }
      return s;
    } catch (e) {
      if (e.status === 401 || e.status === 403 || e.status === 404) {
        // token no longer valid; try to re-join with the table token we remember
        if (s.table_token) { try { location.replace(location.pathname + "?table=" + encodeURIComponent(s.table_token)); } catch (x) {} }
        U.clearSession(); return null;
      }
      return s;
    }
  };

  /* ---------- header ---------- */
  U.renderHeader = (active) => {
    const host = document.getElementById("app-header"); if (!host) return;
    const s = U.getSession();
    const link = (href, label, key) => `<a href="${href}" ${active === key ? 'style="color:var(--caramel-d);font-weight:600"' : ""}>${label}</a>`;
    host.innerHTML = `<nav class="nav"><div class="container">
      <a class="logo" href="index.html">☕ Urban Café</a>
      <div class="nav-tools">
        ${s ? `<span class="table-badge">Table ${U.esc(s.table_number)}</span>` : ""}
        <a class="icon-btn" href="order-tracking.html" title="Track orders" aria-label="Track orders">🧾</a>
        <a class="icon-btn" href="cart.html" title="Cart" aria-label="Cart">🛒<span class="dot" id="cart-dot" style="display:none">0</span></a>
        <button class="icon-btn" id="bell-btn" title="Notifications" aria-label="Notifications">🔔<span class="dot" id="bell-dot" style="display:none">0</span></button>
      </div></div></nav>`;
    const upd = () => { const n = U.cart.count(); const d = U.$("#cart-dot"); if (d) { d.textContent = n; d.style.display = n ? "" : "none"; } };
    upd(); U.on("cart", upd);
  };

  U.countdownText = (ms) => { if (ms < 0) ms = 0; const s = Math.ceil(ms / 1000); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); };
  U.serverOffset = 0; // ms difference between server and browser clock
  U.syncClock = (iso) => { if (iso) U.serverOffset = new Date(iso).getTime() - Date.now(); };
  U.nowServer = () => Date.now() + U.serverOffset;
})();

/* Broken image fallback: hide the broken icon and let the gradient placeholder show. */
document.addEventListener("error", function (e) { var t = e.target; if (t && t.tagName === "IMG") { t.style.opacity = "0"; t.removeAttribute("alt"); } }, true);
