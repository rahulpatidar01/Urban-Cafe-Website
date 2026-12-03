(function () {
  const U = UC, A = U.admin, u = A.user(), c = A.init("payments.html", "Payments & bills", ["admin", "counter"]); if (!c) return; let pays = [], bills = [];
  async function load() { try { [pays, bills] = await Promise.all([A.api("/api/admin/payments"), A.api("/api/admin/bills")]); draw(); } catch (e) { A.err(e); } }
  function draw() {
    const pend = bills.filter((b) => b.status === "CASH_PENDING");
    c.innerHTML = `<div class="box"><h3>💵 Cash waiting for confirmation (${pend.length})</h3>${pend.length ? pend.map((b) => `<div class="otk"><header><div><b>Table ${U.esc(b.table_number)}</b> · ${U.esc(b.bill_number)}</div><b>${U.money(b.total_amount)}</b></header>
        <div class="actions"><button class="btn btn-sm btn-ok" data-c="${b.id}" data-a="${b.total_amount}">Cash received – confirm</button><button class="btn btn-sm btn-outline" data-v="${b.id}">View bill</button></div></div>`).join("") : '<div class="empty">No pending cash payments.</div>'}</div>
      <div class="box"><h3>Bills</h3>${A.table([["Bill", (b) => `<b>${U.esc(b.bill_number)}</b>`], ["Table", (b) => U.esc(b.table_number)], ["Total", (b) => U.money(b.total_amount)], ["Discount", (b) => U.money(b.discount_amount)], ["Paid", (b) => (b.status === "PAID" ? U.money(b.payable_amount) : "—")], ["Method", (b) => b.payment_method || "—"], ["Status", (b) => A.badge(b.status)], ["Created", (b) => U.dt(b.created_at)], ["", (b) => `<button class="btn btn-sm btn-outline" data-v="${b.id}">View</button>`]], bills)}</div>
      <div class="box"><h3>Payment attempts</h3>${A.table([["#", (p) => p.id], ["Bill", (p) => U.esc(p.bill_number) + " · T" + U.esc(p.table_number)], ["Method", (p) => p.method], ["Amount", (p) => U.money(p.amount)], ["Status", (p) => A.badge(p.status)], ["Gateway ref", (p) => U.esc(p.razorpay_payment_id || p.razorpay_order_id || "—")], ["Note", (p) => U.esc(p.failure_reason || p.confirmed_by_name || "")], ["Time", (p) => U.dt(p.updated_at)]], pays)}</div>`;
    U.$$("[data-c]", c).forEach((b) => (b.onclick = async () => { if (!confirm("Confirm that you have received " + U.money(b.dataset.a) + " in cash?")) return; try { await A.api("/api/payments/cash/confirm", { method: "POST", body: { bill_id: +b.dataset.c } }); U.toast("Payment confirmed – receipt generated, table closed", "ok"); load(); } catch (e) { A.err(e); } }));
    U.$$("[data-v]", c).forEach((b) => (b.onclick = () => view(b.dataset.v)));
  }
  async function view(id) {
    try {
      const b = await A.api("/api/admin/bills/" + id), cf = b.cafe || {};
      A.modal(`<div id="inv"><h2 style="text-align:center">${U.esc(cf.cafe_name || "Urban Café")}</h2><p style="text-align:center;font-size:.85rem">Bill ${U.esc(b.bill_number)} · Table ${U.esc(b.table_number)} · ${A.badge(b.status)}</p>
        ${A.table([["Item", (i) => `${U.esc(i.product_name)}${i.variant_name ? " (" + U.esc(i.variant_name) + ")" : ""}<br><small>Order #${i.order_number}</small>`], ["Qty", (i) => i.quantity], ["Amount", (i) => U.money(i.line_total)]], b.items)}
        <div style="text-align:right;margin-top:10px">Subtotal ${U.money(b.subtotal)}<br>${U.esc(b.tax_name)} ${b.tax_percent}% ${U.money(b.tax_amount)}<br>Total ${U.money(b.total_amount)}<br>${b.discount_amount > 0 ? "Discount − " + U.money(b.discount_amount) + "<br>" : ""}<b>${b.status === "PAID" ? "Paid" : "Payable"}: ${U.money(b.discount_amount > 0 || b.status === "PAID" ? b.payable_amount : b.total_amount)}</b></div></div>
        <div class="actions no-print" style="margin-top:12px;justify-content:center"><button class="btn btn-sm" onclick="window.print()">🖨 Print</button></div>`);
    } catch (e) { A.err(e); }
  }
  load(); const r = A.debounce(load, 500); ["bill_generated", "payment_received", "payment_pending", "payment_failed"].forEach((e) => U.on("rt:" + e, r));
})();
