from extensions import db
from services import billing_service, notification_service as ns
from sockets.events import emit_room
from utils.http import ApiError, clean_str, to_int
from utils.money import D, q2
from utils.timeutil import fmt, now_utc

SEQ = ["NEW", "ACCEPTED", "PREPARING", "READY", "SERVED"]
CANCELLABLE = ("NEW", "ACCEPTED", "PREPARING")


# --------------------------------------------------------------------- readers
def _attach_items(orders):
    if not orders:
        return orders
    ids = [o["id"] for o in orders]
    ph = ",".join(["%s"] * len(ids))
    items = db.query(f"SELECT * FROM order_items WHERE order_id IN ({ph}) ORDER BY id", ids)
    by = {}
    for it in items:
        by.setdefault(it["order_id"], []).append(it)
    for o in orders:
        o["items"] = by.get(o["id"], [])
    return orders


def get_order(order_id):
    o = db.one("""SELECT o.*, t.table_number FROM orders o JOIN restaurant_tables t ON t.id=o.table_id WHERE o.id=%s""", (order_id,))
    if not o:
        raise ApiError("Order not found", 404)
    return _attach_items([o])[0]


def session_orders(session_id):
    rows = db.query("""SELECT o.*, t.table_number FROM orders o JOIN restaurant_tables t ON t.id=o.table_id
                       WHERE o.session_id=%s ORDER BY o.id""", (session_id,))
    return _attach_items(rows)


def list_orders(status=None, active_only=False, limit=200):
    sql = "SELECT o.*, t.table_number FROM orders o JOIN restaurant_tables t ON t.id=o.table_id WHERE 1=1"
    p = []
    if status:
        sql += " AND o.status=%s"; p.append(status)
    if active_only:
     sql += """
        AND o.status IN ('PLACED','ACCEPTED','PREPARING','READY')
        AND EXISTS (
            SELECT 1
            FROM order_items oi
            WHERE oi.order_id = o.id
              AND oi.status <> 'CANCELLED'
        )
    """
    sql += " ORDER BY o.id DESC LIMIT %s"; p.append(limit)
    rows = _attach_items(db.query(sql, p))
    pay = {r["session_id"]: r["status"] for r in db.query(
        "SELECT session_id, status FROM bills")}
    for r in rows:
        r["bill_status"] = pay.get(r["session_id"])
    return rows


# ---------------------------------------------------------------------- create
def create_order(ctx, items_in, customer_name=None, notes=None):
    if not isinstance(items_in, list) or not (1 <= len(items_in) <= 40):
        raise ApiError("Cart must contain 1 to 40 items", 422)
    customer_name = clean_str(customer_name, "name", 120) or ctx.get("display_name")
    notes = clean_str(notes, "notes", 500)
    now = fmt(now_utc())
    with db.tx():
        sess = db.one("SELECT id, table_id, status FROM table_sessions WHERE id=%s" + db.for_update(), (ctx["session_id"],))
        reopened = False
        if sess and sess["status"] == "BILLED":
            # Bill generated but NOT paid yet: let the customer add more. The session is reopened automatically and the
            # SAME bill is regenerated (revision +1) with the new items once they are served.
            billing_service.reopen_in_tx(sess["id"], {"kind": "customer", "id": ctx["sc_id"], "name": ctx.get("display_name") or "Customer"},
                                         "Customer ordered more after the bill was generated")
            reopened = True
        elif not sess or sess["status"] != "ACTIVE":
            raise ApiError("This table's bill has already been paid and the session is closed. "
                           "Please scan the QR code on your table again to start a new order.", 409, "SESSION_CLOSED")
        lines, subtotal = [], D(0)
        for it in items_in:
            if not isinstance(it, dict):
                raise ApiError("Invalid item", 422)
            pid = to_int(it.get("product_id"), "product_id", 1)
            qty = to_int(it.get("quantity"), "quantity", 1, 20)
            instr = clean_str(it.get("instructions"), "instructions", 300)
            p = db.one("""SELECT p.id, p.name, p.price, p.is_active, p.is_available, c.name AS category_name, c.is_active AS cat_active
                          FROM products p JOIN categories c ON c.id = p.category_id WHERE p.id=%s""", (pid,))
            if not p or not p["is_active"] or not p["cat_active"]:
                raise ApiError("An item in your cart is no longer on the menu", 422, "PRODUCT_GONE")
            if not p["is_available"]:
                raise ApiError(f"{p['name']} is currently out of stock", 422, "OUT_OF_STOCK")
            unit, vname, vid = D(p["price"]), None, None
            if it.get("variant_id"):
                vid = to_int(it["variant_id"], "variant_id", 1)
                v = db.one("SELECT * FROM product_variants WHERE id=%s AND product_id=%s", (vid, pid))
                if not v or not v["is_available"]:
                    raise ApiError(f"Selected option for {p['name']} is not available", 422)
                unit += D(v["extra_price"]); vname = v["name"]
            unit = q2(unit)
            line = q2(unit * qty)
            subtotal += line
            lines.append((p, vid, vname, unit, qty, line, instr))
        oid = db.execute(
            """INSERT INTO orders(session_id, table_id, session_customer_id, customer_name, status, notes, subtotal, created_at, updated_at)
               VALUES (%s,%s,%s,%s,'PLACED',%s,%s,%s,%s)""",
            (sess["id"], sess["table_id"], ctx["sc_id"], customer_name, notes, q2(subtotal), now, now))
        db.execute("UPDATE orders SET order_number=%s WHERE id=%s", (1000 + oid, oid))
        for p, vid, vname, unit, qty, line, instr in lines:
            iid = db.execute(
                """INSERT INTO order_items(order_id, product_id, variant_id, product_name, variant_name, category_name, unit_price,
                   quantity, line_total, instructions, status, created_at, updated_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'NEW',%s,%s)""",
                (oid, p["id"], vid, p["name"], vname, p["category_name"], unit, qty, line, instr, now, now))
            _history(iid, None, "NEW", "customer", ctx["sc_id"])
        db.execute("UPDATE table_sessions SET last_order_at=%s, billing_due_at=NULL WHERE id=%s", (now, sess["id"]))  # resets billing countdown
    order = get_order(oid)
    num = order["order_number"]
    if reopened:
        ns.notify("ADMIN", "session_reopened", f"Table {order['table_number']} is adding to a billed order",
                  f"Order #{num}: the bill will be updated (same bill, new revision) after it is served.", sess["id"], oid)
        emit_room("session_reopened", {"session_id": sess["id"]}, f"session:{sess['id']}")
    ns.notify("CUSTOMER", "order_placed", "Order placed", f"Your order has been successfully placed! Order ID: #{num}", sess["id"], oid)
    ns.notify("ADMIN", "new_order", f"New order #{num}", f"Table {order['table_number']} placed order #{num}", None, oid)
    emit_room("new_order", order, "admin"); emit_room("new_order", order, "kitchen")
    emit_room("order_updated", order, f"session:{sess['id']}")
    return order


