import os

from flask import Blueprint, current_app, g, request, send_from_directory

from extensions import db
from middleware.auth import require_customer
from middleware.ratelimit import rate_limit
from services import billing_service, order_service, payment_service, session_service, settings_service
from utils.http import ApiError, clean_str, json_body, ok
from utils.timeutil import fmt, now_utc

bp = Blueprint("public", __name__)


def menu_payload(only_category=None):
    cats = db.query("SELECT id, name, description, image_url FROM categories WHERE is_active=1 ORDER BY sort_order, name")
    prods = db.query("""SELECT p.id, p.category_id, p.name, p.description, p.price, p.image_url, p.is_veg, p.is_available
                        FROM products p WHERE p.is_active=1 ORDER BY p.sort_order, p.name""")
    vars_ = db.query("""SELECT v.id, v.product_id, v.name, v.extra_price FROM product_variants v
                        JOIN products p ON p.id=v.product_id WHERE p.is_active=1 AND v.is_available=1 ORDER BY v.id""")
    vm = {}
    for v in vars_:
        vm.setdefault(v["product_id"], []).append(v)
    by_cat = {}
    for p in prods:
        p["variants"] = vm.get(p["id"], [])
        by_cat.setdefault(p["category_id"], []).append(p)
    for c in cats:
        c["products"] = by_cat.get(c["id"], [])
    return [c for c in cats if c["products"] or not only_category]


@bp.get("/api/menu")
def menu():
    offers = db.query("SELECT name, discount_type, discount_value, max_discount, min_order_value FROM offers WHERE is_active=1 AND auto_apply=1 AND online_only=1 "
                      "AND (valid_from IS NULL OR valid_from<=%s) AND (valid_until IS NULL OR valid_until>=%s)", (fmt(now_utc()), fmt(now_utc())))
    return ok({"categories": menu_payload(), "cafe": settings_service.public_settings(), "online_offers": offers,
               "payment_mode": "demo" if current_app.config.get("DEMO_PAYMENTS") else "razorpay"})


@bp.get("/api/categories")
def categories():
    return ok(db.query("SELECT id, name, description, image_url FROM categories WHERE is_active=1 ORDER BY sort_order, name"))


@bp.get("/api/products/<int:pid>")
def product(pid):
    p = db.one("""SELECT p.*, c.name AS category_name FROM products p JOIN categories c ON c.id=p.category_id
                  WHERE p.id=%s AND p.is_active=1 AND c.is_active=1""", (pid,))
    if not p:
        raise ApiError("Product not found", 404)
    p["variants"] = db.query("SELECT id, name, extra_price FROM product_variants WHERE product_id=%s AND is_available=1", (pid,))
    return ok(p)


@bp.get("/api/tables/verify/<token>")
@rate_limit(60, 60)
def verify_table(token):
    return ok(session_service.verify_table(token))


@bp.post("/api/sessions/join")
@rate_limit(30, 60)
def join():
    d = json_body()
    name = clean_str(d.get("name"), "name", 120)
    phone = clean_str(d.get("phone"), "phone", 20)
    return ok(session_service.join_session(clean_str(d.get("table_token"), "table_token", 64, True), name, phone,
                                           request.headers.get("X-Session-Token")))


@bp.get("/api/sessions/<int:session_id>/status")
@require_customer()
def status(session_id):
    return ok(session_service.session_status(session_id))


@bp.get("/api/sessions/<int:session_id>/orders")
@require_customer()
def orders(session_id):
    return ok(order_service.session_orders(session_id))


@bp.post("/api/orders")
@rate_limit(30, 60)
@require_customer()
def place_order():
    d = json_body()
    order = order_service.create_order(g.cust, d.get("items"), d.get("customer_name"), d.get("notes"))
    return ok(order, 201)


@bp.get("/api/sessions/<int:session_id>/bill")
@require_customer()
def bill(session_id):
    return ok(billing_service.get_bill(session_id))


@bp.post("/api/contact")
@rate_limit(5, 600)
def contact():
    d = json_body()
    name, email = clean_str(d.get("name"), "name", 120, True), clean_str(d.get("email"), "email", 190, True)
    if "@" not in email or "." not in email.split("@")[-1]:
        raise ApiError("Enter a valid email address", 422)
    db.execute("INSERT INTO contact_messages(name,email,subject,message,is_read,created_at) VALUES (%s,%s,%s,%s,0,%s)",
               (name, email, clean_str(d.get("subject"), "subject", 200), clean_str(d.get("message"), "message", 3000, True), fmt(now_utc())))
    return ok({"message": "Thanks! We'll get back to you soon."}, 201)


@bp.get("/uploads/<path:name>")
def uploaded_file(name):
    return send_from_directory(current_app.config["UPLOAD_DIR"], name)


@bp.get("/api/health")
def health():
    db.scalar("SELECT 1")
    return ok({"status": "ok"})
