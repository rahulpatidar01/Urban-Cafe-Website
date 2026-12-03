(function () {
  const U = UC, A = U.admin, c = A.init("reports.html", "Reports", ["admin"]); if (!c) return;
  const today = new Date().toISOString().slice(0, 10), start = new Date(Date.now() - 29 * 864e5).toISOString().slice(0, 10);
  let f = { from: start, to: today, group: "day" };
  function qs() { return "from=" + f.from + "&to=" + f.to + "&group=" + f.group; }
  async function load() {
    try {
      const r = await A.api("/api/admin/reports?" + qs()), s = r.summary, max = Math.max(1, ...r.series.map((x) => x.sales));
      c.innerHTML = `<div class="toolbar"><input type="date" class="input" id="from" value="${f.from}"><input type="date" class="input" id="to" value="${f.to}"><select class="input" id="g"><option value="day">Daily</option><option value="week">Weekly</option><option value="month">Monthly</option></select><button class="btn btn-sm" id="go">Apply</button><button class="btn btn-sm btn-outline" id="csv">⬇ Export CSV</button></div>
        <div class="stats">${[["Total sales", U.money(s.total_sales)], ["Total orders", s.total_orders], ["Paid bills", s.paid_bills], ["Online revenue", U.money(s.online_revenue)], ["Cash revenue", U.money(s.cash_revenue)], ["Discounts given", U.money(s.discounts_given)], ["Tax collected", U.money(s.tax_collected)]].map((x) => `<div class="stat"><small>${x[0]}</small><b>${x[1]}</b></div>`).join("")}</div>
        <div class="box"><h3>Sales (${f.group})</h3>${r.series.length ? `<div class="bars" style="padding-bottom:26px">${r.series.map((x) => `<div class="bar" title="${x.period}: ${U.money(x.sales)}" style="height:${Math.max(3, (x.sales / max) * 100)}%"><span>${U.esc(x.period.slice(5) || x.period)}</span></div>`).join("")}</div>` : '<div class="empty">No paid bills in this range.</div>'}</div>
        <div class="form-grid"><div class="box"><h3>Best-selling products</h3>${A.table([["Product", (x) => U.esc(x.name)], ["Qty", (x) => x.qty], ["Revenue", (x) => U.money(x.revenue)]], r.best_sellers)}</div>
        <div class="box"><h3>Category-wise sales</h3>${A.table([["Category", (x) => U.esc(x.category)], ["Qty", (x) => x.qty], ["Revenue", (x) => U.money(x.revenue)]], r.category_sales)}</div></div>`;
      U.$("#g").value = f.group;
      U.$("#go").onclick = () => { f = { from: U.$("#from").value, to: U.$("#to").value, group: U.$("#g").value }; load(); };
      U.$("#csv").onclick = async () => {
        try { const res = await U.api("/api/admin/reports?" + qs() + "&format=csv", { staff: true, raw: true }); if (!res.ok) throw new Error("Export failed"); const a = document.createElement("a"); a.href = URL.createObjectURL(await res.blob()); a.download = `urban-cafe-sales-${f.from}-${f.to}.csv`; a.click(); } catch (e) { A.err(e); }
      };
    } catch (e) { A.err(e); }
  }
  load();
})();
