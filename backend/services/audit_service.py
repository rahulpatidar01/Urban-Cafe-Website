import json

from flask import g, has_request_context

from extensions import db
from utils.http import client_ip
from utils.timeutil import fmt, now_utc


def log(action, entity=None, entity_id=None, details=None, actor=None):
    actor = actor or (getattr(g, "actor", None) if has_request_context() else None) or {}
    ip = client_ip() if has_request_context() else None
    db.execute(
        """INSERT INTO admin_activity_logs(actor_type, actor_id, actor_name, action, entity, entity_id, details, ip_address, created_at)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (actor.get("kind", "system"), actor.get("id"), actor.get("name"), action, entity,
         None if entity_id is None else str(entity_id),
         json.dumps(details, default=str)[:4000] if details is not None else None, ip, fmt(now_utc())))
