import json

from base import Base
from extensions import db
from services import billing_service as bs


class PaymentTests(Base):
    def setUp(self):
        super().setUp()
        self.api("POST", "/api/admin/offers", self.admin, {"name": "10% online", "discount_type": "PERCENT", "discount_value": 10,
                 "min_order_value": 200, "max_discount": 100}, expect=201)
        self.fake_rz_order()

    # ---------------------------------------------------------------- cash
    def test_cash_flow_stays_pending_until_staff_confirms(self):
        sid, h, b = self.bill_ready()
        p = self.api("POST", "/api/payments/create", None, {"method": "CASH"}, headers=h, expect=201)["data"]
        self.assertEqual(p["amount"], 315)                                    # full amount, no online discount
        bill = self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h)["data"]
        self.assertEqual(bill["status"], "CASH_PENDING")
        self.assertEqual(db.one("SELECT status FROM table_sessions WHERE id=%s", (sid,))["status"], "BILLED")  # not closed yet
        self.api("POST", "/api/payments/cash/confirm", self.chef, {"bill_id": b["id"]}, expect=403)
        self.api("POST", "/api/payments/cash/confirm", None, {"bill_id": b["id"]}, expect=401)
        self.api("POST", "/api/payments/cash/confirm", self.cashier, {"bill_id": b["id"]}, expect=200)
        bill = self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h)["data"]
        self.assertEqual((bill["status"], bill["payment_method"], bill["payable_amount"]), ("PAID", "CASH", 315))
        self.assertEqual(db.one("SELECT status FROM table_sessions WHERE id=%s", (sid,))["status"], "CLOSED")
        self.api("POST", "/api/payments/cash/confirm", self.cashier, {"bill_id": b["id"]}, expect=409)   # no double confirm
        # next customer gets a brand-new session
        sid2, h2 = self.scan("01")
        self.assertNotEqual(sid, sid2)
        self.assertEqual(self.api("GET", f"/api/sessions/{sid2}/orders", None, headers=h2)["data"], [])
        # receipt still viewable with old token; new orders rejected
        self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h, expect=200)
        self.order(h, expect=409)
        types = [n["type"] for n in self.api("GET", "/api/customer/notifications", None, headers=h)["data"]["notifications"]]
        self.assertIn("payment_success", types); self.assertIn("bill_generated", types)

    def test_confirm_cash_requires_customer_choice(self):
        sid, h, b = self.bill_ready()
        self.api("POST", "/api/payments/cash/confirm", self.admin, {"bill_id": b["id"]}, expect=409)

    def test_cannot_pay_before_bill(self):
        sid, h = self.scan(); self.order(h)
        self.api("POST", "/api/payments/create", None, {"method": "CASH"}, headers=h, expect=409)

    # -------------------------------------------------------------- online
    def create_online(self, h):
        return self.api("POST", "/api/payments/create", None, {"method": "ONLINE"}, headers=h, expect=201)["data"]

    def test_online_amount_is_calculated_on_server(self):
        sid, h, b = self.bill_ready()
        p = self.create_online(h)
        self.assertEqual(p["amount"], 283.5); self.assertEqual(p["discount_amount"], 31.5); self.assertEqual(p["amount_paise"], 28350)
        self.assertNotIn("key_secret", json.dumps(p)); self.assertEqual(p["key_id"], "rzp_test_dummy")
        bill = self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h)["data"]
        self.assertEqual((bill["discount_amount"], bill["payable_amount"], bill["total_amount"]), (31.5, 283.5, 315))

    def test_verify_requires_valid_signature(self):
        sid, h, b = self.bill_ready()
        p = self.create_online(h)
        body = {"razorpay_order_id": p["razorpay_order_id"], "razorpay_payment_id": "pay_X1", "razorpay_signature": "forged"}
        self.api("POST", "/api/payments/verify", None, body, headers=h, expect=400)
        self.assertEqual(self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h)["data"]["status"], "UNPAID")   # frontend claim alone is worthless
        body["razorpay_signature"] = self.sig(p["razorpay_order_id"], "pay_X1")
        self.api("POST", "/api/payments/verify", None, body, headers=h, expect=200)
        bill = self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h)["data"]
        self.assertEqual((bill["status"], bill["payment_method"], bill["payable_amount"], bill["discount_amount"]), ("PAID", "ONLINE", 283.5, 31.5))
        self.assertEqual(db.one("SELECT status FROM table_sessions WHERE id=%s", (sid,))["status"], "CLOSED")
        self.api("POST", "/api/payments/verify", None, body, headers=h, expect=200)    # replay is idempotent
        self.assertEqual(db.scalar("SELECT COUNT(*) FROM payments WHERE status='SUCCESS'"), 1)

    def test_webhook_signature_idempotency_and_settlement(self):
        sid, h, b = self.bill_ready()
        p = self.create_online(h)
        self.assertEqual(self.webhook("payment.captured", p["razorpay_order_id"], "pay_W1", 28350, "evt1", bad_sig=True).status_code, 400)
        self.assertEqual(self.webhook("payment.captured", p["razorpay_order_id"], "pay_W1", 28350, "evt1").status_code, 200)
        r = self.webhook("payment.captured", p["razorpay_order_id"], "pay_W1", 28350, "evt1")       # Razorpay retries
        self.assertEqual(r.get_json()["data"]["status"], "duplicate_ignored")
        self.assertEqual(self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h)["data"]["status"], "PAID")
        self.assertEqual(db.scalar("SELECT COUNT(*) FROM payments WHERE status='SUCCESS'"), 1)
        # verify arriving after webhook must not double-settle
        body = {"razorpay_order_id": p["razorpay_order_id"], "razorpay_payment_id": "pay_W1", "razorpay_signature": self.sig(p["razorpay_order_id"], "pay_W1")}
        self.api("POST", "/api/payments/verify", None, body, headers=h, expect=200)
        self.assertEqual(db.scalar("SELECT COUNT(*) FROM payments WHERE status='SUCCESS'"), 1)

    def test_webhook_amount_mismatch_not_settled(self):
        sid, h, b = self.bill_ready()
        p = self.create_online(h)
        r = self.webhook("payment.captured", p["razorpay_order_id"], "pay_M1", 100, "evtm")
        self.assertEqual(r.get_json()["data"]["status"], "amount_mismatch")
        self.assertEqual(self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h)["data"]["status"], "UNPAID")

    def test_failed_payment_then_retry_succeeds(self):
        sid, h, b = self.bill_ready()
        p = self.create_online(h)
        self.webhook("payment.failed", p["razorpay_order_id"], "pay_F1", 28350, "evtf", status="failed")
        self.assertEqual(db.one("SELECT status FROM payments WHERE razorpay_order_id=%s", (p["razorpay_order_id"],))["status"], "FAILED")
        msgs = [n["type"] for n in self.api("GET", "/api/customer/notifications", None, headers=h)["data"]["notifications"]]
        self.assertIn("payment_failed", msgs)
        p2 = self.create_online(h)                                           # retry => fresh Razorpay order
        self.assertNotEqual(p["razorpay_order_id"], p2["razorpay_order_id"])
        self.api("POST", "/api/payments/verify", None, {"razorpay_order_id": p2["razorpay_order_id"], "razorpay_payment_id": "pay_F2",
                 "razorpay_signature": self.sig(p2["razorpay_order_id"], "pay_F2")}, headers=h, expect=200)
        self.assertEqual(self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h)["data"]["status"], "PAID")

    def test_double_capture_is_flagged_not_double_settled(self):
        sid, h, b = self.bill_ready()
        p1 = self.create_online(h); p2 = self.create_online(h)               # customer opened checkout twice
        self.webhook("payment.captured", p2["razorpay_order_id"], "pay_D2", 28350, "evtd2")
        self.webhook("payment.captured", p1["razorpay_order_id"], "pay_D1", 28350, "evtd1")   # late capture of the older order
        self.assertEqual(db.scalar("SELECT COUNT(*) FROM payments WHERE status='SUCCESS'"), 1)
        n = self.api("GET", "/api/admin/notifications", self.admin)["data"]
        self.assertTrue(any(x["type"] == "payment_duplicate" for x in n))

    def test_cannot_switch_to_cash_after_paid_and_cash_then_online(self):
        sid, h, b = self.bill_ready()
        self.api("POST", "/api/payments/create", None, {"method": "CASH"}, headers=h, expect=201)
        p = self.create_online(h)                                            # changed mind -> online; cash request cancelled
        self.assertEqual(db.scalar("SELECT COUNT(*) FROM payments WHERE status='CASH_PENDING'"), 0)
        self.api("POST", "/api/payments/verify", None, {"razorpay_order_id": p["razorpay_order_id"], "razorpay_payment_id": "pay_S",
                 "razorpay_signature": self.sig(p["razorpay_order_id"], "pay_S")}, headers=h, expect=200)
        self.api("POST", "/api/payments/create", None, {"method": "CASH"}, headers=h, expect=409)

    def test_customer_cannot_touch_other_sessions_payment(self):
        sid, h, b = self.bill_ready("01")
        p = self.create_online(h)
        s2, h2 = self.scan("02")
        self.api("POST", "/api/payments/verify", None, {"razorpay_order_id": p["razorpay_order_id"], "razorpay_payment_id": "pay_Z",
                 "razorpay_signature": self.sig(p["razorpay_order_id"], "pay_Z")}, headers=h2, expect=404)

    def test_gateway_not_configured(self):
        from flask import current_app
        sid, h, b = self.bill_ready()
        from services import razorpay_client
        razorpay_client.create_order = self._orig
        current_app.config["RAZORPAY_KEY_ID"] = ""
        r = self.api("POST", "/api/payments/create", None, {"method": "ONLINE"}, headers=h, expect=503)
        self.assertEqual(r["code"], "GATEWAY_NOT_CONFIGURED")

    def test_reports_reflect_payments(self):
        sid, h, b = self.bill_ready("01")
        self.api("POST", "/api/payments/create", None, {"method": "CASH"}, headers=h)
        self.api("POST", "/api/payments/cash/confirm", self.cashier, {"bill_id": b["id"]}, expect=200)
        sid2, h2, b2 = self.bill_ready("02")
        p = self.create_online(h2)
        self.api("POST", "/api/payments/verify", None, {"razorpay_order_id": p["razorpay_order_id"], "razorpay_payment_id": "pay_R",
                 "razorpay_signature": self.sig(p["razorpay_order_id"], "pay_R")}, headers=h2, expect=200)
        r = self.api("GET", "/api/admin/reports", self.admin, expect=200)["data"]["summary"]
        self.assertEqual(r["cash_revenue"], 315); self.assertEqual(r["online_revenue"], 283.5)
        self.assertEqual(r["total_sales"], 598.5); self.assertEqual(r["discounts_given"], 31.5); self.assertEqual(r["paid_bills"], 2)
        d = self.api("GET", "/api/admin/dashboard", self.admin)["data"]
        self.assertEqual(d["today_revenue"], 598.5); self.assertEqual(d["online_payments_today"], 1)
        csv = self.api("GET", "/api/admin/reports?format=csv", self.admin)
        self.assertEqual(csv.mimetype, "text/csv")


