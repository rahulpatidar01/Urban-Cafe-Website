"""Automatic bill generation, offers and discount maths.

Rules implemented
 1. Every non-cancelled item of every order in the table session must be SERVED.
 2. When that happens a countdown (grace period, default 120 s, admin-configurable) starts: sessions.billing_due_at.
 3. Any new order resets the countdown (billing_due_at -> NULL; it starts again when everything is served).
 4. When the countdown expires the single combined bill is generated, the session is locked (BILLED).
 5. The session closes after verified online payment or staff-confirmed cash.
"""
import json
from datetime import timedelta

from extensions import db
from services import notification_service as ns, settings_service as st
from sockets.events import emit_room
from utils.http import ApiError
from utils.money import D, q2
from utils.timeutil import fmt, now_utc, parse, to_ist


# ------------------------------------------------------------------ maths
def offer_discount(offer, base):
    base = D(base)
    if offer["discount_type"] == "PERCENT":
        d = base * D(offer["discount_value"]) / 100
    else:
        d = D(offer["discount_value"])
    if offer.get("max_discount") not in (None, "") and D(offer["max_discount"]) > 0:
        d = min(d, D(offer["max_discount"]))
    return q2(max(D(0), min(d, base)))


def calculate_amounts(subtotal, tax_percent, offer=None, before_tax=False):
    subtotal, pct = q2(subtotal), D(tax_percent)
    tax = q2(subtotal * pct / 100)
    total = q2(subtotal + tax)
    if not offer:
        return {"subtotal": subtotal, "tax_amount": tax, "total_amount": total, "discount_amount": D("0.00"), "payable_amount": total}
    if before_tax:
        disc_pre = offer_discount(offer, subtotal)
        payable = q2((subtotal - disc_pre) + q2((subtotal - disc_pre) * pct / 100))
    else:
        payable = q2(total - offer_discount(offer, total))
    payable = max(D(0), payable)
    return {"subtotal": subtotal, "tax_amount": tax, "total_amount": total,
            "discount_amount": q2(total - payable), "payable_amount": payable}


def find_offer(total_amount, method="ONLINE", coupon=None):
    """Best currently valid offer for this payment method (or the coupon, if one is supplied)."""
    now = now_utc()
    rows = db.query("SELECT * FROM offers WHERE is_active=1")
    best, best_d = None, D(0)
    coupon = (coupon or "").strip().upper()
    for o in rows:
        if o["valid_from"] and parse(o["valid_from"]) > now:
            continue
        if o["valid_until"] and parse(o["valid_until"]) < now:
            continue
        if o["online_only"] and method != "ONLINE":
            continue
        if D(total_amount) < D(o["min_order_value"]):
            continue
        if coupon:
            if (o["code"] or "").upper() != coupon:
                continue
        elif not o["auto_apply"]:
            continue
        d = offer_discount(o, total_amount)
        if d > best_d:
            best, best_d = o, d
    if coupon and not best:
        raise ApiError("Coupon is invalid, expired or not applicable to this bill", 422, "BAD_COUPON")
    return best


# ---------------------------------------------------------------- countdown
def evaluate_session(session_id):
    """Call inside the transaction that changed an order/item. Never generates the bill itself (caller does after commit)."""
    s = db.one("SELECT id, status, billing_due_at FROM table_sessions WHERE id=%s", (session_id,))
    if not s or s["status"] != "ACTIVE":
        return {}
    items = db.query("""SELECT oi.status FROM order_items oi JOIN orders o ON o.id=oi.order_id
                        WHERE o.session_id=%s AND oi.status<>'CANCELLED'""", (session_id,))
    all_served = bool(items) and all(i["status"] == "SERVED" for i in items)
    if not all_served:
        db.execute("UPDATE table_sessions SET billing_due_at=NULL WHERE id=%s", (session_id,))
        return {}
    grace = int(float(st.get("grace_period_seconds")))
    if grace <= 0:
        return {"generate_now": True}
    if not s["billing_due_at"]:
        db.execute("UPDATE table_sessions SET billing_due_at=%s WHERE id=%s",
                   (fmt(now_utc() + timedelta(seconds=grace)), session_id))
    return {}


