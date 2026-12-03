import secrets

from extensions import db
from middleware.auth import hash_token, load_customer_ctx, new_session_token
from utils.http import ApiError
from utils.timeutil import fmt, now_utc


def table_by_token(token):
    if not token or len(token) > 64:
        raise ApiError("Invalid QR code", 404, "INVALID_QR")
    t = db.one("SELECT * FROM restaurant_tables WHERE qr_token=%s", (token,))
    if not t:
        raise ApiError("Invalid QR code", 404, "INVALID_QR")
    if not t["is_active"]:
        raise ApiError("This table is currently not available for ordering", 403, "TABLE_INACTIVE")
    return t


def open_session(table_id):
    return db.one("SELECT * FROM table_sessions WHERE active_key=%s", (table_id,))


def verify_table(token):
    t = table_by_token(token)
    s = open_session(t["id"])
    return {"table": {"id": t["id"], "number": t["table_number"], "label": t["label"]},
            "has_active_session": bool(s), "session_status": s["status"] if s else None}


def join_session(table_token, name=None, phone=None, existing_token=None):
    t = table_by_token(table_token)
    # Already a member of this table's open session? reuse (no new token)
    if existing_token:
        ctx = load_customer_ctx(existing_token)
        s = open_session(t["id"])
        if ctx and s and ctx["session_id"] == s["id"]:
            return _join_result(s, t, None, reused=True)
    now = fmt(now_utc())
    session = None
    for _ in range(3):
        session = open_session(t["id"])
        if session:
            break
        try:
            with db.tx():
                db.execute("INSERT INTO table_sessions(table_id, status, active_key, opened_at) VALUES (%s,'ACTIVE',%s,%s)",
                           (t["id"], t["id"], now))
        except db.IntegrityError:
            continue  # someone else opened it at the same moment
    if not session:
        raise ApiError("Could not open a table session, please retry", 503)
    token, th = new_session_token()
    with db.tx():
        cid = None
        if name or phone:
            cid = db.execute("INSERT INTO customers(name, phone, created_at) VALUES (%s,%s,%s)", (name, phone, now))
        db.execute("INSERT INTO session_customers(session_id, customer_id, display_name, token_hash, joined_at) VALUES (%s,%s,%s,%s,%s)",
                   (session["id"], cid, name, th, now))
    return _join_result(session, t, token)


def _join_result(session, table, token, reused=False):
    return {"session_id": session["id"], "access_token": token, "reused": reused,
            "session_status": session["status"],
            "table": {"id": table["id"], "number": table["table_number"], "label": table["label"]}}


def close_session_tx(session_id, now=None):
    """Call inside a transaction."""
    db.execute("UPDATE table_sessions SET status='CLOSED', active_key=NULL, closed_at=%s, billing_due_at=NULL WHERE id=%s",
               (fmt(now or now_utc()), session_id))


def session_status(session_id):
    from services import settings_service as st
    s = db.one("""SELECT s.*, t.table_number, t.label FROM table_sessions s JOIN restaurant_tables t ON t.id = s.table_id
                  WHERE s.id=%s""", (session_id,))
    if not s:
        raise ApiError("Session not found", 404)
    bill = db.one("SELECT id, bill_number, status, payment_method, payable_amount FROM bills WHERE session_id=%s", (session_id,))
    if s["status"] == "ACTIVE" or bill is None:
        pass
    counts = db.one("""SELECT COUNT(*) AS orders FROM orders WHERE session_id=%s AND status NOT IN ('REJECTED','CANCELLED')""", (session_id,))
    return {"session_id": s["id"], "status": s["status"], "table_number": s["table_number"], "table_label": s["label"],
            "opened_at": s["opened_at"], "billing_due_at": s["billing_due_at"] if s["status"] == "ACTIVE" else None,
            "bill_generated_at": s["bill_generated_at"], "closed_at": s["closed_at"],
            "grace_period_seconds": int(float(st.get("grace_period_seconds"))),
            "server_time": fmt(now_utc()).replace(" ", "T") + "Z",
            "bill": bill if s["status"] in ("BILLED", "CLOSED") else None, "order_count": counts["orders"]}
