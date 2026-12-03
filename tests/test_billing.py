from decimal import Decimal

from base import Base
from extensions import db
from services import billing_service as bs, order_service


class BillingTests(Base):
    def test_discount_example_from_brief(self):
        offer = {"discount_type": "PERCENT", "discount_value": 10, "max_discount": 100}
        a = bs.calculate_amounts(1000, 5, offer)
        self.assertEqual((a["tax_amount"], a["total_amount"], a["discount_amount"], a["payable_amount"]),
                         (Decimal("50.00"), Decimal("1050.00"), Decimal("100.00"), Decimal("950.00")))
        a = bs.calculate_amounts(1000, 5, None)
        self.assertEqual(a["payable_amount"], Decimal("1050.00"))

    def test_discount_limits(self):
        fixed = {"discount_type": "FIXED", "discount_value": 5000, "max_discount": None}
        self.assertEqual(bs.calculate_amounts(100, 5, fixed)["payable_amount"], Decimal("0.00"))   # never below zero
        pct = {"discount_type": "PERCENT", "discount_value": 10, "max_discount": None}
        self.assertEqual(bs.calculate_amounts(200, 5, pct)["discount_amount"], Decimal("21.00"))
        before = bs.calculate_amounts(1000, 5, {"discount_type": "PERCENT", "discount_value": 10, "max_discount": None}, before_tax=True)
        self.assertEqual(before["payable_amount"], Decimal("945.00"))  # (1000-100)*1.05

    def test_countdown_starts_only_when_all_served_and_resets_on_new_order(self):
        sid, h = self.scan()
        o1 = self.order(h)["data"]
        self.serve_order(o1["id"])
        due = db.one("SELECT billing_due_at, status FROM table_sessions WHERE id=%s", (sid,))
        self.assertIsNotNone(due["billing_due_at"])                      # countdown running
        o2 = self.order(h, [{"product_id": self.p2, "quantity": 1}])["data"]    # more food ordered during grace period
        self.assertIsNone(db.one("SELECT billing_due_at FROM table_sessions WHERE id=%s", (sid,))["billing_due_at"])   # reset
        self.assertEqual(bs.process_due_sessions(), [])
        self.serve_order(o2["id"])
        self.assertIsNotNone(db.one("SELECT billing_due_at FROM table_sessions WHERE id=%s", (sid,))["billing_due_at"])  # restarted
        self.assertEqual(bs.process_due_sessions(), [])                  # not expired yet -> no bill
        self.make_due(sid)
        self.assertEqual(bs.process_due_sessions(), [sid])
        b = self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h, expect=200)["data"]
        self.assertEqual(b["order_numbers"], [1001, 1002])               # ONE bill containing both orders
        self.assertEqual(b["subtotal"], 500)                              # 2*150 + 200
        self.assertEqual(b["tax_amount"], 25); self.assertEqual(b["total_amount"], 525)
        self.assertEqual(len(b["items"]), 2)
        self.assertTrue(b["bill_number"].startswith("UC-"))

    def test_no_bill_while_any_item_unserved(self):
        sid, h = self.scan()
        o = self.order(h, [{"product_id": self.p1, "quantity": 1}, {"product_id": self.p2, "quantity": 1}])["data"]
        self.api("POST", f"/api/admin/orders/{o['id']}/accept", self.chef)
        i1 = o["items"][0]["id"]
        for st in ("PREPARING", "READY", "SERVED"):
            self.api("PUT", f"/api/admin/order-items/{i1}/status", self.chef, {"status": st}, expect=200)
        self.assertIsNone(db.one("SELECT billing_due_at FROM table_sessions WHERE id=%s", (sid,))["billing_due_at"])
        self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h, expect=404)

    def test_session_locked_after_bill_and_no_duplicate_bill(self):
        sid, h, b = self.bill_ready()
        self.assertIsNone(bs.generate_bill(sid))                          # already billed -> never a second bill
        self.assertEqual(db.scalar("SELECT COUNT(*) FROM bills WHERE session_id=%s", (sid,)), 1)
        self.assertEqual(self.api("GET", f"/api/sessions/{sid}/status", None, headers=h)["data"]["status"], "BILLED")
        # Ordering more after the bill (unpaid) re-opens the session; the SAME bill is regenerated later (no 2nd bill)
        self.order(h, expect=201)
        self.assertEqual(self.api("GET", f"/api/sessions/{sid}/status", None, headers=h)["data"]["status"], "ACTIVE")
        self.assertEqual(db.scalar("SELECT COUNT(*) FROM bills WHERE session_id=%s", (sid,)), 1)

    def test_zero_grace_generates_immediately(self):
        self.api("PUT", "/api/admin/settings", self.admin, {"grace_period_seconds": 0}, expect=200)
        sid, h = self.scan(); o = self.order(h)["data"]
        self.serve_order(o["id"])
        self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h, expect=200)

    def test_grace_is_admin_configurable(self):
        self.api("PUT", "/api/admin/settings", self.admin, {"grace_period_seconds": 300, "tax_percent": 18}, expect=200)
        sid, h = self.scan(); o = self.order(h)["data"]; self.serve_order(o["id"])
        st = self.api("GET", f"/api/sessions/{sid}/status", None, headers=h)["data"]
        self.assertEqual(st["grace_period_seconds"], 300)
        self.make_due(sid); bs.process_due_sessions()
        b = self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h)["data"]
        self.assertEqual(b["tax_percent"], 18); self.assertEqual(b["tax_amount"], 54)

    def test_historical_bill_immutable_when_menu_and_settings_change(self):
        sid, h, b = self.bill_ready()
        self.api("PUT", f"/api/admin/products/{self.p1}", self.admin, {"price": 1, "name": "Renamed"}, expect=200)
        self.api("PUT", "/api/admin/settings", self.admin, {"tax_percent": 28}, expect=200)
        b2 = self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h)["data"]
        self.assertEqual(b2["items"][0]["product_name"], "Cappuccino")
        self.assertEqual(b2["items"][0]["unit_price"], 150); self.assertEqual(b2["total_amount"], b["total_amount"])

    def test_offer_changes_do_not_alter_generated_bill(self):
        oid = self.api("POST", "/api/admin/offers", self.admin, {"name": "10%", "discount_type": "PERCENT", "discount_value": 10,
                       "min_order_value": 200, "max_discount": 100}, expect=201)["data"]["id"]
        sid, h, b = self.bill_ready()
        self.assertEqual(b["online_preview"]["discount_amount"], 31.5)       # 10% of 315
        self.api("PUT", f"/api/admin/offers/{oid}", self.admin, {"discount_value": 50}, expect=200)
        self.assertEqual(self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h)["data"]["total_amount"], 315)

    def test_offer_minimum_and_expiry(self):
        self.api("POST", "/api/admin/offers", self.admin, {"name": "Big", "discount_type": "PERCENT", "discount_value": 10, "min_order_value": 5000}, expect=201)
        self.api("POST", "/api/admin/offers", self.admin, {"name": "Old", "discount_type": "PERCENT", "discount_value": 50,
                 "valid_from": "2020-01-01T00:00:00Z", "valid_until": "2020-02-01T00:00:00Z"}, expect=201)
        self.assertIsNone(bs.find_offer(1050, "ONLINE"))
        self.api("POST", "/api/admin/offers", self.admin, {"name": "Bad", "discount_type": "PERCENT", "discount_value": 500}, expect=422)

    def test_offer_not_applied_to_cash_when_online_only(self):
        self.api("POST", "/api/admin/offers", self.admin, {"name": "On", "discount_type": "PERCENT", "discount_value": 10, "online_only": True}, expect=201)
        self.assertIsNotNone(bs.find_offer(500, "ONLINE")); self.assertIsNone(bs.find_offer(500, "CASH"))

    def test_item_cancel_excluded_from_bill(self):
        sid, h = self.scan()
        o = self.order(h, [{"product_id": self.p1, "quantity": 1}, {"product_id": self.p2, "quantity": 1}])["data"]
        self.api("POST", f"/api/admin/orders/{o['id']}/accept", self.chef)
        self.api("PUT", f"/api/admin/order-items/{o['items'][1]['id']}/status", self.chef, {"status": "CANCELLED", "reason": "Out of buns"}, expect=200)
        i = o["items"][0]["id"]
        for st in ("PREPARING", "READY", "SERVED"):
            self.api("PUT", f"/api/admin/order-items/{i}/status", self.chef, {"status": st}, expect=200)
        self.make_due(sid); bs.process_due_sessions()
        b = self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h)["data"]
        self.assertEqual([x["product_name"] for x in b["items"]], ["Cappuccino"])

    def test_reopen_and_regenerate_same_bill_with_new_order(self):
        """Feature: items served -> bill; customer wants more -> staff reopens -> new order -> ONE updated bill."""
        sid, h, b = self.bill_ready()
        self.api("POST", f"/api/admin/sessions/{sid}/reopen", self.cashier, {"reason": "wants dessert"}, expect=200)
        self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h, expect=404)
        o = self.order(h, [{"product_id": self.p2, "quantity": 1}])["data"]
        self.serve_order(o["id"]); self.make_due(sid); bs.process_due_sessions()
        b2 = self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h, expect=200)["data"]
        self.assertEqual(b2["id"], b["id"]); self.assertEqual(b2["revision"], 2); self.assertEqual(b2["bill_number"], b["bill_number"])
        self.assertEqual(b2["order_numbers"], [1001, 1002]); self.assertEqual(b2["subtotal"], 500)
        self.assertEqual(db.scalar("SELECT COUNT(*) FROM bills"), 1)
