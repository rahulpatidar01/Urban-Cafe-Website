/* Places the order via POST /api/orders. */
(function () {
  const U = window.UC;

  U.placeOrder = async (name, notes) => {
    const s = U.getSession();

    // If table QR has not been scanned, open scanner.
    if (!s) {
      U.openQrScanner();
      return;
    }

    const btn = U.$("#place");
    btn.disabled = true;
    btn.textContent = "Placing order…";

    try {
      const items = U.cart.items().map((i) => ({
        product_id: i.product_id,
        variant_id: i.variant_id,
        quantity: i.qty,
        instructions: i.instructions || null
      }));

      const o = await U.api("/api/orders", {
        method: "POST",
        body: {
          items,
          customer_name: name || null,
          notes: notes || null
        }
      });

      U.cart.clear();
      location.href = "order-tracking.html?placed=" + o.order_number;

    } catch (e) {
      U.toast(e.message, "err");

      btn.disabled = false;
      btn.textContent = "Place order";

      if (e.code === "SESSION_CLOSED") {
        // bill already PAID -> this table session is over; a new order needs a fresh QR scan
        U.clearSession();
        setTimeout(() => (location.href = "menu.html"), 2500);
      } else if (e.code === "PAYMENT_IN_PROGRESS") {
        setTimeout(() => (location.href = "bill.html"), 1800);
      }
    }
  };
})();