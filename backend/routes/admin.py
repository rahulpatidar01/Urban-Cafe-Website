import base64
from datetime import datetime

from flask import Blueprint, Response, g, request

from extensions import db
from middleware.auth import hash_password, make_token, require_roles, verify_password
from middleware.ratelimit import rate_limit
from services import (audit_service as audit, billing_service, order_service, qr_service, report_service, session_service,
                      settings_service, upload_service)
from utils.http import ApiError, clean_str, json_body, ok, to_bool, to_decimal, to_int
from utils.money import q2
from utils.timeutil import IST, fmt, now_utc

bp = Blueprint("admin", __name__)
ADMIN = require_roles()                       # admins only
OPS = require_roles("kitchen", "counter")     # any staff
KITCHEN = require_roles("kitchen")
COUNTER = require_roles("counter")


# ------------------------------------------------------------------- auth
@bp.post("/api/admin/login")
@rate_limit(10, 60)
def admin_login():
    d = json_body()
    email = clean_str(d.get("email"), "email", 190, True).lower()
    row = db.one("SELECT * FROM admins WHERE email=%s", (email,))
    if not row or not row["is_active"] or not verify_password(row["password_hash"], str(d.get("password", ""))):
        audit.log("login_failed", "admin", email, actor={"kind": "anonymous"})
        raise ApiError("Invalid email or password", 401)
    db.execute("UPDATE admins SET last_login_at=%s WHERE id=%s", (fmt(now_utc()), row["id"]))
    audit.log("login", "admin", row["id"], actor={"kind": "admin", "id": row["id"], "name": row["name"]})
    return ok({"token": make_token("admin", row["id"], "admin", row["name"]), "user": {"name": row["name"], "role": "admin", "kind": "admin"}})


@bp.post("/api/staff/login")
@rate_limit(10, 60)
def staff_login():
    d = json_body()
    row = db.one("SELECT * FROM staff WHERE username=%s", (clean_str(d.get("username"), "username", 80, True).lower(),))
    if not row or not row["is_active"] or not verify_password(row["password_hash"], str(d.get("password", ""))):
        raise ApiError("Invalid username or password", 401)
    db.execute("UPDATE staff SET last_login_at=%s WHERE id=%s", (fmt(now_utc()), row["id"]))
    return ok({"token": make_token("staff", row["id"], row["role"], row["name"]), "user": {"name": row["name"], "role": row["role"], "kind": "staff"}})


@bp.post("/api/admin/logout")
@OPS
def logout():
    audit.log("logout", g.actor["kind"], g.actor["id"])
    return ok({"logged_out": True})  # tokens are stateless; the client discards it


@bp.get("/api/admin/me")
@OPS
def me():
    return ok(g.actor)


# -------------------------------------------------------------- dashboard
@bp.get("/api/admin/dashboard")
@ADMIN
def dashboard():
    return ok(report_service.dashboard())


# ----------------------------------------------------------------- orders
@bp.get("/api/admin/orders")
@OPS
def orders():
    return ok(order_service.list_orders(request.args.get("status") or None, to_bool(request.args.get("active")),
                                        to_int(request.args.get("limit", 200), "limit", 1, 500)))


@bp.post("/api/admin/orders/<int:oid>/accept")
@KITCHEN
def accept(oid):
    audit.log("order_accepted", "order", oid)
    return ok(order_service.accept_order(oid, g.actor))


@bp.post("/api/admin/orders/<int:oid>/start")
@KITCHEN
def start(oid):
    return ok(order_service.start_preparation(oid, g.actor))


@bp.post("/api/admin/orders/<int:oid>/reject")
@KITCHEN
def reject(oid):
    audit.log("order_rejected", "order", oid, json_body())
    return ok(order_service.reject_order(oid, json_body().get("reason"), g.actor))


@bp.post("/api/admin/orders/<int:oid>/cancel")
@KITCHEN
def cancel(oid):
    audit.log("order_cancelled", "order", oid, json_body())
    return ok(order_service.reject_order(oid, json_body().get("reason"), g.actor, cancel=True))


@bp.put("/api/admin/order-items/<int:item_id>/status")
@KITCHEN
def item_status(item_id):
    d = json_body()
    return ok(order_service.set_item_status(item_id, d.get("status"), g.actor, clean_str(d.get("reason"), "reason", 255)))