def process_due_sessions():
    """Run by the background scheduler: generate bills whose countdown expired, close idle empty sessions."""
    now = now_utc()
    made = []
    for r in db.query("SELECT id FROM table_sessions WHERE status='ACTIVE' AND billing_due_at IS NOT NULL AND billing_due_at<=%s", (now,)):
        if generate_bill(r["id"]):
            made.append(r["id"])
    idle = int(float(st.get("idle_session_minutes")))
    if idle > 0:
        cutoff = now - timedelta(minutes=idle)
        from services import session_service
        for r in db.query("""SELECT s.id FROM table_sessions s WHERE s.status='ACTIVE' AND s.opened_at<=%s
                             AND NOT EXISTS (SELECT 1 FROM orders o WHERE o.session_id=s.id AND o.status NOT IN ('REJECTED','CANCELLED'))""", (cutoff,)):
            with db.tx():
                session_service.close_session_tx(r["id"])
    return made


# ----------------------------------------------------------------- generate
def generate_bill(session_id):
    now = now_utc()
    with db.tx():
        s = db.one("SELECT * FROM table_sessions WHERE id=%s" + db.for_update(), (session_id,))
        if not s or s["status"] != "ACTIVE":
            return None
        rows = db.query("""SELECT oi.*, o.order_number FROM order_items oi JOIN orders o ON o.id=oi.order_id
                           WHERE o.session_id=%s AND oi.status<>'CANCELLED' ORDER BY o.id, oi.id""", (session_id,))
        if not rows or any(r["status"] != "SERVED" for r in rows):
            return None
        settings = st.all_settings()
        sub = q2(sum((D(r["line_total"]) for r in rows), D(0)))
        amt = calculate_amounts(sub, settings["tax_percent"])
        table = db.one("SELECT table_number FROM restaurant_tables WHERE id=%s", (s["table_id"],))
        snapshot = json.dumps({k: settings[k] for k in ("cafe_name", "cafe_tagline", "cafe_address", "cafe_phone", "cafe_email", "gstin", "bill_footer")})
        existing = db.one("SELECT id, revision, total_amount FROM bills WHERE session_id=%s", (session_id,))
        if existing:  # session was re-opened by staff: update the SAME bill (audited), never a second bill
            bill_id, rev = existing["id"], existing["revision"] + 1
            db.execute("DELETE FROM bill_items WHERE bill_id=%s", (bill_id,))
            db.execute("""UPDATE bills SET subtotal=%s, tax_name=%s, tax_percent=%s, tax_amount=%s, total_amount=%s, discount_amount=0,
                          discount_offer_id=NULL, discount_label=NULL, payable_amount=%s, status='UNPAID', payment_method=NULL,
                          revision=%s, cafe_snapshot=%s, updated_at=%s WHERE id=%s""",
                       (amt["subtotal"], settings["tax_name"], settings["tax_percent"], amt["tax_amount"], amt["total_amount"],
                        amt["total_amount"], rev, snapshot, fmt(now), bill_id))
            from services import audit_service
            audit_service.log("bill_regenerated", "bill", bill_id, {"revision": rev, "previous_total": existing["total_amount"],
                                                                      "new_total": float(amt["total_amount"])}, actor={"kind": "system"})
        else:
            bill_id = db.execute(
                """INSERT INTO bills(session_id, table_id, table_number, subtotal, tax_name, tax_percent, tax_amount, total_amount,
                   discount_amount, payable_amount, status, revision, cafe_snapshot, created_at, updated_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,0,%s,'UNPAID',1,%s,%s,%s)""",
                (session_id, s["table_id"], table["table_number"], amt["subtotal"], settings["tax_name"], settings["tax_percent"],
                 amt["tax_amount"], amt["total_amount"], amt["total_amount"], snapshot, fmt(now), fmt(now)))
            num = f"UC-{to_ist(now).strftime('%Y%m%d')}-{bill_id:04d}"
            db.execute("UPDATE bills SET bill_number=%s WHERE id=%s", (num, bill_id))
        for r in rows:
            db.execute("""INSERT INTO bill_items(bill_id, order_id, order_number, order_item_id, category_name, product_name, variant_name,
                          unit_price, quantity, line_total) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                       (bill_id, r["order_id"], r["order_number"], r["id"], r["category_name"], r["product_name"], r["variant_name"],
                        r["unit_price"], r["quantity"], r["line_total"]))
        db.execute("UPDATE table_sessions SET status='BILLED', bill_generated_at=%s, billing_due_at=NULL WHERE id=%s", (fmt(now), session_id))
    bill = db.one("SELECT bill_number, total_amount, table_number FROM bills WHERE id=%s", (bill_id,))
    ns.notify("CUSTOMER", "bill_generated", "Final bill generated", "Your final bill has been generated. Please choose how you would like to pay.", session_id)
    ns.notify("ADMIN", "bill_generated", f"Bill {bill['bill_number']}", f"Table {bill['table_number']} bill generated: ₹{bill['total_amount']:.2f}", session_id)
    for room in (f"session:{session_id}", "admin"):
        emit_room("bill_generated", {"session_id": session_id, "bill_id": bill_id, "bill_number": bill["bill_number"]}, room)
    return bill_id


# --------------------------------------------------------------------- read
def get_bill(session_id, include_preview=True):
    b = db.one("SELECT * FROM bills WHERE session_id=%s", (session_id,))
    s = db.one("SELECT status, opened_at FROM table_sessions WHERE id=%s", (session_id,))
    if not b or not s or s["status"] == "ACTIVE":
        raise ApiError("The final bill has not been generated yet", 404, "NO_BILL")
    return bill_dict(b, s, include_preview)


def bill_dict(b, s=None, include_preview=True):
    items = db.query("SELECT * FROM bill_items WHERE bill_id=%s ORDER BY id", (b["id"],))
    b["cafe"] = json.loads(b.pop("cafe_snapshot") or "{}")
    b["items"] = items
    b["order_numbers"] = sorted({i["order_number"] for i in items})
    pays = db.query("""SELECT id, method, amount, discount_amount, status, created_at, updated_at, failure_reason, confirmed_by_name
                       FROM payments WHERE bill_id=%s ORDER BY id DESC""", (b["id"],))
    b["payments"] = pays
    if s:
        b["session_opened_at"] = s["opened_at"]
    b["online_preview"] = None
    if include_preview and b["status"] != "PAID":
        offer = find_offer(b["total_amount"], "ONLINE")
        before = st.get("discount_before_tax") == "1"
        if offer:
            amt = calculate_amounts(b["subtotal"], b["tax_percent"], offer, before)
            b["online_preview"] = {"offer_id": offer["id"], "offer_name": offer["name"], "discount_amount": float(amt["discount_amount"]),
                                   "payable_amount": float(amt["payable_amount"])}
    return b


# ------------------------------------------------------------------- reopen
def reopen_in_tx(session_id, actor, reason, notify_customer=True):
    """Call INSIDE a transaction. Unlocks a BILLED, unpaid session so more items can be ordered.
    The same bill is regenerated (revision +1) once everything is served again - never a second bill."""
    from services import audit_service
    s = db.one("SELECT * FROM table_sessions WHERE id=%s" + db.for_update(), (session_id,))
    if not s or s["status"] != "BILLED":
        raise ApiError("Only a billed, unpaid session can be reopened", 409)
    b = db.one("SELECT * FROM bills WHERE session_id=%s", (session_id,))
    if b["status"] == "PAID":
        raise ApiError("Bill is already paid", 409, "ALREADY_PAID")
    if db.scalar("SELECT COUNT(*) FROM payments WHERE bill_id=%s AND status IN ('PENDING','SUCCESS')", (b["id"],)):
        raise ApiError("An online payment is in progress for this bill. Please wait for it to finish, then ask staff to add more items.",
                       409, "PAYMENT_IN_PROGRESS")
    db.execute("UPDATE payments SET status='CANCELLED', updated_at=%s WHERE bill_id=%s AND status IN ('CREATED','CASH_PENDING','FAILED')",
               (fmt(now_utc()), b["id"]))
    db.execute("UPDATE bills SET status='UNPAID', payment_method=NULL, discount_amount=0, discount_offer_id=NULL, discount_label=NULL, "
               "payable_amount=total_amount, updated_at=%s WHERE id=%s", (fmt(now_utc()), b["id"]))
    db.execute("UPDATE table_sessions SET status='ACTIVE', billing_due_at=NULL WHERE id=%s", (session_id,))
    audit_service.log("session_reopened", "session", session_id, {"reason": reason, "bill": b["bill_number"]}, actor=actor)
    return b


def reopen_session(session_id, actor, reason):
    """Staff-only manual reopen (still available). Customers can now also just place a new order - see order_service.create_order."""
    with db.tx():
        reopen_in_tx(session_id, actor, reason)
    ns.notify("CUSTOMER", "session_reopened", "You can order more", "The restaurant re-opened your table so you can add more items. A fresh combined bill will be generated.", session_id)
    emit_room("session_reopened", {"session_id": session_id}, f"session:{session_id}")
    return True