def _history(item_id, old, new, by_type, by_id):
    db.execute("""INSERT INTO order_item_status_history(order_item_id, old_status, new_status, changed_by_type, changed_by_id, created_at)
                  VALUES (%s,%s,%s,%s,%s,%s)""", (item_id, old, new, by_type, by_id, fmt(now_utc())))


# ------------------------------------------------------------------ recompute
def _recompute(order_id):
    """Derive the order status from its (non-cancelled) items. Returns (old, new)."""
    o = db.one("SELECT status FROM orders WHERE id=%s", (order_id,))
    items = db.query("SELECT status, line_total FROM order_items WHERE order_id=%s", (order_id,))
    live = [i for i in items if i["status"] != "CANCELLED"]
    sub = q2(sum((D(i["line_total"]) for i in live), D(0)))
    sts = [i["status"] for i in live]
    if not sts:
        new = o["status"] if o["status"] == "REJECTED" else "CANCELLED"
    elif all(s == "SERVED" for s in sts):
        new = "SERVED"
    elif all(s in ("READY", "SERVED") for s in sts):
        new = "READY"
    elif any(s in ("PREPARING", "READY", "SERVED") for s in sts):
        new = "PREPARING"
    elif all(s == "ACCEPTED" for s in sts):
        new = "ACCEPTED"
    elif any(s == "ACCEPTED" for s in sts):
        new = "ACCEPTED"
    else:
        new = "PLACED"
    db.execute("UPDATE orders SET status=%s, subtotal=%s, updated_at=%s WHERE id=%s", (new, sub, fmt(now_utc()), order_id))
    return o["status"], new


def _locked_active_session(order_id):
    r = db.one("""SELECT o.id, o.order_number, o.session_id, o.status, s.status AS sstatus FROM orders o
                  JOIN table_sessions s ON s.id=o.session_id WHERE o.id=%s""", (order_id,))
    if not r:
        raise ApiError("Order not found", 404)
    if r["sstatus"] != "ACTIVE":
        raise ApiError("The bill for this table is already generated. Reopen the session first if changes are needed.", 409)
    return r