# --------------------------------------------------------------- products
def _product_fields(d, partial=False):
    f = {}
    if not partial or "name" in d:
        f["name"] = clean_str(d.get("name"), "name", 160, True)
    if not partial or "price" in d:
        f["price"] = q2(to_decimal(d.get("price"), "price", 0, 100000))
    if not partial or "category_id" in d:
        cid = to_int(d.get("category_id"), "category_id", 1)
        if not db.one("SELECT id FROM categories WHERE id=%s", (cid,)):
            raise ApiError("Category not found", 422)
        f["category_id"] = cid
    for k, mx in (("description", 2000), ("image_url", 500)):
        if k in d:
            f[k] = clean_str(d.get(k), k, mx)
    for k in ("is_veg", "is_available", "is_active"):
        if k in d:
            f[k] = 1 if to_bool(d.get(k)) else 0
    if "sort_order" in d:
        f["sort_order"] = to_int(d.get("sort_order"), "sort_order", -9999, 9999)
    return f


def _save_variants(pid, variants):
    if variants is None:
        return
    if not isinstance(variants, list) or len(variants) > 20:
        raise ApiError("variants must be a list (max 20)", 422)
    db.execute("DELETE FROM product_variants WHERE product_id=%s", (pid,))
    for v in variants:
        name = clean_str(v.get("name"), "variant name", 100, True)
        db.execute("INSERT INTO product_variants(product_id,name,extra_price,is_available) VALUES (%s,%s,%s,%s)",
                   (pid, name, q2(to_decimal(v.get("extra_price", 0), "extra_price", 0, 100000)), 1 if to_bool(v.get("is_available"), True) else 0))


@bp.get("/api/admin/products")
@ADMIN
def products():
    rows = db.query("""SELECT p.*, c.name AS category_name FROM products p JOIN categories c ON c.id=p.category_id ORDER BY p.is_active DESC, c.sort_order, p.name""")
    vs = db.query("SELECT * FROM product_variants ORDER BY id")
    for r in rows:
        r["variants"] = [v for v in vs if v["product_id"] == r["id"]]
    return ok(rows)


@bp.post("/api/admin/products")
@ADMIN
def product_create():
    d = json_body()
    f = _product_fields(d)
    f.setdefault("is_veg", 1); f.setdefault("is_available", 1); f.setdefault("is_active", 1); f.setdefault("sort_order", 0)
    f["created_at"] = f["updated_at"] = fmt(now_utc())
    with db.tx():
        pid = db.execute(f"INSERT INTO products({','.join(f)}) VALUES ({','.join(['%s']*len(f))})", list(f.values()))
        _save_variants(pid, d.get("variants"))
        audit.log("product_created", "product", pid, {"name": f["name"], "price": f["price"]})
    return ok({"id": pid}, 201)


@bp.put("/api/admin/products/<int:pid>")
@ADMIN
def product_update(pid):
    d = json_body()
    old = db.one("SELECT * FROM products WHERE id=%s", (pid,))
    if not old:
        raise ApiError("Product not found", 404)
    f = _product_fields(d, partial=True)
    f["updated_at"] = fmt(now_utc())
    with db.tx():
        db.execute(f"UPDATE products SET {','.join(k + '=%s' for k in f)} WHERE id=%s", [*f.values(), pid])
        if "variants" in d:
            _save_variants(pid, d["variants"])
        audit.log("product_updated", "product", pid, {"old_price": old["price"], "changes": {k: str(v) for k, v in f.items()}})
    return ok({"id": pid})


@bp.delete("/api/admin/products/<int:pid>")
@ADMIN
def product_delete(pid):
    # soft delete: historical orders/bills keep their snapshots; product disappears from the menu
    if not db.execute_rc("UPDATE products SET is_active=0, updated_at=%s WHERE id=%s", (fmt(now_utc()), pid)):
        raise ApiError("Product not found", 404)
    audit.log("product_deleted", "product", pid)
    return ok({"deleted": True})


# ------------------------------------------------------------- categories
@bp.get("/api/admin/categories")
@ADMIN
def categories():
    return ok(db.query("""SELECT c.*, (SELECT COUNT(*) FROM products p WHERE p.category_id=c.id AND p.is_active=1) AS product_count
                          FROM categories c ORDER BY sort_order, name"""))


