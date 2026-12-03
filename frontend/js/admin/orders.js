(function () {
  const U = UC,
    A = U.admin,
    u = A.user(),
    c = A.init("orders.html", "Orders", ["admin", "kitchen", "counter"]);
  if (!c) return;
  const canAct = u.role === "admin" || u.role === "kitchen";
  let rows = [],
    filter = "active";
  const NEXT = {
    NEW: ["ACCEPTED", "Accept"],
    ACCEPTED: ["PREPARING", "Start"],
    PREPARING: ["READY", "Mark ready"],
    READY: ["SERVED", "Mark served"],
  };
  async function load() {
    try {
      rows = await A.api(
        "/api/admin/orders?limit=200" +
          (filter === "active"
            ? "&active=1"
            : filter === "all"
              ? ""
              : "&status=" + filter),
      );
      draw();
    } catch (e) {
      A.err(e);
    }
  }
  function draw() {
    c.innerHTML = `<div class="toolbar">${["active", "all", "PLACED", "PREPARING", "READY", "SERVED", "REJECTED", "CANCELLED"].map((f) => `<button class="chip ${filter === f ? "active" : ""}" data-f="${f}">${f === "active" ? "Active" : f === "all" ? "All" : f}</button>`).join("")}</div>
      ${rows.length ? rows.map(ticket).join("") : '<div class="empty box">No orders here.</div>'}`;
    U.$$("[data-f]", c).forEach(
      (b) =>
        (b.onclick = () => {
          filter = b.dataset.f;
          load();
        }),
    );
    U.$$("[data-oa]", c).forEach(
      (b) => (b.onclick = () => act(b.dataset.oa, b.dataset.id)),
    );
    U.$$("[data-it]", c).forEach(
      (b) => (b.onclick = () => item(b.dataset.it, b.dataset.s)),
    );
  }
  function ticket(o) {
    return `<div class="otk"><header><div><b style="font-size:1.1rem">#${o.order_number}</b> · Table <b>${U.esc(o.table_number)}</b> ${A.badge(o.status)} ${o.bill_status ? A.badge(o.bill_status) : ""}</div><small>${U.dt(o.created_at)} (${A.ago(o.created_at)})${o.customer_name ? " · " + U.esc(o.customer_name) : ""}</small></header>
      ${o.items
        .map(
          (
            i,
          ) => `<div class="it" style="border-top:1px dashed var(--line)"><span><b>${i.quantity}× ${U.esc(i.product_name)}</b>${i.variant_name ? " (" + U.esc(i.variant_name) + ")" : ""}${i.instructions ? `<br><small style="color:#b0451f">📝 ${U.esc(i.instructions)}</small>` : ""}</span>
        <span class="actions">${A.badge(i.status)}${canAct && o.bill_status !== "PAID" && NEXT[i.status] && o.status !== "PLACED" ? `<button class="btn btn-sm" data-it="${i.id}" data-s="${NEXT[i.status][0]}">${NEXT[i.status][1]}</button>` : ""}${canAct && o.bill_status !== "PAID" && ["NEW", "ACCEPTED", "PREPARING"].includes(i.status) && o.status !== "PLACED" ? `<button class="btn btn-sm btn-outline" data-it="${i.id}" data-s="CANCELLED">✕</button>` : ""}</span></div>`,
        )
        .join("")}
      ${o.notes ? `<div class="banner" style="margin:6px 0">Order note: ${U.esc(o.notes)}</div>` : ""}${o.status_reason ? `<div class="banner err" style="margin:6px 0">Reason: ${U.esc(o.status_reason)}</div>` : ""}
      <div class="actions" style="justify-content:space-between;margin-top:8px"><b>${U.money(o.subtotal)}</b><span class="actions">${canAct && o.bill_status !== "PAID" && o.status === "PLACED" && o.items.some((i) => i.status === "NEW") ? `<button class="btn btn-sm btn-ok" data-oa="accept" data-id="${o.id}">Accept order</button><button class="btn btn-sm btn-bad" data-oa="reject" data-id="${o.id}">Reject</button>` : ""}
      ${canAct && ["ACCEPTED"].includes(o.status) ? `<button class="btn btn-sm" data-oa="start" data-id="${o.id}">Start preparing all</button>` : ""}${canAct && ["ACCEPTED", "PREPARING"].includes(o.status) ? `<button class="btn btn-sm btn-outline" data-oa="cancel" data-id="${o.id}">Cancel order</button>` : ""}</span></div></div>`;
  }
  async function act(kind, id) {
    let body;
    if (kind === "reject" || kind === "cancel") {
      const reason = prompt("Reason (shown to the customer):");
      if (!reason) return;
      body = { reason };
    }
    try {
      await A.api(`/api/admin/orders/${id}/${kind}`, { method: "POST", body });
      load();
    } catch (e) {
      A.err(e);
    }
  }
  async function item(id, status) {
    let body = { status };
    if (status === "CANCELLED") {
      const reason = prompt("Reason for cancelling this item:");
      if (!reason) return;
      body.reason = reason;
    }
    try {
      await A.api(`/api/admin/order-items/${id}/status`, {
        method: "PUT",
        body,
      });
      load();
    } catch (e) {
      A.err(e);
    }
  }
  load();
  const r = A.debounce(load, 400);
  ["new_order", "item_status_updated", "order_accepted"].forEach((e) =>
    U.on("rt:" + e, r),
  );
  U.on("rt:connected", load);
  setInterval(load, 20000);
})();