# ------------------------------------------------------------- item level
def set_item_status(item_id, new_status, actor, reason=None):
    new_status = (new_status or "").upper()
    if new_status not in SEQ + ["CANCELLED"]:
        raise ApiError("Invalid status", 422)
    events = []
    with db.tx():
        it = db.one("SELECT * FROM order_items WHERE id=%s", (item_id,))
        if not it:
            raise ApiError("Item not found", 404)
        o = _locked_active_session(it["order_id"])
        old = it["status"]
        if old == new_status:
            return get_order(it["order_id"])
        if new_status == "CANCELLED":
            if old not in CANCELLABLE:
                raise ApiError("This item can no longer be cancelled", 409)
        elif old in ("SERVED", "CANCELLED") or SEQ.index(new_status) < SEQ.index(old):
            raise ApiError(f"Cannot move item from {old} to {new_status}", 409)
        if o["status"] in ("REJECTED", "CANCELLED"):
            raise ApiError("Order is closed", 409)
        db.execute("UPDATE order_items SET status=%s, updated_at=%s WHERE id=%s", (new_status, fmt(now_utc()), item_id))
        _history(item_id, old, new_status, actor["kind"], actor["id"])
        old_o, new_o = _recompute(o["id"])
        ev = billing_service.evaluate_session(o["session_id"])
    order = get_order(o["id"])
    num, sid = o["order_number"], o["session_id"]
    name = f"{it['quantity']}× {it['product_name']}"
    if new_status == "READY":
        ns.notify("CUSTOMER", "item_ready", "Item ready", f"{name} is ready!", sid, o["id"])
    if new_status == "CANCELLED":
        ns.notify("CUSTOMER", "item_cancelled", "Item cancelled", f"{name} (order #{num}) was cancelled." + (f" Reason: {reason}" if reason else ""), sid, o["id"])
    if new_o != old_o:
        if new_o == "ACCEPTED" and old_o == "PLACED":
            ns.notify("CUSTOMER", "order_accepted", "Order accepted", f"Your order #{num} has been accepted by the restaurant.", sid, o["id"])
        elif new_o == "PREPARING":
            ns.notify("CUSTOMER", "order_preparing", "Preparing", f"Your order #{num} is being prepared.", sid, o["id"])
        elif new_o == "READY":
            ns.notify("CUSTOMER", "order_ready", "Order ready", f"Your order #{num} is ready! Please collect it.", sid, o["id"])
            emit_room("order_ready", {"order_id": o["id"], "order_number": num}, f"session:{sid}")
        elif new_o == "SERVED":
            ns.notify("CUSTOMER", "order_served", "Order served", f"Your order #{num} has been served. Enjoy your meal!", sid, o["id"])
    payload = {"item_id": item_id, "order_id": o["id"], "order_number": num, "status": new_status, "order_status": new_o, "order": order}
    for room in (f"session:{sid}", "admin", "kitchen"):
        emit_room("item_status_updated", payload, room)
    if ev.get("generate_now"):
        billing_service.generate_bill(sid)
    return order


# ------------------------------------------------------------ order level
def accept_order(order_id, actor):
    o = db.one("SELECT id, status FROM orders WHERE id=%s", (order_id,))
    if not o:
        raise ApiError("Order not found", 404)
    if o["status"] != "PLACED":
        raise ApiError("Only newly placed orders can be accepted", 409)
    for it in db.query("SELECT id FROM order_items WHERE order_id=%s AND status='NEW'", (order_id,)):
        set_item_status(it["id"], "ACCEPTED", actor)
    order = get_order(order_id)
    emit_room("order_accepted", order, f"session:{order['session_id']}")
    return order


def start_preparation(order_id, actor):
    o = get_order(order_id)
    if o["status"] == "PLACED":
        raise ApiError("Accept the order first", 409)
    for it in o["items"]:
        if it["status"] == "ACCEPTED":
            set_item_status(it["id"], "PREPARING", actor)
    return get_order(order_id)


def reject_order(order_id, reason, actor, cancel=False):
    reason = clean_str(reason, "reason", 255, required=True)
    with db.tx():
        o = _locked_active_session(order_id)
        if cancel:
            if o["status"] in ("REJECTED", "CANCELLED", "SERVED"):
                raise ApiError("Order cannot be cancelled", 409)
            if db.scalar("SELECT COUNT(*) FROM order_items WHERE order_id=%s AND status IN ('READY','SERVED')", (order_id,)):
                raise ApiError("Some items are already ready/served – cancel individual items instead", 409)
        elif o["status"] != "PLACED":
            raise ApiError("Only newly placed orders can be rejected", 409)
        for it in db.query("SELECT id, status FROM order_items WHERE order_id=%s", (order_id,)):
            if it["status"] in CANCELLABLE:
                db.execute("UPDATE order_items SET status='CANCELLED', updated_at=%s WHERE id=%s", (fmt(now_utc()), it["id"]))
                _history(it["id"], it["status"], "CANCELLED", actor["kind"], actor["id"])
        final = "CANCELLED" if cancel else "REJECTED"
        db.execute("UPDATE orders SET status=%s, status_reason=%s, subtotal=0, updated_at=%s WHERE id=%s",
                   (final, reason, fmt(now_utc()), order_id))
        ev = billing_service.evaluate_session(o["session_id"])
    order = get_order(order_id)
    num, sid = o["order_number"], o["session_id"]
    if cancel:
        ns.notify("CUSTOMER", "order_cancelled", "Order cancelled", f"Your order #{num} was cancelled. Reason: {reason}", sid, order_id)
    else:
        ns.notify("CUSTOMER", "order_rejected", "Order rejected", f"Sorry, your order #{num} was rejected. Reason: {reason}", sid, order_id)
    for room in (f"session:{sid}", "admin", "kitchen"):
        emit_room("item_status_updated", {"order_id": order_id, "order_number": num, "order_status": final, "order": order}, room)
    if ev.get("generate_now"):
        billing_service.generate_bill(sid)
    return order