def _cat_fields(d, partial=False):
    f = {}
    if not partial or "name" in d:
        f["name"] = clean_str(d.get("name"), "name", 120, True)
    for k, mx in (("description", 255), ("image_url", 500)):
        if k in d:
            f[k] = clean_str(d.get(k), k, mx)
    if "sort_order" in d:
        f["sort_order"] = to_int(d.get("sort_order"), "sort_order", -9999, 9999)
    if "is_active" in d:
        f["is_active"] = 1 if to_bool(d.get("is_active")) else 0
    return f


@bp.post("/api/admin/categories")
@ADMIN
def category_create():
    f = _cat_fields(json_body())
    f["created_at"] = fmt(now_utc())
    try:
        cid = db.execute(f"INSERT INTO categories({','.join(f)}) VALUES ({','.join(['%s']*len(f))})", list(f.values()))
    except db.IntegrityError:
        raise ApiError("A category with this name already exists", 409)
    audit.log("category_created", "category", cid, f)
    return ok({"id": cid}, 201)


@bp.put("/api/admin/categories/<int:cid>")
@ADMIN
def category_update(cid):
    f = _cat_fields(json_body(), partial=True)
    if not f:
        raise ApiError("Nothing to update", 422)
    try:
        n = db.execute_rc(f"UPDATE categories SET {','.join(k + '=%s' for k in f)} WHERE id=%s", [*f.values(), cid])
    except db.IntegrityError:
        raise ApiError("A category with this name already exists", 409)
    if not n and not db.one("SELECT id FROM categories WHERE id=%s", (cid,)):
        raise ApiError("Category not found", 404)
    audit.log("category_updated", "category", cid, f)
    return ok({"id": cid})


@bp.delete("/api/admin/categories/<int:cid>")
@ADMIN
def category_delete(cid):
    if db.scalar("SELECT COUNT(*) FROM products WHERE category_id=%s", (cid,)):
        raise ApiError("This category still has products. Move or delete them first, or deactivate the category instead.", 409)
    if not db.execute_rc("DELETE FROM categories WHERE id=%s", (cid,)):
        raise ApiError("Category not found", 404)
    audit.log("category_deleted", "category", cid)
    return ok({"deleted": True})


# ------------------------------------------------------------------ tables
@bp.get("/api/admin/tables")
@require_roles("counter")
def tables():
    rows = db.query("SELECT * FROM restaurant_tables ORDER BY LENGTH(table_number), table_number")
    sess = {s["table_id"]: s for s in db.query("""SELECT s.id AS session_id, s.table_id, s.status AS session_status, s.opened_at, s.billing_due_at,
        (SELECT COUNT(*) FROM orders o WHERE o.session_id=s.id AND o.status NOT IN ('REJECTED','CANCELLED')) AS orders,
        (SELECT b.status FROM bills b WHERE b.session_id=s.id) AS bill_status,
        (SELECT b.id FROM bills b WHERE b.session_id=s.id) AS bill_id FROM table_sessions s WHERE s.active_key IS NOT NULL""")}
    for r in rows:
        r["session"] = sess.get(r["id"])
        r["occupied"] = bool(r["session"])
        r["qr_url"] = qr_service.table_url(r["qr_token"])
    return ok(rows)


@bp.post("/api/admin/tables")
@ADMIN
def table_create():
    d = json_body()
    num = clean_str(d.get("table_number"), "table_number", 20, True)
    try:
        tid = db.execute("INSERT INTO restaurant_tables(table_number,label,capacity,qr_token,is_active,created_at) VALUES (%s,%s,%s,%s,1,%s)",
                         (num, clean_str(d.get("label"), "label", 120), to_int(d.get("capacity", 4), "capacity", 1, 50), qr_service.new_token(), fmt(now_utc())))
    except db.IntegrityError:
        raise ApiError("A table with this number already exists", 409)
    audit.log("table_created", "table", tid, {"number": num})
    return ok({"id": tid}, 201)


@bp.put("/api/admin/tables/<int:tid>")
@ADMIN
def table_update(tid):
    d = json_body()
    f = {}
    if "table_number" in d: f["table_number"] = clean_str(d["table_number"], "table_number", 20, True)
    if "label" in d: f["label"] = clean_str(d["label"], "label", 120)
    if "capacity" in d: f["capacity"] = to_int(d["capacity"], "capacity", 1, 50)
    if "is_active" in d:
        f["is_active"] = 1 if to_bool(d["is_active"]) else 0
        if not f["is_active"] and session_service.open_session(tid):
            raise ApiError("Close the active session before deactivating this table", 409)
    if not f:
        raise ApiError("Nothing to update", 422)
    try:
        db.execute(f"UPDATE restaurant_tables SET {','.join(k + '=%s' for k in f)} WHERE id=%s", [*f.values(), tid])
    except db.IntegrityError:
        raise ApiError("A table with this number already exists", 409)
    audit.log("table_updated", "table", tid, f)
    return ok({"id": tid})


