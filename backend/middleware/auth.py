import hashlib
import secrets
from functools import wraps

from flask import current_app, g, request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db
from utils.http import ApiError

SALT = "urban-cafe-auth-v1"


def hash_password(pw):
    return generate_password_hash(pw, method="pbkdf2:sha256:600000")


def verify_password(h, pw):
    return check_password_hash(h, pw)


def _ser():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=SALT)


def make_token(kind, uid, role, name):
    return _ser().dumps({"k": kind, "id": uid, "r": role, "n": name})


def read_staff_token(token):
    """Returns actor dict or None. Re-checks the account is still active in the DB."""
    try:
        data = _ser().loads(token, max_age=current_app.config["ADMIN_TOKEN_HOURS"] * 3600)
    except (BadSignature, SignatureExpired):
        return None
    table = "admins" if data["k"] == "admin" else "staff"
    row = db.one(f"SELECT id, name, is_active FROM {table} WHERE id=%s", (data["id"],))
    if not row or not row["is_active"]:
        return None
    return {"kind": data["k"], "id": data["id"], "role": data["r"], "name": row["name"]}


def _bearer():
    h = request.headers.get("Authorization", "")
    return h[7:].strip() if h.lower().startswith("bearer ") else None


def require_roles(*roles):
    """Admins always pass. Staff pass if their role is listed (e.g. 'kitchen', 'counter')."""
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            tok = _bearer()
            actor = read_staff_token(tok) if tok else None
            if not actor:
                raise ApiError("Authentication required", 401)
            if actor["kind"] != "admin" and actor["role"] not in roles:
                raise ApiError("You do not have permission for this action", 403)
            g.actor = actor
            return fn(*a, **kw)
        return wrapper
    return deco


# ------------------------------------------------------------------ customers (table sessions)
def new_session_token():
    t = secrets.token_urlsafe(32)
    return t, hash_token(t)


def hash_token(t):
    return hashlib.sha256(t.encode()).hexdigest()


def load_customer_ctx(token):
    if not token:
        return None
    return db.one(
        """SELECT sc.id AS sc_id, sc.display_name, sc.session_id, s.status AS session_status, s.table_id
           FROM session_customers sc JOIN table_sessions s ON s.id = sc.session_id
           WHERE sc.token_hash=%s""", (hash_token(token),))


def require_customer(session_id=None):
    """Decorator: validates X-Session-Token, optionally that it belongs to <session_id> in the URL."""
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            ctx = load_customer_ctx(request.headers.get("X-Session-Token"))
            if not ctx:
                raise ApiError("Invalid or missing session token. Please scan the table QR code again.", 401)
            sid = kw.get("session_id")
            if sid is not None and int(sid) != ctx["session_id"]:
                raise ApiError("This session does not belong to you", 403)
            g.cust = ctx
            return fn(*a, **kw)
        return wrapper
    return deco
