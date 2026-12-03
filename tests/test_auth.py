from base import Base


class AuthTests(Base):
    def test_admin_login_bad_password(self):
        self.api("POST", "/api/admin/login", None, {"email": "admin@test.com", "password": "nope"}, expect=401)

    def test_admin_routes_need_token(self):
        self.api("GET", "/api/admin/dashboard", None, expect=401)
        self.api("GET", "/api/admin/dashboard", "garbage", expect=401)

    def test_admin_dashboard_ok(self):
        d = self.api("GET", "/api/admin/dashboard", self.admin, expect=200)["data"]
        self.assertEqual(d["total_products"], 2)
        self.assertEqual(d["active_tables"], 2)

    def test_role_permissions(self):
        self.api("GET", "/api/admin/products", self.chef, expect=403)      # kitchen cannot manage products
        self.api("GET", "/api/admin/dashboard", self.cashier, expect=403)
        self.api("GET", "/api/admin/orders", self.chef, expect=200)
        self.api("POST", "/api/admin/orders/1/accept", self.cashier, expect=403)  # counter cannot run the kitchen
        self.api("POST", "/api/payments/cash/confirm", self.chef, {"bill_id": 1}, expect=403)

    def test_passwords_are_hashed(self):
        from extensions import db
        h = db.scalar("SELECT password_hash FROM admins")
        self.assertTrue(h.startswith("pbkdf2:"))
        self.assertNotIn("AdminPass123", h)

    def test_deactivated_staff_token_stops_working(self):
        from extensions import db
        db.execute("UPDATE staff SET is_active=0 WHERE username='chef'")
        self.api("GET", "/api/admin/orders", self.chef, expect=401)
