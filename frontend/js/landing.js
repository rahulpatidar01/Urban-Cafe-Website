/* Landing page: live menu preview, dynamic offer banner, contact form, nav behaviour. */
(function () {
  const U = window.UC; let cats = [], active = "all";
  U.$("#nav-toggle").onclick = () => U.$("#nav-links").classList.toggle("open");
  U.$$("#nav-links a").forEach((a) => (a.onclick = () => U.$("#nav-links").classList.remove("open")));
  const top = U.$("#to-top"); window.addEventListener("scroll", () => (top.style.display = scrollY > 500 ? "block" : "none")); top.onclick = () => scrollTo({ top: 0 });
  if (U.getSession()) U.$("#track-link").style.display = "";

  function render() {
    const ps = cats.filter((c) => active === "all" || String(c.id) === active).flatMap((c) => c.products).slice(0, active === "all" ? 6 : 12);
    U.$("#home-menu").innerHTML = ps.length ? ps.map((p) => `<article class="card"><div class="ph" style="position:relative">${U.safeUrl(p.image_url) ? `<img loading="lazy" src="${U.esc(p.image_url)}" alt="${U.esc(p.name)}">` : "☕"}${p.is_available ? "" : '<div class="oos">Out of stock</div>'}</div>
      <div class="body"><h3>${U.esc(p.name)}</h3><p class="desc">${U.esc(p.description || "")}</p><div class="row"><span class="price">${U.money(p.price)}</span>
      ${p.is_available ? `<a class="btn btn-sm" href="menu.html?p=${p.id}">Order Now</a>` : '<span class="badge">Sold out</span>'}</div></div></article>`).join("") : '<div class="empty">Menu is being updated. Please check back soon.</div>';
  }
  async function init() {
    try {
      const d = await U.api("/api/menu"); cats = d.categories;
      U.$("#home-chips").innerHTML = `<button class="chip active" data-c="all">All</button>` + cats.map((c) => `<button class="chip" data-c="${c.id}">${U.esc(c.name)}</button>`).join("");
      U.$$("#home-chips .chip").forEach((b) => (b.onclick = () => { active = b.dataset.c; U.$$("#home-chips .chip").forEach((x) => x.classList.toggle("active", x === b)); render(); }));
      render();
      const o = d.online_offers[0];
      if (o) { U.$("#promo").style.display = ""; U.$("#promo").textContent = "🎉 Enjoy " + (o.discount_type === "PERCENT" ? Number(o.discount_value) + "% off" : U.money(o.discount_value) + " off") + " when you pay online!" + (o.min_order_value > 0 ? " (on bills above " + U.money(o.min_order_value) + ")" : ""); }
      const c = d.cafe; if (c.cafe_address) U.$("#c-addr").textContent = c.cafe_address;
      if (c.cafe_phone) { U.$("#c-phone").textContent = c.cafe_phone; U.$("#c-phone").href = "tel:" + c.cafe_phone.replace(/[^+\d]/g, ""); }
      if (c.cafe_email) { U.$("#c-mail").textContent = c.cafe_email; U.$("#c-mail").href = "mailto:" + c.cafe_email; }
    } catch (e) { U.$("#home-menu").innerHTML = '<div class="empty">Could not load the menu right now.</div>'; }
  }
  U.$("#contact-form").onsubmit = async (e) => {
    e.preventDefault(); const out = U.$("#cf-out"), btn = e.target.querySelector("button"); btn.disabled = true;
    try {
      const r = await U.api("/api/contact", { method: "POST", body: { name: U.$("#cf-name").value, email: U.$("#cf-email").value, subject: U.$("#cf-sub").value, message: U.$("#cf-msg").value } });
      out.innerHTML = `<div class="banner ok">${U.esc(r.message)}</div>`; e.target.reset();
    } catch (err) { out.innerHTML = `<div class="banner err">${U.esc(err.message)}</div>`; } finally { btn.disabled = false; }
  };
  init();
})();