class DemoPaymentTests(Base):
    """DEMO_PAYMENTS=true: fake checkout for college demos. Must be impossible when the flag is off."""
    def setUp(self):
        super().setUp()
        self.app.config["DEMO_PAYMENTS"] = True
        self.app.config["RAZORPAY_KEY_ID"] = ""; self.app.config["RAZORPAY_KEY_SECRET"] = ""   # no gateway account at all
        self.api("POST", "/api/admin/offers", self.admin, {"name": "10%", "discount_type": "PERCENT", "discount_value": 10, "min_order_value": 200, "max_discount": 100}, expect=201)

    def start(self, h):
        return self.api("POST", "/api/payments/create", None, {"method": "ONLINE"}, headers=h, expect=201)["data"]

    def test_demo_success_settles_with_discount_and_closes_session(self):
        sid, h, b = self.bill_ready()
        p = self.start(h)
        self.assertTrue(p["demo"]); self.assertIsNone(p["key_id"]); self.assertEqual(p["amount"], 283.5)
        self.api("POST", "/api/payments/demo/complete", None, {"payment_id": p["payment_id"], "outcome": "success"}, headers=h, expect=200)
        bill = self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h)["data"]
        self.assertEqual((bill["status"], bill["payment_method"], bill["payable_amount"], bill["discount_amount"]), ("PAID", "ONLINE", 283.5, 31.5))
        self.assertEqual(db.one("SELECT status FROM table_sessions WHERE id=%s", (sid,))["status"], "CLOSED")
        self.api("POST", "/api/payments/demo/complete", None, {"payment_id": p["payment_id"], "outcome": "success"}, headers=h, expect=200)  # idempotent
        self.assertEqual(db.scalar("SELECT COUNT(*) FROM payments WHERE status='SUCCESS'"), 1)

    def test_demo_failure_then_retry(self):
        sid, h, b = self.bill_ready()
        p = self.start(h)
        r = self.api("POST", "/api/payments/demo/complete", None, {"payment_id": p["payment_id"], "outcome": "fail"}, headers=h, expect=200)["data"]
        self.assertEqual(r["status"], "FAILED")
        self.assertEqual(self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h)["data"]["status"], "UNPAID")
        p2 = self.start(h)
        self.api("POST", "/api/payments/demo/complete", None, {"payment_id": p2["payment_id"], "outcome": "success"}, headers=h, expect=200)
        self.assertEqual(self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h)["data"]["status"], "PAID")

    def test_other_table_cannot_complete_my_payment(self):
        sid, h, b = self.bill_ready("01"); p = self.start(h)
        s2, h2 = self.scan("02")
        self.api("POST", "/api/payments/demo/complete", None, {"payment_id": p["payment_id"], "outcome": "success"}, headers=h2, expect=404)

    def test_demo_endpoint_is_dead_when_flag_off(self):
        sid, h, b = self.bill_ready(); p = self.start(h)
        self.app.config["DEMO_PAYMENTS"] = False
        self.api("POST", "/api/payments/demo/complete", None, {"payment_id": p["payment_id"], "outcome": "success"}, headers=h, expect=404)
        self.assertEqual(self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h)["data"]["status"], "UNPAID")
        r = self.api("POST", "/api/payments/create", None, {"method": "ONLINE"}, headers=h, expect=503)   # real mode without keys -> refuses
        self.assertEqual(r["code"], "GATEWAY_NOT_CONFIGURED")

    def test_real_razorpay_payment_cannot_be_completed_via_demo(self):
        self.app.config["DEMO_PAYMENTS"] = False
        self.app.config["RAZORPAY_KEY_ID"] = "rzp_test_dummy"; self.app.config["RAZORPAY_KEY_SECRET"] = "dummy_secret"
        self.fake_rz_order()
        sid, h, b = self.bill_ready(); p = self.start(h)
        self.app.config["DEMO_PAYMENTS"] = True        # even if someone flips the flag, a real order is not demo-completable
        self.api("POST", "/api/payments/demo/complete", None, {"payment_id": p["payment_id"], "outcome": "success"}, headers=h, expect=404)
