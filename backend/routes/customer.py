from flask import Blueprint, g, request

from extensions import db
from middleware.auth import require_customer
from services import order_service
from utils.http import json_body, ok

bp = Blueprint("customer", __name__)


@bp.get("/api/customer/notifications")
@require_customer()
def notifications():
    rows = db.query("""SELECT id, type, title, message, order_id, is_read, created_at FROM notifications
                       WHERE audience='CUSTOMER' AND session_id=%s ORDER BY id DESC LIMIT 100""", (g.cust["session_id"],))
    return ok({"notifications": rows, "unread": sum(1 for r in rows if not r["is_read"])})


@bp.post("/api/customer/notifications/read")
@require_customer()
def mark_read():
    ids = (request.get_json(silent=True) or {}).get("ids")
    if ids:
        ids = [int(i) for i in ids[:100]]
        db.execute(f"UPDATE notifications SET is_read=1 WHERE audience='CUSTOMER' AND session_id=%s AND id IN ({','.join(['%s']*len(ids))})",
                   [g.cust["session_id"], *ids])
    else:
        db.execute("UPDATE notifications SET is_read=1 WHERE audience='CUSTOMER' AND session_id=%s", (g.cust["session_id"],))
    return ok({"read": True})


@bp.get("/api/customer/order-history")
@require_customer()
def history():
    """Orders of the current table session (history is scoped to the active session – no accounts needed)."""
    return ok(order_service.session_orders(g.cust["session_id"]))
