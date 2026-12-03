/* Live order tracking: orders, item-level status, timeline, billing countdown. */
(function () {
  const U = window.UC;
  let st = null, orders = [], timer = null, loading = false;
  const STAGES = ["Order received", "Accepted", "Preparing", "Ready", "Served", "Final bill", "Payment", "Session closed"];
  const RANK = { PLACED: 0, ACCEPTED: 1, PREPARING: 2, READY: 3, SERVED: 4 };

  function stage() {
    if (!st) return 0;
    if (st.status === "CLOSED") return 7;
    if (st.status === "BILLED") return st.bill && st.bill.status === "CASH_PENDING" ? 6 : 5;
    const live = orders.filter((o) => RANK[o.status] !== undefined);
    return live.length ? Math.min(...live.map((o) => RANK[o.status])) : 0;
  }
  function render() {
    const root = U.$("#root"), s = U.getSession(); if (!s || !st) return;
    const cur = stage(), placed = new URLSearchParams(location.search).get("placed");
    let html = `<h1 style="color:var(--brown)">Track your orders</h1>
      <p style="color:var(--muted)">Table <b>${U.esc(st.table_number)}</b> · Session <span class="badge b-${st.status}">${st.status}</span></p>`;
    if (placed) html += `<div class="banner ok">🎉 Your order has been successfully placed! Order ID: <b>#${U.esc(placed)}</b></div>`;
    html += `<div class="panel" style="margin:14px 0"><div class="stage">${STAGES.map((n, i) => `<div class="st ${i < cur ? "done" : i === cur ? "cur" : ""}">${n}</div>`).join("")}</div>`;
    if (st.status === "ACTIVE" && st.billing_due_at) html += `<div style="text-align:center"><div style="color:var(--muted);font-size:.9rem">Everything is served. Your final bill will be generated in</div><div class="countdown" id="cd">--:--</div><div style="font-size:.85rem;color:var(--muted)">Want something more? Order now and the timer resets.</div></div>`;
    if (st.status === "BILLED") html += `<div style="text-align:center"><b>Your final bill is ready.</b><br><a class="btn" style="margin-top:8px" href="${st.bill && st.bill.status === "CASH_PENDING" ? "bill.html" : "payment.html"}">${st.bill && st.bill.status === "CASH_PENDING" ? "View bill (cash pending)" : "View bill & pay"}</a><div style="font-size:.85rem;color:var(--muted);margin-top:8px">Want something more? Order now - it will be added to this same bill.</div></div>`;
    if (st.status === "CLOSED") html += `<div style="text-align:center"><b>Payment complete. Thank you for visiting Urban Café! ☕</b><br><a class="btn btn-outline" style="margin-top:8px" href="bill.html">View receipt</a></div>`;
    html += `</div>`;
    html += orders.length ? orders.map((o) => `<div class="order-box"><header><b>Order #${o.order_number}</b><span><span class="badge b-${o.status}">${o.status}</span> <small style="color:var(--muted)">${U.time(o.created_at)}</small></span></header>
      ${o.status_reason ? `<div class="banner err" style="margin:6px 0">Reason: ${U.esc(o.status_reason)}</div>` : ""}
      ${o.items.map((i) => `<div class="it"><span>${i.quantity}× ${U.esc(i.product_name)}${i.variant_name ? " (" + U.esc(i.variant_name) + ")" : ""}${i.instructions ? `<br><small style="color:var(--muted)">📝 ${U.esc(i.instructions)}</small>` : ""}</span><span class="badge b-${i.status}">${i.status}</span></div>`).join("")}
      <div style="text-align:right;color:var(--muted);font-size:.85rem">Subtotal ${U.money(o.subtotal)}</div></div>`).join("") : '<div class="empty">No orders yet. <a href="menu.html"><b>Browse menu</b></a></div>';
    html += `<div style="display:flex;gap:10px;margin-top:16px;flex-wrap:wrap">${st.status === "ACTIVE" || st.status === "BILLED" ? '<a class="btn" href="menu.html">+ Order more</a>' : ""}<a class="btn btn-outline" href="bill.html">Bill</a></div>`;
    root.innerHTML = html; tick();
  }
  function tick() {
    clearInterval(timer);
    const el = U.$("#cd"); if (!el || !st.billing_due_at) return;
    const upd = () => { const left = new Date(st.billing_due_at).getTime() - U.nowServer(); el.textContent = U.countdownText(left); if (left <= -1500) { clearInterval(timer); load(); } };
    upd(); timer = setInterval(upd, 1000);
  }
  async function load() {
    if (loading) return; loading = true; const s = U.getSession();
    try {
      [st, orders] = await Promise.all([U.api("/api/sessions/" + s.session_id + "/status"), U.api("/api/sessions/" + s.session_id + "/orders")]);
      U.syncClock(st.server_time); render();
    } catch (e) { if (e.status === 401) { U.clearSession(); location.href = "menu.html"; } } finally { loading = false; }
  }
  U.initTracking = async () => {
    const s = await U.initTable(); U.renderHeader("track");
    if (!s) { U.$("#root").innerHTML = '<div class="banner err">No active table session. Please scan the QR code on your table.</div>'; return; }
    await load(); U.connectSocket(); U.initNotifications();
    ["item_status_updated", "order_updated", "order_accepted", "bill_generated", "payment_received", "payment_failed", "session_closed", "session_reopened", "connected"]
      .forEach((e) => U.on("rt:" + e, () => load()));
    setInterval(load, 8000); // safety net if the socket is blocked
  };
})();