@bp.post("/api/admin/tables/<int:tid>/generate-qr")
@ADMIN
def table_qr(tid):
    t = db.one("SELECT * FROM restaurant_tables WHERE id=%s", (tid,))
    if not t:
        raise ApiError("Table not found", 404)
    token = t["qr_token"]
    if to_bool((request.get_json(silent=True) or {}).get("rotate")):
        token = qr_service.new_token()
        db.execute("UPDATE restaurant_tables SET qr_token=%s WHERE id=%s", (token, tid))
        audit.log("qr_rotated", "table", tid)
    png = qr_service.qr_png(token)
    return ok({"table_number": t["table_number"], "url": qr_service.table_url(token), "png_base64": base64.b64encode(png).decode()})


@bp.get("/api/admin/tables/<int:tid>/qr.png")
@ADMIN
def table_qr_png(tid):
    t = db.one("SELECT * FROM restaurant_tables WHERE id=%s", (tid,))
    if not t:
        raise ApiError("Table not found", 404)
    return Response(qr_service.qr_png(t["qr_token"]), mimetype="image/png",
                    headers={"Content-Disposition": f'attachment; filename="table-{t["table_number"]}-qr.png"'})


@bp.get("/api/admin/sessions")
@require_roles("counter")
def sessions():
    return ok(db.query("""SELECT s.*, t.table_number FROM table_sessions s JOIN restaurant_tables t ON t.id=s.table_id
                          WHERE s.active_key IS NOT NULL ORDER BY s.opened_at DESC"""))


@bp.post("/api/admin/sessions/<int:sid>/close")
@require_roles("counter")
def session_close(sid):
    d = request.get_json(silent=True) or {}
    s = db.one("SELECT * FROM table_sessions WHERE id=%s", (sid,))
    if not s:
        raise ApiError("Session not found", 404)
    if s["status"] == "CLOSED":
        raise ApiError("Session already closed", 409)
    # Rejected / cancelled orders do not count: a session whose only orders were rejected can be closed freely.
    has_orders = db.scalar("SELECT COUNT(*) FROM orders WHERE session_id=%s AND status NOT IN ('REJECTED','CANCELLED')", (sid,)) \
        or db.scalar("SELECT COUNT(*) FROM bills WHERE session_id=%s", (sid,))
    if has_orders and not to_bool(d.get("force")):
        raise ApiError("This session has active orders / an unpaid bill. Use force-close with a reason.", 409, "NEEDS_FORCE")
    with db.tx():
        if has_orders:
            reason = clean_str(d.get("reason"), "reason", 255, True)
            for it in db.query("SELECT oi.id FROM order_items oi JOIN orders o ON o.id=oi.order_id WHERE o.session_id=%s AND oi.status IN ('NEW','ACCEPTED','PREPARING','READY')", (sid,)):
                db.execute("UPDATE order_items SET status='CANCELLED', updated_at=%s WHERE id=%s", (fmt(now_utc()), it["id"]))
            audit.log("session_force_closed", "session", sid, {"reason": reason})
        else:
            audit.log("session_closed", "session", sid)
        session_service.close_session_tx(sid)
    return ok({"closed": True})


@bp.post("/api/admin/sessions/<int:sid>/reopen")
@require_roles("counter")
def session_reopen(sid):
    billing_service.reopen_session(sid, g.actor, clean_str((request.get_json(silent=True) or {}).get("reason"), "reason", 255) or "customer wants to order more")
    return ok({"reopened": True})


# ------------------------------------------------------------------ offers
def _dt(v, field):
    """ISO string -> naive UTC datetime. A trailing 'Z' means UTC; otherwise the value is treated as IST."""
    if v in (None, ""):
        return None
    s = str(v).strip()
    is_utc = s.endswith("Z")
    s = s.rstrip("Z").replace("T", " ").split(".")[0]
    for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s, f)
            return dt if is_utc else dt - IST
        except ValueError:
            continue
    raise ApiError(f"{field} is not a valid date/time", 422)


