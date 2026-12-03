/* Digital invoice / receipt. */
(function () {
  const U = window.UC;
  function invoice(b) {
    const c = b.cafe || {}, paid = b.status === "PAID";
    const byOrder = {}; b.items.forEach((i) => (byOrder[i.order_number] = byOrder[i.order_number] || []).push(i));
    const rows = b.items.map((i) => `<tr><td>${U.esc(i.product_name)}${i.variant_name ? `<br><small>${U.esc(i.variant_name)}</small>` : ""}<br><small>Order #${i.order_number}</small></td><td>${i.quantity}</td><td>${U.money(i.unit_price)}</td><td>${U.money(i.line_total)}</td></tr>`).join("");
    const method = b.payment_method === "ONLINE" ? "Online (Razorpay)" : b.payment_method === "CASH" ? "Cash at counter" : "—";
    const statusText = paid ? "PAID" : b.status === "CASH_PENDING" ? "CASH PENDING" : "UNPAID";
    return `<div class="invoice" id="invoice"><div class="head"><h2>${U.esc(c.cafe_name || "Urban Café")}</h2><div style="font-size:.85rem;color:var(--muted)">${U.esc(c.cafe_address || "")}<br>${U.esc(c.cafe_phone || "")} · ${U.esc(c.cafe_email || "")}${c.gstin ? "<br>GSTIN: " + U.esc(c.gstin) : ""}</div>
      <div style="margin-top:8px">${paid ? '<span class="stamp">PAID</span>' : `<span class="badge b-${b.status}">${statusText}</span>`}</div></div>
      <div class="meta"><div><b>Bill no:</b> ${U.esc(b.bill_number)}</div><div><b>Table:</b> ${U.esc(b.table_number)}</div>
        <div><b>Date:</b> ${U.dt(b.paid_at || b.created_at)}</div><div><b>Orders:</b> ${b.order_numbers.map((n) => "#" + n).join(", ")}</div>
        <div><b>Session start:</b> ${U.dt(b.session_opened_at)}</div><div><b>Payment:</b> ${method}</div></div>
      <div class="items-wrap"><table><thead><tr><th>Item</th><th>Qty</th><th>Price</th><th>Amount</th></tr></thead><tbody>${rows}</tbody></table></div>
      <div class="tot"><div><span>Subtotal</span><span>${U.money(b.subtotal)}</span></div><div><span>${U.esc(b.tax_name)} (${b.tax_percent}%)</span><span>${U.money(b.tax_amount)}</span></div>
        <div><span>Total</span><span>${U.money(b.total_amount)}</span></div>
        ${b.discount_amount > 0 ? `<div style="color:var(--ok)"><span>Online discount${b.discount_label ? " – " + U.esc(b.discount_label) : ""}</span><span>− ${U.money(b.discount_amount)}</span></div>` : ""}
        <div class="grand"><span>${paid ? "Amount paid" : "Payable"}</span><span>${U.money(paid || b.discount_amount > 0 ? b.payable_amount : b.total_amount)}</span></div></div>
      <p style="text-align:center;color:var(--muted);font-size:.85rem;margin-top:18px">${U.esc(c.bill_footer || "Thank you!")}</p></div>`;
  }
  async function load() {
    const s = U.getSession(), root = U.$("#root");
    try {
      const b = await U.api("/api/sessions/" + s.session_id + "/bill");
      let actions = '<div class="no-print" style="display:flex;gap:10px;flex-wrap:wrap;margin-top:16px;justify-content:center">';
      actions += '<button class="btn btn-outline" onclick="window.print()">🖨 Print / Save as PDF</button>';
      if (b.status === "UNPAID") actions += '<a class="btn" href="payment.html">Pay now</a>';
      if (b.status === "UNPAID" || b.status === "CASH_PENDING") actions += '<a class="btn btn-outline" href="menu.html">+ Order more (added to this bill)</a>';
      if (b.status === "CASH_PENDING") actions += '<div class="banner" style="width:100%;text-align:center">Please pay <b>' + U.money(b.total_amount) + '</b> at the counter. This page updates once staff confirms your cash payment.</div>';
      if (b.status === "PAID") actions += '<a class="btn" href="menu.html">Back to menu</a>';
      root.innerHTML = invoice(b) + actions + "</div>";
    } catch (e) {
      if (e.code === "NO_BILL" || e.status === 404) {
        root.innerHTML = '<div class="panel empty"><h2 style="color:var(--brown)">Your bill isn\'t ready yet</h2><p>It is generated automatically after all items are served and the short waiting period ends.</p><br><a class="btn" href="order-tracking.html">Track orders</a></div>';
      } else root.innerHTML = `<div class="banner err">${U.esc(e.message)}</div>`;
    }
  }
  U.initBill = async () => {
    const s = await U.initTable(); U.renderHeader("bill");
    if (!s) { U.$("#root").innerHTML = '<div class="banner err">No table session found. Please scan the QR code on your table.</div>'; return; }
    await load(); U.connectSocket(); U.initNotifications();
    ["bill_generated", "payment_received", "session_reopened", "session_closed"].forEach((e) => U.on("rt:" + e, load));
    setInterval(load, 10000);
  };
})();
