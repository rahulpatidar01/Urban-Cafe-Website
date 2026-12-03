(function () {
  const U = UC, A = U.admin, c = A.init("dashboard.html", "Dashboard", ["admin"]); if (!c) return;
  const defs = [["today_orders", "Today's orders"], ["today_revenue", "Today's revenue", 1], ["total_products", "Total products"], ["active_tables", "Active tables"], ["occupied_tables", "Occupied tables"],
    ["pending_orders", "Pending orders"], ["preparing_orders", "Preparing orders"], ["ready_orders", "Ready orders"], ["completed_orders", "Completed today"], ["pending_cash", "Pending cash payments"], ["online_payments_today", "Online payments today"]];
  async function load() {
    try {
      const d = await A.api("/api/admin/dashboard");
      c.innerHTML = `<div class="stats">${defs.map((x) => `<div class="stat"><small>${x[1]}</small><b>${x[2] ? U.money(d[x[0]]) : d[x[0]]}</b></div>`).join("")}</div>
        <div class="box"><h3>Quick links</h3><div class="actions"><a class="btn btn-sm" href="orders.html">Live orders</a><a class="btn btn-sm" href="tables.html">Tables & QR</a><a class="btn btn-sm" href="payments.html">Cash confirmations</a><a class="btn btn-sm btn-dark" href="../kitchen/kitchen.html">Kitchen display</a></div></div>`;
    } catch (e) { A.err(e); }
  }
  load(); const r = A.debounce(load, 800);
  ["new_order", "item_status_updated", "bill_generated", "payment_received", "payment_pending"].forEach((e) => U.on("rt:" + e, r)); setInterval(load, 30000);
})();