def _offer_fields(d):
    typ = (d.get("discount_type") or "PERCENT").upper()
    if typ not in ("PERCENT", "FIXED"):
        raise ApiError("discount_type must be PERCENT or FIXED", 422)
    val = to_decimal(d.get("discount_value"), "discount_value", 0.01, 100 if typ == "PERCENT" else 100000)
    f = {"name": clean_str(d.get("name"), "name", 120, True), "discount_type": typ, "discount_value": q2(val),
         "min_order_value": q2(to_decimal(d.get("min_order_value", 0), "min_order_value", 0, 1000000)),
         "max_discount": (q2(to_decimal(d.get("max_discount"), "max_discount", 0, 1000000, False)) if d.get("max_discount") not in (None, "") else None),
         "online_only": 1 if to_bool(d.get("online_only"), True) else 0, "auto_apply": 1 if to_bool(d.get("auto_apply"), True) else 0,
         "is_active": 1 if to_bool(d.get("is_active"), True) else 0,
         "valid_from": _dt(d.get("valid_from"), "valid_from"), "valid_until": _dt(d.get("valid_until"), "valid_until")}
    code = clean_str(d.get("code"), "code", 40)
    f["code"] = code.upper() if code else None
    if f["valid_from"] and f["valid_until"] and f["valid_from"] > f["valid_until"]:
        raise ApiError("valid_until must be after valid_from", 422)
    return f


@bp.get("/api/admin/offers")
@ADMIN
def offers():
    return ok(db.query("SELECT * FROM offers ORDER BY is_active DESC, id DESC"))


@bp.post("/api/admin/offers")
@ADMIN
def offer_create():
    f = _offer_fields(json_body()); f["created_at"] = fmt(now_utc())
    try:
        oid = db.execute(f"INSERT INTO offers({','.join(f)}) VALUES ({','.join(['%s']*len(f))})", list(f.values()))
    except db.IntegrityError:
        raise ApiError("Coupon code already in use", 409)
    audit.log("offer_created", "offer", oid, {k: str(v) for k, v in f.items()})
    return ok({"id": oid}, 201)


@bp.put("/api/admin/offers/<int:oid>")
@ADMIN
def offer_update(oid):
    cur = db.one("SELECT * FROM offers WHERE id=%s", (oid,))
    if not cur:
        raise ApiError("Offer not found", 404)
    f = _offer_fields({**cur, **json_body()})
    try:
        db.execute(f"UPDATE offers SET {','.join(k + '=%s' for k in f)} WHERE id=%s", [*f.values(), oid])
    except db.IntegrityError:
        raise ApiError("Coupon code already in use", 409)
    audit.log("offer_updated", "offer", oid, {k: str(v) for k, v in f.items()})   # existing bills are NOT affected
    return ok({"id": oid})


@bp.delete("/api/admin/offers/<int:oid>")
@ADMIN
def offer_delete(oid):
    db.execute("UPDATE offers SET is_active=0 WHERE id=%s", (oid,))
    audit.log("offer_deactivated", "offer", oid)
    return ok({"deactivated": True})


# ------------------------------------------------------ bills / payments
@bp.get("/api/admin/bills")
@require_roles("counter")
def bills():
    sql, p = "SELECT * FROM bills WHERE 1=1", []
    if request.args.get("status"):
        sql += " AND status=%s"; p.append(request.args["status"])
    sql += " ORDER BY id DESC LIMIT %s"; p.append(to_int(request.args.get("limit", 100), "limit", 1, 500))
    rows = db.query(sql, p)
    for r in rows:
        r.pop("cafe_snapshot", None)
    return ok(rows)


@bp.get("/api/admin/bills/<int:bid>")
@require_roles("counter")
def bill_detail(bid):
    b = db.one("SELECT * FROM bills WHERE id=%s", (bid,))
    if not b:
        raise ApiError("Bill not found", 404)
    return ok(billing_service.bill_dict(b))


