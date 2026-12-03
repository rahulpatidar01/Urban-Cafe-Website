"""Online (Razorpay) and Cash-at-counter payments. All amounts are computed server-side; frontend success is never trusted."""
import hashlib
import json
import secrets

from flask import current_app

from extensions import db
from services import billing_service, notification_service as ns, razorpay_client as rz, session_service
from sockets.events import emit_room
from utils.http import ApiError
from utils.money import D, paise, q2
from utils.timeutil import fmt, now_utc
from services import settings_service as st, audit_service


def _bill_for_session(session_id, lock=False):
    s = db.one("SELECT status FROM table_sessions WHERE id=%s", (session_id,))
    b = db.one("SELECT * FROM bills WHERE session_id=%s" + (db.for_update() if lock else ""), (session_id,))
    if not b or not s or s["status"] == "ACTIVE":
        raise ApiError("Final bill is not generated yet", 409, "NO_BILL")
    if b["status"] == "PAID":
        raise ApiError("This bill is already paid", 409, "ALREADY_PAID")
    return b


# ---------------------------------------------------------------- create
def create_payment(session_id, method, coupon=None):
    method = (method or "").upper()
    if method not in ("ONLINE", "CASH"):
        raise ApiError("method must be ONLINE or CASH", 422)
    now = fmt(now_utc())
    if method == "CASH":
        with db.tx():
            b = _bill_for_session(session_id, lock=True)
            if db.scalar("SELECT COUNT(*) FROM payments WHERE bill_id=%s AND status='PENDING'", (b["id"],)):
                raise ApiError("An online payment is in progress for this bill", 409)
            db.execute("UPDATE payments SET status='CANCELLED', updated_at=%s WHERE bill_id=%s AND method='ONLINE' AND status IN ('CREATED','FAILED')", (now, b["id"]))
            pay = db.one("SELECT id FROM payments WHERE bill_id=%s AND status='CASH_PENDING'", (b["id"],))
            pid = pay["id"] if pay else db.execute(
                "INSERT INTO payments(bill_id, method, amount, discount_amount, status, created_at, updated_at) VALUES (%s,'CASH',%s,0,'CASH_PENDING',%s,%s)",
                (b["id"], b["total_amount"], now, now))
            db.execute("UPDATE bills SET status='CASH_PENDING', payment_method='CASH', discount_amount=0, discount_offer_id=NULL, discount_label=NULL, "
                       "payable_amount=total_amount, updated_at=%s WHERE id=%s", (now, b["id"]))
        if not pay:
            ns.notify("ADMIN", "cash_pending", "Cash payment pending", f"Table {b['table_number']} will pay ₹{b['total_amount']:.2f} in cash ({b['bill_number']}).", session_id)
            emit_room("payment_pending", {"bill_id": b["id"], "table_number": b["table_number"], "amount": b["total_amount"]}, "admin")
        ns.notify("CUSTOMER", "cash_pending", "Pay at the counter", f"Please pay ₹{b['total_amount']:.2f} at the counter. We will confirm once cash is received.", session_id)
        return {"payment_id": pid, "method": "CASH", "status": "CASH_PENDING", "amount": b["total_amount"]}

    # ONLINE
    with db.tx():
        b = _bill_for_session(session_id, lock=True)
        if db.scalar("SELECT COUNT(*) FROM payments WHERE bill_id=%s AND status='PENDING'", (b["id"],)):
            raise ApiError("A payment for this bill is being processed. Please wait a moment.", 409)
        offer = billing_service.find_offer(b["total_amount"], "ONLINE", coupon)
        amt = billing_service.calculate_amounts(b["subtotal"], b["tax_percent"], offer, st.get("discount_before_tax") == "1")
        payable = amt["payable_amount"]
        if payable <= 0:
            raise ApiError("Nothing to pay", 409)
    demo = bool(current_app.config.get("DEMO_PAYMENTS"))
    if demo:   # no gateway call – the demo checkout page completes this payment
        order = {"id": "demo_order_" + secrets.token_hex(8)}
    else:
        order = rz.create_order(paise(payable), f"{b['bill_number']}-{int(now_utc().timestamp())}",
                                {"bill_id": str(b["id"]), "bill_number": b["bill_number"], "table": b["table_number"]})
    with db.tx():
        b = _bill_for_session(session_id, lock=True)
        db.execute("UPDATE payments SET status='CANCELLED', updated_at=%s WHERE bill_id=%s AND method IN ('ONLINE','CASH') AND status IN ('CREATED','FAILED','CASH_PENDING')", (now, b["id"]))
        pid = db.execute(
            """INSERT INTO payments(bill_id, method, amount, discount_amount, offer_id, status, razorpay_order_id, created_at, updated_at)
               VALUES (%s,'ONLINE',%s,%s,%s,'CREATED',%s,%s,%s)""",
            (b["id"], payable, amt["discount_amount"], offer["id"] if offer else None, order["id"], now, now))
        label = None
        if offer:
            label = f"{offer['name']}" + (f" ({offer['code']})" if offer["code"] else "")
        db.execute("UPDATE bills SET status='UNPAID', payment_method='ONLINE', discount_amount=%s, discount_offer_id=%s, discount_label=%s, "
                   "payable_amount=%s, updated_at=%s WHERE id=%s", (amt["discount_amount"], offer["id"] if offer else None, label, payable, now, b["id"]))
    cafe = st.get("cafe_name")
    return {"payment_id": pid, "demo": demo, "key_id": None if demo else current_app.config["RAZORPAY_KEY_ID"], "razorpay_order_id": order["id"],
            "amount_paise": paise(payable), "amount": float(payable), "discount_amount": float(amt["discount_amount"]),
            "currency": "INR", "name": cafe, "description": f"Bill {b['bill_number']} – Table {b['table_number']}"}


