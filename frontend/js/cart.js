/* Cart page rendering. Prices shown here are for display; the server recalculates everything when the order is placed. */
(function () {
  const U = window.UC;
  let tax = 5, taxName = "GST";
  function render() {
    const root = U.$("#cart-root"), items = U.cart.items();
    if (!items.length) { root.innerHTML = '<div class="empty">Your cart is empty.<br><br><a class="btn" href="menu.html">Browse menu</a></div>'; return; }
    const sub = U.cart.subtotal(), t = Math.round(sub * tax) / 100;
    root.innerHTML = items.map((i) => `<div class="line" data-k="${U.esc(i.key)}">
      <div class="thumb">${i.image ? `<img src="${U.esc(i.image)}" alt="">` : "☕"}</div>
      <div><h4>${U.esc(i.name)}</h4><small>${i.variant_name ? U.esc(i.variant_name) + " · " : ""}${U.money(i.unit_price)}</small>
        <input class="note" maxlength="300" placeholder="Special instructions" value="${U.esc(i.instructions || "")}" aria-label="Instructions for ${U.esc(i.name)}"></div>
      <div style="text-align:right"><div class="qty"><button data-m aria-label="Less">−</button><span>${i.qty}</span><button data-p aria-label="More">+</button></div>
        <div class="price" style="margin-top:6px">${U.money(i.unit_price * i.qty)}</div><button class="btn btn-sm btn-outline" data-r style="margin-top:6px">Remove</button></div></div>`).join("") +
      `<div class="sum"><div><span>Subtotal</span><span>${U.money(sub)}</span></div><div><span>${U.esc(taxName)} (${tax}%)</span><span>${U.money(t)}</span></div>
       <div class="total"><span>Estimated total</span><span>${U.money(sub + t)}</span></div></div>
       <div class="field"><label for="cust-name">Your name (optional)</label><input id="cust-name" maxlength="120" value="${U.esc((U.getSession() || {}).name || "")}"></div>
       <div class="field"><label for="order-notes">Note for the kitchen (optional)</label><input id="order-notes" maxlength="500"></div>
       <button class="btn btn-block" id="place">Place order</button>
       <p style="color:var(--muted);font-size:.8rem;margin-top:8px;text-align:center">The final bill (with taxes and any online-payment discount) is generated after everything is served.</p>`;
    U.$$(".line", root).forEach((l) => {
      const k = l.dataset.k, it = items.find((x) => x.key === k);
      U.$("[data-m]", l).onclick = () => { U.cart.setQty(k, it.qty - 1); render(); };
      U.$("[data-p]", l).onclick = () => { U.cart.setQty(k, it.qty + 1); render(); };
      U.$("[data-r]", l).onclick = () => { U.cart.setQty(k, 0); render(); };
      U.$(".note", l).onchange = (e) => U.cart.note(k, e.target.value);
    });
    U.$("#place").onclick = () => U.placeOrder(U.$("#cust-name").value, U.$("#order-notes").value);
  }
  U.initCart = async () => {
    const s = await U.initTable(); U.renderHeader("cart");
    try { const m = await U.api("/api/menu"); tax = +m.cafe.tax_percent; taxName = m.cafe.tax_name; } catch (e) {}
    if (!s) U.$("#note").innerHTML = '<div class="banner err">To place an order please scan the QR code on your table.</div>';
    else if (U.sessionStatus && U.sessionStatus.status === "BILLED") U.$("#note").innerHTML = '<div class="banner">Your bill is already generated but not paid yet. Items you order now will be added to the <b>same bill</b> (it will be updated once they are served). <a href="bill.html"><b>View bill</b></a></div>';
    render(); if (s) { U.connectSocket(); U.initNotifications(); }
  };
})();

