/* Menu page: loads the live menu from the API, search, category filter, product modal with variants. */
(function () {
  const U = window.UC;
  let cats = [], active = "all", q = "", cafe = {}, current = null, variant = null, qty = 1;

  function card(p) {
    const img = U.safeUrl(p.image_url);
    const minVar = p.variants.length ? "from " : "";
    return `<article class="card" data-id="${p.id}"><div class="ph" style="position:relative">${img ? `<img loading="lazy" src="${U.esc(img)}" alt="${U.esc(p.name)}">` : "☕"}${p.is_available ? "" : '<div class="oos">Out of stock</div>'}</div>
      <div class="body"><h3><span>${U.esc(p.name)}</span><span class="veg ${p.is_veg ? "" : "nonveg"}" title="${p.is_veg ? "Veg" : "Non-veg"}"></span></h3>
      <p class="desc">${U.esc(p.description || "")}</p>
      <div class="row"><span class="price">${minVar}${U.money(p.price)}</span><button class="btn btn-sm" ${p.is_available ? "" : "disabled"} data-add="${p.id}">${p.is_available ? "Add" : "Sold out"}</button></div></div></article>`;
  }
  function render() {
    const host = U.$("#menu-root"); const term = q.trim().toLowerCase();
    const blocks = cats.filter((c) => active === "all" || String(c.id) === active).map((c) => {
      const ps = c.products.filter((p) => !term || (p.name + " " + (p.description || "")).toLowerCase().includes(term));
      return ps.length ? `<h2 class="cat-title" id="cat-${c.id}">${U.esc(c.name)}</h2><div class="grid">${ps.map(card).join("")}</div>` : "";
    }).join("");
    host.innerHTML = blocks || '<div class="empty">No items match your search.</div>';
    U.$$("[data-add]", host).forEach((b) => (b.onclick = (e) => { e.stopPropagation(); open(+b.dataset.add); }));
    U.$$(".card", host).forEach((c) => (c.onclick = () => open(+c.dataset.id)));
  }
  function chips() {
    U.$("#chips").innerHTML = `<button class="chip ${active === "all" ? "active" : ""}" data-c="all">All</button>` +
      cats.map((c) => `<button class="chip ${active === String(c.id) ? "active" : ""}" data-c="${c.id}">${U.esc(c.name)}</button>`).join("");
    U.$$("#chips .chip").forEach((b) => (b.onclick = () => { active = b.dataset.c; chips(); render(); }));
  }
  function find(id) { for (const c of cats) { const p = c.products.find((x) => x.id === id); if (p) return p; } }

  function open(id) {
    const p = find(id); if (!p || !p.is_available) return;
    current = p; qty = 1; variant = p.variants.length ? p.variants[0] : null;
    const img = U.safeUrl(p.image_url);
    U.$("#pm-body").innerHTML = `${img ? `<img class="modal-img" src="${U.esc(img)}" alt="">` : ""}
      <h2 style="color:var(--brown)">${U.esc(p.name)} <span class="veg ${p.is_veg ? "" : "nonveg"}"></span></h2>
      <p style="color:var(--muted);margin:6px 0 10px">${U.esc(p.description || "")}</p>
      ${p.variants.length ? `<h4>Choose an option</h4><div id="pm-vars">${p.variants.map((v, i) => `<label class="opt ${i === 0 ? "sel" : ""}"><span><input type="radio" name="var" value="${v.id}" ${i === 0 ? "checked" : ""}>${U.esc(v.name)}</span><span>${v.extra_price > 0 ? "+" + U.money(v.extra_price) : "Included"}</span></label>`).join("")}</div>` : ""}
      <div class="field" style="margin-top:12px"><label for="pm-note">Special instructions (optional)</label><input id="pm-note" maxlength="300" placeholder="e.g. less sugar, extra hot"></div>
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;margin-top:8px">
        <div class="qty"><button id="pm-minus" aria-label="Less">−</button><span id="pm-qty">1</span><button id="pm-plus" aria-label="More">+</button></div>
        <button class="btn" id="pm-add">Add to cart · <span id="pm-total"></span></button></div>`;
    const total = () => { U.$("#pm-total").textContent = U.money((+p.price + (variant ? +variant.extra_price : 0)) * qty); U.$("#pm-qty").textContent = qty; };
    total();
    U.$$("#pm-vars input").forEach((r) => (r.onchange = () => { variant = p.variants.find((v) => v.id === +r.value); U.$$("#pm-vars .opt").forEach((o) => o.classList.toggle("sel", o.contains(r) && r.checked)); total(); }));
    U.$("#pm-minus").onclick = () => { qty = Math.max(1, qty - 1); total(); };
    U.$("#pm-plus").onclick = () => { qty = Math.min(20, qty + 1); total(); };
    U.$("#pm-add").onclick = () => {
      U.cart.add({ product_id: p.id, variant_id: variant ? variant.id : null, name: p.name, variant_name: variant ? variant.name : null,
        unit_price: +p.price + (variant ? +variant.extra_price : 0), qty, instructions: U.$("#pm-note").value.trim(), image: U.safeUrl(p.image_url) });
      U.$("#pm-overlay").classList.remove("open"); U.toast(p.name + " added to cart", "ok");
    };
    U.$("#pm-overlay").classList.add("open");
  }

  function bar() {
    const n = U.cart.count(), b = U.$("#cart-bar");
    b.classList.toggle("show", n > 0); document.body.classList.toggle("has-bar", n > 0);
    U.$("#cart-bar-text").textContent = n + (n === 1 ? " item" : " items") + " · " + U.money(U.cart.subtotal());
  }

  U.initMenu = async () => {
    const s = await U.initTable();
    if (U.invalidQr) U.$("#table-note").innerHTML = `<div class="banner err">${U.esc(U.invalidQr)} Please scan the QR code on your table again.</div>`;
    else if (!s) U.$("#table-note").innerHTML = '<div class="banner">You are browsing the menu. To place an order, please scan the QR code on your table.</div>';
    else if (U.sessionStatus && U.sessionStatus.status === "BILLED") U.$("#table-note").innerHTML = '<div class="banner">Your bill is already generated but not paid yet. Want something more? Just add items and order - they will be added to the <b>same bill</b>. <a href="bill.html"><b>View bill</b></a></div>';
    U.renderHeader("menu");
    try {
      const d = await U.api("/api/menu"); cats = d.categories; cafe = d.cafe;
      U.$("#loading").remove(); chips(); render();
      const pid = new URLSearchParams(location.search).get("p"); if (pid) open(+pid);
    } catch (e) { U.$("#menu-root").innerHTML = `<div class="banner err">Could not load the menu: ${U.esc(e.message)}</div>`; }
    U.$("#search").oninput = (e) => { q = e.target.value; render(); };
    U.$("#pm-close").onclick = () => U.$("#pm-overlay").classList.remove("open");
    U.$("#pm-overlay").onclick = (e) => { if (e.target.id === "pm-overlay") e.target.classList.remove("open"); };
    U.on("cart", bar); bar();
    if (s) { U.connectSocket(); U.initNotifications(); }
    setInterval(async () => { try { const d = await U.api("/api/menu"); cats = d.categories; render(); } catch (e) {} }, 60000); // pick up admin changes
  };
})();
