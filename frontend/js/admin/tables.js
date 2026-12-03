(function () {
  const U = UC, A = U.admin, u = A.user(), isAdmin = u && u.role === "admin", c = A.init("tables.html", "Tables & QR codes", ["admin", "counter"]); if (!c) return;
  let rows = [];
  async function load() { try { rows = await A.api("/api/admin/tables"); draw(); } catch (e) { A.err(e); } }
  function draw() {
    U.$("#top-actions").innerHTML = isAdmin ? '<button class="btn btn-sm" id="add">+ Add table</button> <button class="btn btn-sm btn-outline" id="print-all">🖨 Print all QR</button>' : "";
    if (isAdmin) { U.$("#add").onclick = () => form(); U.$("#print-all").onclick = printAll; }
    const occ = rows.filter((r) => r.occupied).length;
    c.innerHTML = `<p style="margin-bottom:12px">Occupied: <b>${occ}</b> · Available: <b>${rows.filter((r) => r.is_active && !r.occupied).length}</b> · Total: ${rows.length}</p>
      <div class="stats" style="grid-template-columns:repeat(auto-fill,minmax(250px,1fr))">${rows.map((r) => `<div class="stat" style="${r.is_active ? "" : "opacity:.55"}">
        <div style="display:flex;justify-content:space-between"><b>Table ${U.esc(r.table_number)}</b>${r.is_active ? (r.occupied ? A.badge(r.session.session_status) : A.badge("CLOSED").replace("CLOSED", "FREE")) : '<span class="badge">INACTIVE</span>'}</div>
        <small>${U.esc(r.label || "")} · seats ${r.capacity}</small>
        ${r.session ? `<div style="font-size:.82rem;margin:6px 0">Since ${U.time(r.session.opened_at)} · ${r.session.orders} orders${r.session.bill_status ? " · bill " + r.session.bill_status : ""}</div>` : ""}
        <div class="actions" style="margin-top:8px">${isAdmin ? `<button class="btn btn-sm" data-qr="${r.id}">QR</button><button class="btn btn-sm btn-outline" data-e="${r.id}">Edit</button>` : ""}
        ${r.session ? `<button class="btn btn-sm btn-outline" data-x="${r.session.session_id}" data-o="${r.session.orders}">Close session</button>${r.session.session_status === "BILLED" && r.session.bill_status !== "PAID" ? `<button class="btn btn-sm btn-outline" data-ro="${r.session.session_id}">Reopen for more orders</button>` : ""}` : ""}</div></div>`).join("")}</div>`;
    U.$$("[data-qr]", c).forEach((b) => (b.onclick = () => qr(rows.find((r) => r.id == b.dataset.qr))));
    U.$$("[data-e]", c).forEach((b) => (b.onclick = () => form(rows.find((r) => r.id == b.dataset.e))));
    U.$$("[data-x]", c).forEach((b) => (b.onclick = async () => {
      const has = +b.dataset.o > 0; let body = {};
      if (has) { const reason = prompt("This session has orders/bill. Reason for force-closing?"); if (!reason) return; body = { force: true, reason }; }
      try { await A.api("/api/admin/sessions/" + b.dataset.x + "/close", { method: "POST", body }); U.toast("Session closed", "ok"); load(); } catch (e) { A.err(e); }
    }));
    U.$$("[data-ro]", c).forEach((b) => (b.onclick = async () => { try { await A.api("/api/admin/sessions/" + b.dataset.ro + "/reopen", { method: "POST", body: { reason: "Customer wants to order more" } }); U.toast("Reopened – customer can order again; the same bill will be updated", "ok"); load(); } catch (e) { A.err(e); } }));
  }
  function form(r) {
    r = r || {};
    A.modal(`<h2>${r.id ? "Edit" : "Add"} table</h2><form id="tf" style="margin-top:12px"><div class="field"><label>Table number</label><input id="n" required maxlength="20" value="${U.esc(r.table_number || "")}" placeholder="01"></div>
      <div class="field"><label>Label</label><input id="l" maxlength="120" value="${U.esc(r.label || "")}" placeholder="Window seat"></div><div class="field"><label>Seats</label><input id="cp" type="number" min="1" value="${r.capacity || 4}"></div>
      ${r.id ? `<div class="field"><label class="switch"><input type="checkbox" id="ac" ${r.is_active ? "checked" : ""}> Active (can take orders)</label></div>` : ""}<button class="btn btn-block">Save</button></form>`);
    U.$("#tf").onsubmit = async (e) => {
      e.preventDefault(); const body = { table_number: U.$("#n").value, label: U.$("#l").value, capacity: +U.$("#cp").value }; if (r.id) body.is_active = U.$("#ac").checked;
      try { await A.api(r.id ? "/api/admin/tables/" + r.id : "/api/admin/tables", { method: r.id ? "PUT" : "POST", body }); A.closeModal(); load(); } catch (e2) { A.err(e2); }
    };
  }
  async function qr(t, rotate) {
    try {
      const d = await A.api("/api/admin/tables/" + t.id + "/generate-qr", { method: "POST", body: { rotate: !!rotate } });
      A.modal(`<h2 style="text-align:center">Table ${U.esc(d.table_number)}</h2><img class="qr-img" id="qrimg" alt="QR code for table ${U.esc(d.table_number)}" src="data:image/png;base64,${d.png_base64}">
        <p style="text-align:center;font-size:.78rem;word-break:break-all;margin:10px 0;color:var(--muted)">${U.esc(d.url)}</p>
        <div class="actions" style="justify-content:center"><a class="btn btn-sm" download="table-${U.esc(d.table_number)}-qr.png" href="data:image/png;base64,${d.png_base64}">⬇ Download</a>
        <button class="btn btn-sm btn-outline" id="pr">🖨 Print</button><button class="btn btn-sm btn-bad" id="rot">Regenerate (invalidates old QR)</button></div>`);
      U.$("#pr").onclick = () => printSheet([{ n: d.table_number, img: d.png_base64 }]);
      U.$("#rot").onclick = () => { if (confirm("The printed QR for this table will stop working. Continue?")) qr(t, true); };
    } catch (e) { A.err(e); }
  }
  function printSheet(items) {
    const w = window.open("", "_blank"); if (!w) return U.toast("Allow pop-ups to print", "err");
    w.document.write(`<html><head><title>Table QR codes</title><style>body{font-family:sans-serif;display:grid;grid-template-columns:repeat(2,1fr);gap:20px;padding:20px}.c{border:2px solid #000;padding:16px;text-align:center;page-break-inside:avoid}img{width:240px}h2{margin:0}</style></head><body>${items.map((i) => `<div class="c"><h2>Urban Café</h2><p>Scan to view menu &amp; order</p><img src="data:image/png;base64,${i.img}"><h2>Table ${U.esc(i.n)}</h2></div>`).join("")}</body></html>`);
    w.document.close(); w.focus(); setTimeout(() => w.print(), 400);
  }
  async function printAll() {
    try { const items = []; for (const t of rows.filter((r) => r.is_active)) { const d = await A.api("/api/admin/tables/" + t.id + "/generate-qr", { method: "POST", body: {} }); items.push({ n: d.table_number, img: d.png_base64 }); } printSheet(items); } catch (e) { A.err(e); }
  }
  load(); const r = A.debounce(load, 600);
  ["new_order", "bill_generated", "payment_received", "session_closed"].forEach((e) => U.on("rt:" + e, r));
})();
