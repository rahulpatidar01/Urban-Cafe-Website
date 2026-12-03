
/* Payment selection: Razorpay (online, admin-controlled discount) or Cash at counter. Success is only trusted after backend verification. */
(function () {
  const U = window.UC;
  let bill, method = "ONLINE", busy = false;
  function render() {
    const root = U.$("#root"), pv = bill.online_preview;
    root.innerHTML = `<h1 style="color:var(--brown)">Payment</h1><p style="color:var(--muted)">Bill ${U.esc(bill.bill_number)} · Table ${U.esc(bill.table_number)}</p>
      <div class="panel" style="margin-top:12px"><div class="sum"><div><span>Subtotal</span><span>${U.money(bill.subtotal)}</span></div><div><span>${U.esc(bill.tax_name)} (${bill.tax_percent}%)</span><span>${U.money(bill.tax_amount)}</span></div>
      <div class="total"><span>Bill total</span><span>${U.money(bill.total_amount)}</span></div></div>
      <label class="pay-opt ${method === "ONLINE" ? "sel" : ""}"><input type="radio" name="m" value="ONLINE" ${method === "ONLINE" ? "checked" : ""}><div><b>Pay online</b> <small>(UPI, cards, netbanking, wallets)</small><br>
        ${pv ? `<span class="save">🎉 ${U.esc(pv.offer_name)}: save ${U.money(pv.discount_amount)}</span><br><b>You pay ${U.money(pv.payable_amount)}</b>` : `<small>You pay ${U.money(bill.total_amount)}</small>`}</div></label>
      <label class="pay-opt ${method === "CASH" ? "sel" : ""}"><input type="radio" name="m" value="CASH" ${method === "CASH" ? "checked" : ""}><div><b>Cash at counter</b><br><small>Pay ${U.money(bill.total_amount)} (full amount, no online discount). Staff will confirm your payment.</small></div></label>
      ${method === "ONLINE" ? '<div class="field"><label for="coupon">Coupon code (optional)</label><input id="coupon" maxlength="40" placeholder="Have a code?"></div>' : ""}
      <div id="pay-msg"></div><button class="btn btn-block" id="pay-btn">${method === "ONLINE" ? "Pay securely online" : "Confirm cash payment"}</button>
      <p style="text-align:center;margin-top:10px"><a href="menu.html"><b>Want to order more?</b></a> <small style="color:var(--muted)">New items are added to this same bill.</small></p>
      <p style="font-size:.78rem;color:var(--muted);text-align:center;margin-top:8px">🔒 Payments are processed by Razorpay. Card details never touch our servers.</p></div>`;
    U.$$("input[name=m]").forEach((r) => (r.onchange = () => { method = r.value; render(); }));
    U.$("#pay-btn").onclick = pay;
  }
  const msg = (t, cls) => (U.$("#pay-msg").innerHTML = `<div class="banner ${cls || ""}">${U.esc(t)}</div>`);

  async function pay() {
    if (busy) return; busy = true; const btn = U.$("#pay-btn"); btn.disabled = true;
    try {
      if (method === "CASH") {
        await U.api("/api/payments/create", { method: "POST", body: { method: "CASH" } });
        location.href = "bill.html"; return;
      }
      const coupon = (U.$("#coupon") || {}).value || "";
      const p = await U.api("/api/payments/create", { method: "POST", body: { method: "ONLINE", coupon: coupon || null } });
      if (p.demo) { demoCheckout(p); return; }
      const rz = new Razorpay({
        key: p.key_id, order_id: p.razorpay_order_id, amount: p.amount_paise, currency: p.currency, name: p.name, description: p.description,
        theme: { color: "#c8873a" },
        handler: async (r) => {
          msg("Verifying payment…");
          try { await U.api("/api/payments/verify", { method: "POST", body: r }); location.href = "bill.html?paid=1"; }
          catch (e) { msg("We could not verify your payment yet: " + e.message + " If money was deducted it will be confirmed automatically in a minute.", "err"); busy = false; btn.disabled = false; }
        },
        modal: { ondismiss: () => { U.api("/api/payments/failed", { method: "POST", body: { razorpay_order_id: p.razorpay_order_id, reason: "Checkout closed" } }).catch(() => {}); busy = false; btn.disabled = false; msg("Payment was not completed. You can try again or choose cash."); } },
      });
      rz.on("payment.failed", (r) => { msg("Payment failed: " + ((r.error && r.error.description) || "please try again"), "err"); });
      rz.open();
    } catch (e) { msg(e.message, "err"); busy = false; btn.disabled = false; }
  }

  /* DEMO MODE ONLY (server setting DEMO_PAYMENTS=true): fake checkout, no real money, no gateway. */
  function demoCheckout(p) {
    const ov = document.createElement("div"); ov.className = "overlay open";
    ov.innerHTML = `<div class="modal" style="text-align:center"><div class="badge" style="background:#ffe3c2;color:#8a4b00;margin-bottom:10px">DEMO MODE – no real money</div>
      <h2 style="color:var(--brown)">Demo checkout</h2><p style="color:var(--muted);font-size:.9rem;margin:6px 0 12px">${U.esc(p.description)}</p>
      <div class="price" style="font-size:1.8rem;margin-bottom:14px">${U.money(p.amount)}</div>
      <button class="btn btn-ok btn-block" id="d-ok">✔ Simulate successful payment</button>
      <button class="btn btn-bad btn-block" id="d-fail" style="margin-top:8px">✖ Simulate failed payment</button>
      <button class="btn btn-outline btn-block" id="d-x" style="margin-top:8px">Cancel</button><div id="d-msg"></div></div>`;
    document.body.appendChild(ov);
    const done = (outcome) => async () => {
      U.$$("button", ov).forEach((b) => (b.disabled = true));
      try {
        const r = await U.api("/api/payments/demo/complete", { method: "POST", body: { payment_id: p.payment_id, outcome } });
        ov.remove();
        if (r.status === "PAID") location.href = "bill.html?paid=1";
        else { msg("Payment failed (demo). You can try again or choose cash.", "err"); busy = false; U.$("#pay-btn").disabled = false; }
      } catch (e) { ov.remove(); msg(e.message, "err"); busy = false; U.$("#pay-btn").disabled = false; }
    };
    U.$("#d-ok", ov).onclick = done("success"); U.$("#d-fail", ov).onclick = done("fail");
    U.$("#d-x", ov).onclick = () => { ov.remove(); busy = false; U.$("#pay-btn").disabled = false; msg("Payment was not completed."); };
  }
  U.initPayment = async () => {
    const s = await U.initTable(); U.renderHeader("bill");
    if (!s) { U.$("#root").innerHTML = '<div class="banner err">No table session found.</div>'; return; }
    try { bill = await U.api("/api/sessions/" + s.session_id + "/bill"); }
    catch (e) { U.$("#root").innerHTML = '<div class="panel empty">Your bill is not ready yet.<br><br><a class="btn" href="order-tracking.html">Track orders</a></div>'; return; }
    if (bill.status === "PAID" || bill.status === "CASH_PENDING") { location.href = "bill.html"; return; }
    render(); U.connectSocket(); U.initNotifications();
    U.on("rt:payment_received", () => (location.href = "bill.html?paid=1"));
    U.on("rt:payment_failed", (d) => msg("Payment failed: " + (d.reason || "please try again"), "err"));
  };
})();
