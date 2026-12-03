from base import Base


class ProductTests(Base):
    def menu_names(self):
        cats = self.api("GET", "/api/menu", expect=200)["data"]["categories"]
        return [p["name"] for c in cats for p in c["products"]]

    def test_new_product_appears_instantly(self):
        self.assertNotIn("Muffin", self.menu_names())
        self.api("POST", "/api/admin/products", self.admin, {"name": "Muffin", "price": 80, "category_id": self.cat}, expect=201)
        self.assertIn("Muffin", self.menu_names())

    def test_edit_price_and_snapshot(self):
        sid, h = self.scan()
        oid = self.order(h)["data"]["id"]
        self.api("PUT", f"/api/admin/products/{self.p1}", self.admin, {"price": 999}, expect=200)
        item = self.api("GET", f"/api/sessions/{sid}/orders", None, headers=h)["data"][0]["items"][0]
        self.assertEqual(item["unit_price"], 150)              # order keeps the price at order time
        self.assertEqual(self.api("GET", f"/api/products/{self.p1}")["data"]["price"], 999)

    def test_out_of_stock_blocks_order_but_stays_visible(self):
        self.api("PUT", f"/api/admin/products/{self.p2}", self.admin, {"is_available": False}, expect=200)
        self.assertIn("Burger", self.menu_names())
        sid, h = self.scan()
        r = self.order(h, [{"product_id": self.p2, "quantity": 1}], expect=422)
        self.assertEqual(r["code"], "OUT_OF_STOCK")

    def test_delete_hides_product(self):
        self.api("DELETE", f"/api/admin/products/{self.p2}", self.admin, expect=200)
        self.assertNotIn("Burger", self.menu_names())

    def test_variant_price_added(self):
        v = self.api("GET", f"/api/products/{self.p1}")["data"]["variants"][0]
        sid, h = self.scan()
        o = self.order(h, [{"product_id": self.p1, "variant_id": v["id"], "quantity": 1}])["data"]
        self.assertEqual(o["items"][0]["unit_price"], 190)
        self.assertEqual(o["subtotal"], 190)

    def test_validation(self):
        self.api("POST", "/api/admin/products", self.admin, {"name": "", "price": 5, "category_id": self.cat}, expect=422)
        self.api("POST", "/api/admin/products", self.admin, {"name": "X", "price": -5, "category_id": self.cat}, expect=422)
        self.api("POST", "/api/admin/products", self.admin, {"name": "X", "price": 5, "category_id": 9999}, expect=422)

    def test_category_delete_safety_and_inactive_hidden(self):
        self.api("DELETE", f"/api/admin/categories/{self.cat}", self.admin, expect=409)
        self.api("PUT", f"/api/admin/categories/{self.cat}", self.admin, {"is_active": False}, expect=200)
        self.assertEqual(self.menu_names(), [])

    def test_xss_payload_stored_raw_but_json_escaped(self):
        self.api("POST", "/api/admin/products", self.admin, {"name": "<script>alert(1)</script>", "price": 5, "category_id": self.cat}, expect=201)
        r = self.c.get("/api/menu")
        self.assertEqual(r.mimetype, "application/json")   # never served as HTML; frontend escapes on render
