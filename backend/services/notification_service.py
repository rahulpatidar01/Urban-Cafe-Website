"""Persist every notification in MySQL, push it over Socket.IO, and (optionally) forward to SMS/WhatsApp."""
import json
import urllib.request

from flask import current_app

from extensions import db, socketio
from sockets.events import emit_room
from utils.timeutil import fmt, now_utc, to_api


def _room(audience, session_id):
    return {"CUSTOMER": f"session:{session_id}", "ADMIN": "admin", "KITCHEN": "kitchen"}[audience]


def notify(audience, ntype, title, message, session_id=None, order_id=None, data=None):
    now = now_utc()
    nid = db.execute(
        """INSERT INTO notifications(audience, session_id, type, title, message, order_id, is_read, created_at)
           VALUES (%s,%s,%s,%s,%s,%s,0,%s)""",
        (audience, session_id, ntype, title, message[:500], order_id, fmt(now)))
    payload = {"id": nid, "type": ntype, "title": title, "message": message, "order_id": order_id,
               "session_id": session_id, "is_read": 0, "created_at": to_api(now), "data": data or {}}
    emit_room("notification_created", payload, _room(audience, session_id))
    db.execute("INSERT INTO notification_deliveries(notification_id, channel, status, provider_response, created_at) VALUES (%s,'SOCKET',%s,NULL,%s)",
               (nid, "SENT" if socketio is not None else "SKIPPED", fmt(now)))
    if audience == "CUSTOMER":
        _external(nid, session_id, title, message)
    return payload


def _external(nid, session_id, title, message):
    """Optional SMS / WhatsApp through your own provider relay (SMS_WEBHOOK_URL). Skipped when not configured."""
    url = current_app.config.get("SMS_WEBHOOK_URL")
    if not url or session_id is None:
        return
    phones = db.query("""SELECT DISTINCT c.phone FROM session_customers sc JOIN customers c ON c.id = sc.customer_id
                         WHERE sc.session_id=%s AND c.phone IS NOT NULL""", (session_id,))
    for p in phones:
        status, resp = "SENT", None
        try:
            req = urllib.request.Request(url, data=json.dumps({"to": p["phone"], "title": title, "message": message}).encode(),
                                         headers={"Content-Type": "application/json",
                                                  "Authorization": "Bearer " + current_app.config.get("SMS_WEBHOOK_TOKEN", "")})
            with urllib.request.urlopen(req, timeout=5) as r:
                resp = str(r.status)
        except Exception as e:  # noqa
            status, resp = "FAILED", str(e)[:400]
        db.execute("INSERT INTO notification_deliveries(notification_id, channel, status, provider_response, created_at) VALUES (%s,'SMS',%s,%s,%s)",
                   (nid, status, resp, fmt(now_utc())))