# ---------------------------------------------------------------- settle
def _record_event(event_id, source, event_type, payment_id, payload, outcome=None):
    try:
        db.execute("INSERT INTO payment_events(event_id, payment_id, source, event_type, outcome, payload, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                   (event_id, payment_id, source, event_type, outcome, (payload or "")[:60000], fmt(now_utc())))
        return True
    except db.IntegrityError:
        return False  # already processed => idempotent


def _set_event_outcome(event_id, outcome):
    db.execute("UPDATE payment_events SET outcome=%s WHERE event_id=%s", (outcome, event_id))


def settle_online(payment_id, rp_payment_id, signature=None):
    """Idempotent. Returns 'PAID' | 'ALREADY_PAID' | 'DUPLICATE'."""
    now = fmt(now_utc())
    with db.tx():
        p = db.one("SELECT * FROM payments WHERE id=%s" + db.for_update(), (payment_id,))
        if p["status"] == "SUCCESS":
            return "ALREADY_PAID"
        b = db.one("SELECT * FROM bills WHERE id=%s" + db.for_update(), (p["bill_id"],))
        if b["status"] == "PAID" or p["status"] == "CANCELLED":
            # money was captured twice (or the payment was superseded, e.g. the bill was reopened/changed meanwhile) -> flag for manual refund, never double-settle
            db.execute("UPDATE payments SET status='FAILED', razorpay_payment_id=%s, failure_reason=%s, updated_at=%s WHERE id=%s",
                       (rp_payment_id, "Duplicate capture – refund required", now, payment_id))
            outcome = "DUPLICATE"
        else:
            db.execute("""UPDATE payments SET status='SUCCESS', success_key=%s, razorpay_payment_id=%s, razorpay_signature=%s, failure_reason=NULL, updated_at=%s WHERE id=%s""",
                       (b["id"], rp_payment_id, signature, now, payment_id))
            db.execute("UPDATE payments SET status='CANCELLED', updated_at=%s WHERE bill_id=%s AND id<>%s AND status IN ('CREATED','FAILED','CASH_PENDING','PENDING')",
                       (now, b["id"], payment_id))
            db.execute("""UPDATE bills SET status='PAID', payment_method='ONLINE', paid_at=%s, discount_amount=%s, discount_offer_id=%s,
                          payable_amount=%s, updated_at=%s WHERE id=%s""",
                       (now, p["discount_amount"], p["offer_id"], p["amount"], now, b["id"]))
            session_service.close_session_tx(b["session_id"])
            outcome = "PAID"
    if outcome == "DUPLICATE":
        ns.notify("ADMIN", "payment_duplicate", "Duplicate payment – refund needed",
                  f"Bill {b['bill_number']} was already paid; Razorpay payment {rp_payment_id} must be refunded.", b["session_id"])
        return outcome
    _announce_paid(b, p["amount"], "ONLINE")
    return outcome


def _announce_paid(b, amount, method):
    sid = b["session_id"]
    ns.notify("CUSTOMER", "payment_success", "Payment successful", "Payment successful! Thank you for visiting Urban Café.", sid)
    ns.notify("ADMIN", "payment_received", f"Payment received – Table {b['table_number']}",
              f"₹{float(amount):.2f} received via {method.title()} for bill {b['bill_number']}.", sid)
    for room in (f"session:{sid}", "admin"):
        emit_room("payment_received", {"session_id": sid, "bill_id": b["id"], "method": method, "amount": float(amount)}, room)
    emit_room("session_closed", {"session_id": sid}, f"session:{sid}")


def verify_payment(session_id, rz_order_id, rz_payment_id, signature):
    p = db.one("""SELECT p.* FROM payments p JOIN bills b ON b.id=p.bill_id
                  WHERE p.razorpay_order_id=%s AND b.session_id=%s""", (rz_order_id, session_id))
    if not p:
        raise ApiError("Payment not found for this table", 404)
    ev_id = f"verify:{rz_payment_id}"
    if not rz.verify_checkout_signature(rz_order_id, rz_payment_id, signature):
        _record_event(ev_id + ":bad", "checkout", "signature_invalid", p["id"], json.dumps({"order": rz_order_id}), "REJECTED")
        raise ApiError("Payment signature verification failed", 400, "BAD_SIGNATURE")
    first = _record_event(ev_id, "checkout", "verify", p["id"], json.dumps({"order": rz_order_id, "payment": rz_payment_id}))
    outcome = settle_online(p["id"], rz_payment_id, signature)
    if first:
        _set_event_outcome(ev_id, outcome)
    return {"status": "PAID" if outcome in ("PAID", "ALREADY_PAID") else outcome, "outcome": outcome}


def handle_webhook(raw_body, signature, event_id_header):
    if not rz.verify_webhook_signature(raw_body, signature):
        raise ApiError("Invalid webhook signature", 400)
    try:
        evt = json.loads(raw_body.decode())
    except Exception:
        raise ApiError("Bad payload", 400)
    event_id = event_id_header or hashlib.sha256(raw_body).hexdigest()
    etype = evt.get("event", "")
    ent = ((evt.get("payload") or {}).get("payment") or {}).get("entity") or {}
    rz_order_id, rz_payment_id = ent.get("order_id"), ent.get("id")
    p = db.one("SELECT * FROM payments WHERE razorpay_order_id=%s", (rz_order_id,)) if rz_order_id else None
    if not _record_event(event_id, "webhook", etype, p["id"] if p else None, raw_body.decode()[:60000]):
        return {"status": "duplicate_ignored"}
    if not p:
        _set_event_outcome(event_id, "UNKNOWN_ORDER")
        return {"status": "ignored"}
    if etype in ("payment.captured", "order.paid"):
        if int(ent.get("amount", -1)) != paise(p["amount"]):
            _set_event_outcome(event_id, "AMOUNT_MISMATCH")
            ns.notify("ADMIN", "payment_mismatch", "Payment amount mismatch", f"Razorpay payment {rz_payment_id} amount does not match the bill. Check manually.", None)
            return {"status": "amount_mismatch"}
        out = settle_online(p["id"], rz_payment_id)
        _set_event_outcome(event_id, out)
        return {"status": out.lower()}
    if etype == "payment.failed":
        reason = (ent.get("error_description") or "Payment failed")[:250]
        now = fmt(now_utc())
        if db.execute_rc("UPDATE payments SET status='FAILED', failure_reason=%s, updated_at=%s WHERE id=%s AND status IN ('CREATED','PENDING')", (reason, now, p["id"])):
            b = db.one("SELECT session_id, bill_number, table_number FROM bills WHERE id=%s", (p["bill_id"],))
            ns.notify("CUSTOMER", "payment_failed", "Payment failed", f"Your payment could not be completed ({reason}). You can try again or pay at the counter.", b["session_id"])
            ns.notify("ADMIN", "payment_failed", "Online payment failed", f"Table {b['table_number']}: {reason}", b["session_id"])
            emit_room("payment_failed", {"session_id": b["session_id"], "reason": reason}, f"session:{b['session_id']}")
        _set_event_outcome(event_id, "FAILED")
        return {"status": "failed_recorded"}
    if etype == "payment.authorized":
        db.execute("UPDATE payments SET status='PENDING', updated_at=%s WHERE id=%s AND status IN ('CREATED','FAILED')", (fmt(now_utc()), p["id"]))
        b = db.one("SELECT session_id FROM bills WHERE id=%s", (p["bill_id"],))
        ns.notify("CUSTOMER", "payment_pending", "Payment pending", "Your payment is being processed. We will confirm shortly.", b["session_id"])
        _set_event_outcome(event_id, "PENDING")
        return {"status": "pending"}
    _set_event_outcome(event_id, "IGNORED")
    return {"status": "ignored"}


def mark_failed_by_customer(session_id, rz_order_id, reason):
    """Checkout modal reported a failure/dismissal. Informational only – never used to mark anything paid."""
    p = db.one("""SELECT p.id, p.status FROM payments p JOIN bills b ON b.id=p.bill_id WHERE p.razorpay_order_id=%s AND b.session_id=%s""", (rz_order_id, session_id))
    if p and p["status"] == "CREATED":
        db.execute("UPDATE payments SET failure_reason=%s, updated_at=%s WHERE id=%s", ((reason or "Cancelled")[:250], fmt(now_utc()), p["id"]))
    return True


# ------------------------------------------------------------------ cash
def confirm_cash(bill_id, actor):
    now = fmt(now_utc())
    with db.tx():
        b = db.one("SELECT * FROM bills WHERE id=%s" + db.for_update(), (bill_id,))
        if not b:
            raise ApiError("Bill not found", 404)
        if b["status"] == "PAID":
            raise ApiError("Bill already paid", 409, "ALREADY_PAID")
        p = db.one("SELECT * FROM payments WHERE bill_id=%s AND method='CASH' AND status='CASH_PENDING'", (bill_id,))
        if b["status"] != "CASH_PENDING" or not p:
            raise ApiError("Customer has not selected cash payment for this bill", 409)
        db.execute("""UPDATE payments SET status='SUCCESS', success_key=%s, confirmed_by_staff_id=%s, confirmed_by_name=%s, updated_at=%s WHERE id=%s""",
                   (bill_id, actor["id"] if actor["kind"] == "staff" else None, actor["name"], now, p["id"]))
        db.execute("UPDATE bills SET status='PAID', payment_method='CASH', paid_at=%s, discount_amount=0, discount_offer_id=NULL, discount_label=NULL, "
                   "payable_amount=total_amount, updated_at=%s WHERE id=%s", (now, now, bill_id))
        session_service.close_session_tx(b["session_id"])
        audit_service.log("cash_confirmed", "bill", bill_id, {"amount": b["total_amount"], "by": actor["name"]}, actor=actor)
    _announce_paid(b, b["total_amount"], "CASH")
    return db.one("SELECT * FROM bills WHERE id=%s", (bill_id,))


# ------------------------------------------------------------------ demo mode
def demo_complete(session_id, payment_id, outcome):
    """Completes a DEMO payment. Only works when DEMO_PAYMENTS=true; otherwise the endpoint behaves as if it does not exist."""
    if not current_app.config.get("DEMO_PAYMENTS"):
        raise ApiError("Not found", 404)
    p = db.one("""SELECT p.* FROM payments p JOIN bills b ON b.id=p.bill_id
                  WHERE p.id=%s AND b.session_id=%s AND p.method='ONLINE'""", (payment_id, session_id))
    if not p or not (p["razorpay_order_id"] or "").startswith("demo_order_"):
        raise ApiError("Demo payment not found", 404)
    if p["status"] == "SUCCESS":
        return {"status": "PAID", "outcome": "ALREADY_PAID"}
    if p["status"] not in ("CREATED", "FAILED"):
        raise ApiError("This payment can no longer be completed", 409)
    if outcome == "success":
        out = settle_online(p["id"], "demo_pay_" + secrets.token_hex(6), None)
        _record_event("demo:" + str(p["id"]) + ":" + secrets.token_hex(3), "demo", "demo.success", p["id"], "{}", out)
        return {"status": "PAID" if out in ("PAID", "ALREADY_PAID") else out, "outcome": out}
    reason = "Demo: payment failed (simulated)"
    db.execute("UPDATE payments SET status='FAILED', failure_reason=%s, updated_at=%s WHERE id=%s", (reason, fmt(now_utc()), p["id"]))
    b = db.one("SELECT session_id, table_number FROM bills WHERE id=%s", (p["bill_id"],))
    ns.notify("CUSTOMER", "payment_failed", "Payment failed", "Your payment could not be completed. You can try again or pay at the counter.", b["session_id"])
    ns.notify("ADMIN", "payment_failed", "Online payment failed", f"Table {b['table_number']}: {reason}", b["session_id"])
    emit_room("payment_failed", {"session_id": b["session_id"], "reason": reason}, f"session:{b['session_id']}")
    _record_event("demo:" + str(p["id"]) + ":" + secrets.token_hex(3), "demo", "demo.failed", p["id"], "{}", "FAILED")
    return {"status": "FAILED", "outcome": "FAILED"}
