(function () {
  const U = UC, A = U.admin, c = A.init("products.html", "Products", ["admin"]); if (!c) return;
  let rows = [], cats = [], q = "";
  async function load() { try { [rows, cats] = await Promise.all([A.api("/api/admin/products"), A.api("/api/admin/categories")]); draw(); } catch (e) { A.err(e); } }
  function draw() {
    U.$("#top-actions").innerHTML = '<button class="btn btn-sm" id="add">+ Add product</button>'; U.$("#add").onclick = () => form();
    const list = rows.filter((r) => !q || r.name.toLowerCase().includes(q));
    c.innerHTML = `<div class="toolbar"><input class="input" id="q" placeholder="Search products…" value="${U.esc(q)}"></div><div class="box">${A.table([
      ["Item", (r) => `<div style="display:flex;gap:10px;align-items:center">${U.safeUrl(r.image_url) ? `<img src="${U.esc(r.image_url)}" alt="" style="width:46px;height:46px;border-radius:8px;object-fit:cover">` : "☕"}<div><b>${U.esc(r.name)}</b><br><small>${U.esc(r.category_name)}${r.variants.length ? " · " + r.variants.length + " variants" : ""}</small></div></div>`],
      ["Price", (r) => U.money(r.price)], ["Stock", (r) => `<label class="switch"><input type="checkbox" data-s="${r.id}" ${r.is_available ? "checked" : ""}> ${r.is_available ? "In stock" : "Out of stock"}</label>`],
      ["Status", (r) => (r.is_active ? A.badge("ACTIVE") : A.badge("CANCELLED").replace("CANCELLED", "DELETED"))],
      ["", (r) => `<div class="actions"><button class="btn btn-sm btn-outline" data-e="${r.id}">Edit</button>${r.is_active ? `<button class="btn btn-sm btn-bad" data-d="${r.id}">Delete</button>` : `<button class="btn btn-sm btn-outline" data-r="${r.id}">Restore</button>`}</div>`]], list)}</div>`;
    U.$("#q").oninput = (e) => { q = e.target.value.toLowerCase(); const pos = e.target.selectionStart; draw(); const n = U.$("#q"); n.focus(); n.setSelectionRange(pos, pos); };
    U.$$("[data-e]", c).forEach((b) => (b.onclick = () => form(rows.find((r) => r.id == b.dataset.e))));
    U.$$("[data-s]", c).forEach((b) => (b.onchange = async () => { try { await A.api("/api/admin/products/" + b.dataset.s, { method: "PUT", body: { is_available: b.checked } }); U.toast("Updated – live on the menu now", "ok"); load(); } catch (e) { A.err(e); } }));
    U.$$("[data-d]", c).forEach((b) => (b.onclick = async () => { if (!confirm("Remove this product from the menu? (Past orders and bills are not affected)")) return; try { await A.api("/api/admin/products/" + b.dataset.d, { method: "DELETE" }); load(); } catch (e) { A.err(e); } }));
    U.$$("[data-r]", c).forEach((b) => (b.onclick = async () => { try { await A.api("/api/admin/products/" + b.dataset.r, { method: "PUT", body: { is_active: true } }); load(); } catch (e) { A.err(e); } }));
  }
  function varRow(v) { return `<div class="actions vr" style="margin-bottom:6px"><input class="input vn" placeholder="Option (e.g. Large)" value="${U.esc(v.name || "")}" style="flex:2"><input class="input vp" type="number" min="0" step="0.01" placeholder="+ ₹" value="${v.extra_price || 0}" style="flex:1"><button type="button" class="btn btn-sm btn-outline vx">✕</button></div>`; }
  function form(r) {
    r = r || { variants: [] };
    A.modal(`<h2>${r.id ? "Edit" : "Add"} product</h2><form id="pf" style="margin-top:12px"><div class="form-grid">
      <div class="field"><label>Name</label><input id="n" required maxlength="160" value="${U.esc(r.name || "")}"></div>
      <div class="field"><label>Category</label><select id="c" required>${cats.map((k) => `<option value="${k.id}" ${k.id === r.category_id ? "selected" : ""}>${U.esc(k.name)}</option>`).join("")}</select></div>
      <div class="field"><label>Price (₹)</label><input id="p" type="number" min="0" step="0.01" required value="${r.price ?? ""}"></div>
      <div class="field"><label>Sort order</label><input id="so" type="number" value="${r.sort_order || 0}"></div>
      <div class="field full"><label>Description</label><textarea id="d" maxlength="2000" style="min-height:70px">${U.esc(r.description || "")}</textarea></div>
      <div class="field full"><label>Image (uploaded to Cloudinary)</label><input id="img" type="file" accept="image/*"><input id="iu" type="hidden" value="${U.esc(r.image_url || "")}"></div>
      <div class="field"><label class="switch"><input type="checkbox" id="veg" ${r.is_veg === 0 ? "" : "checked"}> Vegetarian</label></div>
      <div class="field"><label class="switch"><input type="checkbox" id="av" ${r.is_available === 0 ? "" : "checked"}> Available (in stock)</label></div>
      <div class="field full"><label>Variants / options with extra price</label><div id="vars">${(r.variants || []).map(varRow).join("")}</div><button type="button" class="btn btn-sm btn-outline" id="addv" style="margin-top:6px">+ Add variant</button></div></div>
      <button class="btn btn-block">Save product</button></form>`);
    const bindX = () => U.$$(".vx").forEach((b) => (b.onclick = () => b.closest(".vr").remove()));
    U.$("#addv").onclick = () => { U.$("#vars").insertAdjacentHTML("beforeend", varRow({})); bindX(); }; bindX();
    U.$("#pf").onsubmit = async (e) => {
      e.preventDefault();
      try {
        let url = U.$("#iu").value; const f = U.$("#img").files[0];
        if (f) { const fd = new FormData(); fd.append("file", f); url = (await A.api("/api/admin/upload", { method: "POST", form: fd })).url; }
        const variants = U.$$(".vr").map((v) => ({ name: U.$(".vn", v).value, extra_price: +U.$(".vp", v).value || 0 })).filter((v) => v.name.trim());
        const body = { name: U.$("#n").value, category_id: +U.$("#c").value, price: U.$("#p").value, description: U.$("#d").value, image_url: url || null, sort_order: +U.$("#so").value || 0, is_veg: U.$("#veg").checked, is_available: U.$("#av").checked, variants };
        await A.api(r.id ? "/api/admin/products/" + r.id : "/api/admin/products", { method: r.id ? "PUT" : "POST", body });
        A.closeModal(); U.toast("Saved – customers see it immediately", "ok"); load();
      } catch (e2) { A.err(e2); }
    };
  }
  load();
})();