@bp.get("/api/admin/payments")
@require_roles("counter")
def payments():
    sql = """SELECT p.*, b.bill_number, b.table_number, b.status AS bill_status FROM payments p JOIN bills b ON b.id=p.bill_id WHERE 1=1"""
    prm = []
    if request.args.get("status"):
        sql += " AND p.status=%s"; prm.append(request.args["status"])
    sql += " ORDER BY p.id DESC LIMIT %s"; prm.append(to_int(request.args.get("limit", 200), "limit", 1, 500))
    rows = db.query(sql, prm)
    for r in rows:
        r.pop("razorpay_signature", None)
    return ok(rows)


# ----------------------------------------------------------------- reports
@bp.get("/api/admin/reports")
@ADMIN
def reports():
    rep = report_service.sales_report(request.args.get("from"), request.args.get("to"), request.args.get("group", "day"))
    if request.args.get("format") == "csv":
        return Response(report_service.sales_csv(rep), mimetype="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="urban-cafe-sales-{rep["from"]}-{rep["to"]}.csv"'})
    return ok(rep)


# ---------------------------------------------------------------- settings
@bp.get("/api/admin/settings")
@ADMIN
def settings_get():
    return ok(settings_service.all_settings())


@bp.put("/api/admin/settings")
@ADMIN
def settings_put():
    d = json_body()
    out = {}
    for k, v in d.items():
        if k not in settings_service.DEFAULTS:
            continue
        if k == "tax_percent": v = to_decimal(v, k, 0, 100)
        elif k == "grace_period_seconds": v = to_int(v, k, 0, 3600)
        elif k == "idle_session_minutes": v = to_int(v, k, 0, 1440)
        elif k == "discount_before_tax": v = "1" if to_bool(v) else "0"
        else: v = clean_str(v, k, 300) or ""
        out[k] = v
    res = settings_service.set_many(out)
    audit.log("settings_updated", "settings", None, out)
    return ok(res)


@bp.get("/api/admin/staff")
@ADMIN
def staff_list():
    return ok(db.query("SELECT id, name, username, role, is_active, last_login_at, created_at FROM staff ORDER BY id"))


@bp.post("/api/admin/staff")
@ADMIN
def staff_create():
    d = json_body()
    role = d.get("role")
    if role not in ("kitchen", "counter"):
        raise ApiError("role must be kitchen or counter", 422)
    pw = str(d.get("password", ""))
    if len(pw) < 8:
        raise ApiError("Password must be at least 8 characters", 422)
    try:
        sid = db.execute("INSERT INTO staff(name,username,password_hash,role,is_active,created_at) VALUES (%s,%s,%s,%s,1,%s)",
                         (clean_str(d.get("name"), "name", 120, True), clean_str(d.get("username"), "username", 80, True).lower(), hash_password(pw), role, fmt(now_utc())))
    except db.IntegrityError:
        raise ApiError("Username already exists", 409)
    audit.log("staff_created", "staff", sid, {"role": role})
    return ok({"id": sid}, 201)


@bp.put("/api/admin/staff/<int:sid>")
@ADMIN
def staff_update(sid):
    d = json_body()
    if "is_active" in d:
        db.execute("UPDATE staff SET is_active=%s WHERE id=%s", (1 if to_bool(d["is_active"]) else 0, sid))
    if d.get("password"):
        if len(str(d["password"])) < 8:
            raise ApiError("Password must be at least 8 characters", 422)
        db.execute("UPDATE staff SET password_hash=%s WHERE id=%s", (hash_password(str(d["password"])), sid))
    audit.log("staff_updated", "staff", sid, {"is_active": d.get("is_active"), "password_reset": bool(d.get("password"))})
    return ok({"id": sid})


@bp.get("/api/admin/logs")
@ADMIN
def logs():
    return ok(db.query("SELECT * FROM admin_activity_logs ORDER BY id DESC LIMIT 200"))


@bp.get("/api/admin/messages")
@ADMIN
def messages():
    return ok(db.query("SELECT * FROM contact_messages ORDER BY id DESC LIMIT 100"))


@bp.post("/api/admin/upload")
@ADMIN
def upload():
    f = request.files.get("file")
    if not f:
        raise ApiError("No file uploaded (field name: file)", 422)
    return ok(upload_service.save_image(f), 201)


@bp.get("/api/admin/notifications")
@OPS
def admin_notifications():
    aud = "KITCHEN" if g.actor["kind"] == "staff" and g.actor["role"] == "kitchen" else "ADMIN"
    return ok(db.query("SELECT id,type,title,message,order_id,created_at FROM notifications WHERE audience=%s ORDER BY id DESC LIMIT 50", (aud,)))
