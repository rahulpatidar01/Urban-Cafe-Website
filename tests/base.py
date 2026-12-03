import hashlib
import hmac
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

_tmp = tempfile.mkdtemp()
os.environ.update({
    "SECRET_KEY": "test-secret-key-that-is-long-enough-123456",
    "DATABASE_URL": f"sqlite:///{_tmp}/test.db",
    "RAZORPAY_KEY_ID": "rzp_test_dummy", "RAZORPAY_KEY_SECRET": "dummy_secret", "RAZORPAY_WEBHOOK_SECRET": "whsec_dummy",
    "DEMO_PAYMENTS": "false",   # tests must not inherit demo mode from a developer's backend/.env
    "START_SCHEDULER": "false", "SERVE_FRONTEND": "false", "FRONTEND_URL": "http://localhost:5000",
    "UPLOAD_DIR": f"{_tmp}/uploads",
})

from app import create_app  # noqa: E402
from extensions import db  # noqa: E402
from middleware import ratelimit  # noqa: E402
from middleware.auth import hash_password  # noqa: E402
from services import billing_service, razorpay_client  # noqa: E402
from utils.timeutil import fmt, now_utc  # noqa: E402

_dbn = [0]


class Base(unittest.TestCase):
    def setUp(self):
        _dbn[0] += 1
        os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/t{_dbn[0]}.db"
        from config import Config
        Config.DATABASE_URL = os.environ["DATABASE_URL"]
        self.app = create_app({"TESTING": True, "RATE_LIMIT_ENABLED": False})
        self.ctx = self.app.app_context(); self.ctx.push()
        db.init_schema(ROOT / "database" / "schema.sql")
        self.c = self.app.test_client()
        now = fmt(now_utc())
        db.execute("INSERT INTO admins(name,email,password_hash,is_active,created_at) VALUES ('Boss','admin@test.com',%s,1,%s)", (hash_password("AdminPass123"), now))
        db.execute("INSERT INTO staff(name,username,password_hash,role,is_active,created_at) VALUES ('Chef','chef',%s,'kitchen',1,%s)", (hash_password("ChefPass123"), now))
        db.execute("INSERT INTO staff(name,username,password_hash,role,is_active,created_at) VALUES ('Cashier','cash',%s,'counter',1,%s)", (hash_password("CashPass123"), now))
        self.admin = self.login("/api/admin/login", {"email": "admin@test.com", "password": "AdminPass123"})
        self.chef = self.login("/api/staff/login", {"username": "chef", "password": "ChefPass123"})
        self.cashier = self.login("/api/staff/login", {"username": "cash", "password": "CashPass123"})
        # menu
        cat = self.api("POST", "/api/admin/categories", self.admin, {"name": "Hot Coffee"})["data"]["id"]
        self.cat = cat
        self.p1 = self.api("POST", "/api/admin/products", self.admin, {"name": "Cappuccino", "price": 150, "category_id": cat,
                           "variants": [{"name": "Large", "extra_price": 40}]})["data"]["id"]
        self.p2 = self.api("POST", "/api/admin/products", self.admin, {"name": "Burger", "price": 200, "category_id": cat})["data"]["id"]
        for n in ("01", "02"):
            self.api("POST", "/api/admin/tables", self.admin, {"table_number": n})
        self.tables = {t["table_number"]: t for t in self.api("GET", "/api/admin/tables", self.admin)["data"]}

    def tearDown(self):
        db.close(); self.ctx.pop(); ratelimit.reset_limits()

    # ---- helpers
    def login(self, url, body):
        r = self.c.post(url, json=body)
        assert r.status_code == 200, r.get_json()
        return r.get_json()["data"]["token"]

    def api(self, method, url, token=None, body=None, expect=None, headers=None):
        h = dict(headers or {})
        if token:
            h["Authorization"] = f"Bearer {token}"
        r = self.c.open(url, method=method, json=body, headers=h)
        if expect is not None:
            self.assertEqual(r.status_code, expect, r.get_data(as_text=True))
        return r.get_json() if r.is_json else r

    def scan(self, number="01"):
        tok = self.tables[number]["qr_token"]
        d = self.api("POST", "/api/sessions/join", None, {"table_token": tok, "name": "Guest"}, expect=200)["data"]
        return d["session_id"], {"X-Session-Token": d["access_token"]}

    def order(self, h, items=None, expect=201):
        items = [{"product_id": self.p1, "quantity": 2}] if items is None else items
        return self.api("POST", "/api/orders", None, {"items": items}, headers=h, expect=expect)

    def serve_order(self, oid):
        self.api("POST", f"/api/admin/orders/{oid}/accept", self.chef, expect=200)
        for it in self.api("GET", f"/api/admin/orders", self.chef)["data"]:
            if it["id"] == oid:
                for i in it["items"]:
                    for st in ("PREPARING", "READY", "SERVED"):
                        self.api("PUT", f"/api/admin/order-items/{i['id']}/status", self.chef, {"status": st}, expect=200)

    def make_due(self, sid):
        db.execute("UPDATE table_sessions SET billing_due_at=%s WHERE id=%s", ("2000-01-01 00:00:00", sid))

    def sig(self, order_id, payment_id):
        return hmac.new(b"dummy_secret", f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()

    def webhook(self, event, rz_order, rz_pay, amount_paise, event_id, status="captured", bad_sig=False):
        body = json.dumps({"event": event, "payload": {"payment": {"entity": {"id": rz_pay, "order_id": rz_order, "amount": amount_paise,
                           "status": status, "error_description": "Card declined"}}}}).encode()
        sig = hmac.new(b"whsec_dummy", body, hashlib.sha256).hexdigest()
        return self.c.post("/api/payments/webhook", data=body, headers={"X-Razorpay-Signature": "bad" if bad_sig else sig,
                           "X-Razorpay-Event-Id": event_id, "Content-Type": "application/json"})

    def bill_ready(self, number="01", items=None):
        """Scan, order, serve everything, expire countdown -> returns (sid, headers, bill)."""
        sid, h = self.scan(number)
        oid = self.order(h, items)["data"]["id"]
        self.serve_order(oid)
        self.make_due(sid)
        billing_service.process_due_sessions()
        return sid, h, self.api("GET", f"/api/sessions/{sid}/bill", None, headers=h, expect=200)["data"]

    def fake_rz_order(self, monkey=None):
        counter = [0]
        def fake(amount_paise, receipt, notes=None):
            counter[0] += 1
            return {"id": f"order_TEST{counter[0]}{amount_paise}", "amount": amount_paise}
        self._orig = razorpay_client.create_order
        razorpay_client.create_order = fake
        self.addCleanup(lambda: setattr(razorpay_client, "create_order", self._orig))
