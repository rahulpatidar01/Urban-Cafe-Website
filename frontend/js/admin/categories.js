(function () {
  const U = UC, A = U.admin, c = A.init("categories.html", "Categories", ["admin"]); if (!c) return;
  let rows = [];
  async function load() { try { rows = await A.api("/api/admin/categories"); draw(); } catch (e) { A.err(e); } }
  function draw() {
    U.$("#top-actions").innerHTML = '<button class="btn btn-sm" id="add">+ Add category</button>'; U.$("#add").onclick = () => form();
    c.innerHTML = `<div class="box">${A.table([["Image", (r) => (U.safeUrl(r.image_url) ? `<img src="${U.esc(r.image_url)}" alt="" style="width:46px;height:46px;border-radius:8px;object-fit:cover">` : "—")], ["Name", (r) => `<b>${U.esc(r.name)}</b><br><small>${U.esc(r.description || "")}</small>`],
      ["Products", (r) => r.product_count], ["Order", (r) => r.sort_order], ["Status", (r) => A.badge(r.is_active ? "ACTIVE" : "CANCELLED").replace("CANCELLED", "HIDDEN")],
      ["", (r) => `<div class="actions"><button class="btn btn-sm btn-outline" data-e="${r.id}">Edit</button><button class="btn btn-sm btn-outline" data-t="${r.id}">${r.is_active ? "Deactivate" : "Activate"}</button><button class="btn btn-sm btn-bad" data-d="${r.id}">Delete</button></div>`]], rows)}</div>`;
    U.$$("[data-e]", c).forEach((b) => (b.onclick = () => form(rows.find((r) => r.id == b.dataset.e))));
    U.$$("[data-t]", c).forEach((b) => (b.onclick = async () => { const r = rows.find((x) => x.id == b.dataset.t); try { await A.api("/api/admin/categories/" + r.id, { method: "PUT", body: { is_active: !r.is_active } }); load(); } catch (e) { A.err(e); } }));
    U.$$("[data-d]", c).forEach((b) => (b.onclick = async () => { if (!confirm("Delete this category?")) return; try { await A.api("/api/admin/categories/" + b.dataset.d, { method: "DELETE" }); U.toast("Deleted", "ok"); load(); } catch (e) { A.err(e); } }));
  }
  function form(r) {
    r = r || {};
    A.modal(`<h2>${r.id ? "Edit" : "Add"} category</h2><form id="cf" style="margin-top:12px"><div class="field"><label>Name</label><input id="n" required maxlength="120" value="${U.esc(r.name || "")}"></div>
      <div class="field"><label>Description</label><input id="d" maxlength="255" value="${U.esc(r.description || "")}"></div><div class="field"><label>Sort order</label><input id="s" type="number" value="${r.sort_order || 0}"></div>
      <div class="field"><label>Image</label><input id="img" type="file" accept="image/*"><input id="iu" type="hidden" value="${U.esc(r.image_url || "")}"></div><button class="btn btn-block">Save</button></form>`);
    U.$("#cf").onsubmit = async (e) => {
      e.preventDefault();
      try {
        let url = U.$("#iu").value; const f = U.$("#img").files[0];
        if (f) { const fd = new FormData(); fd.append("file", f); url = (await A.api("/api/admin/upload", { method: "POST", form: fd })).url; }
        const body = { name: U.$("#n").value, description: U.$("#d").value, sort_order: +U.$("#s").value, image_url: url || null };
        await A.api(r.id ? "/api/admin/categories/" + r.id : "/api/admin/categories", { method: r.id ? "PUT" : "POST", body });
        A.closeModal(); load();
      } catch (e2) { A.err(e2); }
    };
  }
  load();
})();
