from base import Base
from extensions import db


class OrderTests(Base):
    def test_qr_verification(self):
        t1 = self.tables["01"]
        r = self.api("GET", f"/api/tables/verify/{t1['qr_token']}", expect=200)["data"]
        self.assertEqual(r["table"]["number"], "01")
        self.api("GET", "/api/tables/verify/not-a-real-token", expect=404)

    def test_tables_get_separate_sessions_and_same_table_shares(self):
        s1, h1 = self.scan("01"); s2, h2 = self.scan("02"); s1b, h1b = self.scan("01")
        self.assertNotEqual(s1, s2)
        self.assertEqual(s1, s1b)                      # second customer joins same session
        self.assertNotEqual(h1["X-Session-Token"], h1b["X-Session-Token"])

    def test_inactive_table_rejected(self):
        self.api("PUT", f"/api/admin/tables/{self.tables['02']['id']}", self.admin, {"is_active": False}, expect=200)
        self.api("POST", "/api/sessions/join", None, {"table_token": self.tables["02"]["qr_token"]}, expect=403)

    def test_cannot_use_other_session(self):
        s1, h1 = self.scan("01"); s2, h2 = self.scan("02")
        self.api("GET", f"/api/sessions/{s2}/orders", None, headers=h1, expect=403)
        self.api("POST", "/api/orders", None, {"items": [{"product_id": self.p1, "quantity": 1}]}, expect=401)

    def test_multiple_orders_one_session_and_numbers(self):
        sid, h = self.scan()
        a = self.order(h)["data"]; b = self.order(h, [{"product_id": self.p2, "quantity": 1}])["data"]
        self.assertEqual(a["order_number"], 1001); self.assertEqual(b["order_number"], 1002)
        self.assertEqual(len(self.api("GET", f"/api/sessions/{sid}/orders", None, headers=h)["data"]), 2)

    def test_server_ignores_client_prices(self):
        sid, h = self.scan()
        o = self.api("POST", "/api/orders", None, {"items": [{"product_id": self.p1, "quantity": 1, "price": 1, "unit_price": 1}]}, headers=h, expect=201)["data"]
        self.assertEqual(o["subtotal"], 150)

    def test_quantity_validation(self):
        sid, h = self.scan()
        self.order(h, [{"product_id": self.p1, "quantity": 0}], expect=422)
        self.order(h, [{"product_id": self.p1, "quantity": 500}], expect=422)
        self.order(h, [], expect=422)

    def test_item_level_status_flow_and_notifications(self):
        sid, h = self.scan()
        o = self.order(h, [{"product_id": self.p1, "quantity": 1}, {"product_id": self.p2, "quantity": 1}])["data"]
        self.api("POST", f"/api/admin/orders/{o['id']}/accept", self.chef, expect=200)
        i1, i2 = [i["id"] for i in o["items"]]
        self.api("PUT", f"/api/admin/order-items/{i1}/status", self.chef, {"status": "PREPARING"}, expect=200)
        self.api("PUT", f"/api/admin/order-items/{i1}/status", self.chef, {"status": "READY"}, expect=200)
        cur = self.api("GET", f"/api/sessions/{sid}/orders", None, headers=h)["data"][0]
        self.assertEqual([i["status"] for i in cur["items"]], ["READY", "ACCEPTED"])      # items tracked separately
        self.assertEqual(cur["status"], "PREPARING")
        self.api("PUT", f"/api/admin/order-items/{i1}/status", self.chef, {"status": "ACCEPTED"}, expect=409)   # no going backwards
        types = [n["type"] for n in self.api("GET", "/api/customer/notifications", None, headers=h)["data"]["notifications"]]
        for t in ("order_placed", "order_accepted", "order_preparing", "item_ready"):
            self.assertIn(t, types)
        self.assertNotIn("order_ready", types)                                          # not all items ready yet
        self.api("PUT", f"/api/admin/order-items/{i2}/status", self.chef, {"status": "PREPARING"}, expect=200)
        self.api("PUT", f"/api/admin/order-items/{i2}/status", self.chef, {"status": "READY"}, expect=200)
        msgs = [n["message"] for n in self.api("GET", "/api/customer/notifications", None, headers=h)["data"]["notifications"]]
        self.assertTrue(any("is ready! Please collect it." in m for m in msgs))

    def test_reject_with_reason_notifies_and_blocks_billing(self):
        sid, h = self.scan()
        o = self.order(h)["data"]
        self.api("POST", f"/api/admin/orders/{o['id']}/reject", self.chef, {}, expect=422)    # reason mandatory
        self.api("POST", f"/api/admin/orders/{o['id']}/reject", self.chef, {"reason": "Machine broken"}, expect=200)
        n = self.api("GET", "/api/customer/notifications", None, headers=h)["data"]["notifications"]
        self.assertTrue(any("Machine broken" in x["message"] for x in n))
        self.assertIsNone(db.one("SELECT billing_due_at FROM table_sessions WHERE id=%s", (sid,))["billing_due_at"])

    def test_notifications_persist_and_mark_read(self):
        sid, h = self.scan(); self.order(h)
        r = self.api("GET", "/api/customer/notifications", None, headers=h)["data"]
        self.assertEqual(r["unread"], 1)
        self.api("POST", "/api/customer/notifications/read", None, {}, headers=h, expect=200)
        self.assertEqual(self.api("GET", "/api/customer/notifications", None, headers=h)["data"]["unread"], 0)

    def test_admin_notified_of_new_order(self):
        sid, h = self.scan("02"); self.order(h)
        n = self.api("GET", "/api/admin/notifications", self.admin)["data"]
        self.assertTrue(any(x["type"] == "new_order" for x in n))

    def test_one_open_session_per_table_constraint(self):
        from extensions import db
        self.scan("01")
        t = self.tables["01"]["id"]
        with self.assertRaises(db.IntegrityError):
            db.execute("INSERT INTO table_sessions(table_id,status,active_key,opened_at) VALUES (%s,'ACTIVE',%s,'2026-01-01 00:00:00')", (t, t))
