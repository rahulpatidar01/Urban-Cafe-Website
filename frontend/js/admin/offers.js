(function () {
  const U = UC, A = U.admin, c = A.init("offers.html", "Offers & discounts", ["admin"]); if (!c) return; let rows = [];
  async function load() { try { rows = await A.api("/api/admin/offers"); draw(); } catch (e) { A.err(e); } }
  const val = (o) => (o.discount_type === "PERCENT" ? o.discount_value + "%" : U.money(o.discount_value));
  function draw() {
    U.$("#top-actions").innerHTML = '<button class="btn btn-sm" id="add">+ New offer</button>'; U.$("#add").onclick = () => form();
    c.innerHTML = `<div class="banner">Discounts are calculated on the server when the customer starts an online payment and are then frozen on that bill. Editing an offer never changes bills already generated.</div><div class="box">${A.table([
      ["Offer", (o) => `<b>${U.esc(o.name)}</b>${o.code ? `<br><small>Code: ${U.esc(o.code)}</small>` : ""}`], ["Discount", val], ["Min bill", (o) => U.money(o.min_order_value)], ["Max discount", (o) => (o.max_discount ? U.money(o.max_discount) : "—")],
      ["Applies to", (o) => (o.online_only ? "Online only" : "All payments") + (o.auto_apply ? " · auto" : " · coupon only")], ["Validity", (o) => (o.valid_from || o.valid_until ? U.dt(o.valid_from) + " → " + U.dt(o.valid_until) : "Always")],
      ["Status", (o) => A.badge(o.is_active ? "ACTIVE" : "CANCELLED").replace("CANCELLED", "OFF")], ["", (o) => `<div class="actions"><button class="btn btn-sm btn-outline" data-e="${o.id}">Edit</button><button class="btn btn-sm btn-outline" data-t="${o.id}">${o.is_active ? "Turn off" : "Turn on"}</button></div>`]], rows)}</div>`;
    U.$$("[data-e]", c).forEach((b) => (b.onclick = () => form(rows.find((o) => o.id == b.dataset.e))));
    U.$$("[data-t]", c).forEach((b) => (b.onclick = async () => { const o = rows.find((x) => x.id == b.dataset.t); try { await A.api("/api/admin/offers/" + o.id, { method: "PUT", body: { is_active: !o.is_active } }); load(); } catch (e) { A.err(e); } }));
  }
  const loc = (iso) => (iso ? new Date(new Date(iso).getTime() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16) : "");
  function form(o) {
    o = o || { discount_type: "PERCENT", online_only: 1, auto_apply: 1, is_active: 1, min_order_value: 0 };
    A.modal(`<h2>${o.id ? "Edit" : "New"} offer</h2><form id="of" style="margin-top:12px"><div class="form-grid">
      <div class="field full"><label>Name</label><input id="n" required maxlength="120" value="${U.esc(o.name || "")}" placeholder="10% off on online payment"></div>
      <div class="field"><label>Type</label><select id="t"><option value="PERCENT" ${o.discount_type === "PERCENT" ? "selected" : ""}>Percentage</option><option value="FIXED" ${o.discount_type === "FIXED" ? "selected" : ""}>Fixed amount (₹)</option></select></div>
      <div class="field"><label>Value</label><input id="v" type="number" step="0.01" min="0.01" required value="${o.discount_value || ""}"></div>
      <div class="field"><label>Minimum bill (₹)</label><input id="m" type="number" step="0.01" min="0" value="${o.min_order_value || 0}"></div>
      <div class="field"><label>Maximum discount (₹, optional)</label><input id="x" type="number" step="0.01" min="0" value="${o.max_discount || ""}"></div>
      <div class="field"><label>Valid from</label><input id="vf" type="datetime-local" value="${loc(o.valid_from)}"></div><div class="field"><label>Valid until</label><input id="vu" type="datetime-local" value="${loc(o.valid_until)}"></div>
      <div class="field"><label>Coupon code (optional)</label><input id="cd" maxlength="40" value="${U.esc(o.code || "")}"></div>
      <div class="field"><label class="switch"><input type="checkbox" id="oo" ${o.online_only ? "checked" : ""}> Online payment only</label><label class="switch"><input type="checkbox" id="aa" ${o.auto_apply ? "checked" : ""}> Apply automatically (otherwise coupon only)</label><label class="switch"><input type="checkbox" id="ia" ${o.is_active ? "checked" : ""}> Active</label></div></div><button class="btn btn-block">Save offer</button></form>`);
    U.$("#of").onsubmit = async (e) => {
      e.preventDefault(); const iso = (id) => (U.$(id).value ? new Date(U.$(id).value).toISOString() : null);
      const body = { name: U.$("#n").value, discount_type: U.$("#t").value, discount_value: U.$("#v").value, min_order_value: U.$("#m").value || 0, max_discount: U.$("#x").value || null, valid_from: iso("#vf"), valid_until: iso("#vu"), code: U.$("#cd").value || null, online_only: U.$("#oo").checked, auto_apply: U.$("#aa").checked, is_active: U.$("#ia").checked };
      try { await A.api(o.id ? "/api/admin/offers/" + o.id : "/api/admin/offers", { method: o.id ? "PUT" : "POST", body }); A.closeModal(); load(); } catch (e2) { A.err(e2); }
    };
  }
  load();
})();
