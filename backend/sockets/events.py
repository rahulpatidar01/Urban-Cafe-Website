"""Socket.IO rooms:  session:<id> (customers of one table session) · admin (admins + counter staff) · kitchen (admins + kitchen staff).
Every connection must authenticate (staff JWT-style token or customer session token)."""
from flask import request

from extensions import socketio
from middleware.auth import load_customer_ctx, read_staff_token


def emit_room(event, data, room):
    if socketio is None:
        return
    try:
        socketio.emit(event, data, to=room)
    except Exception:  # never let a socket problem break an order / payment
        pass


def register_socket_events():
    if socketio is None:
        return

    @socketio.on("connect")
    def on_connect(auth=None):
        from flask_socketio import join_room
        auth = auth or {}
        kind, token = auth.get("kind"), auth.get("token")
        if kind == "customer":
            ctx = load_customer_ctx(token)
            if not ctx:
                return False
            join_room(f"session:{ctx['session_id']}")
            return True
        if kind == "staff":
            actor = read_staff_token(token or "")
            if not actor:
                return False
            if actor["kind"] == "admin":
                join_room("admin"); join_room("kitchen")
            elif actor["role"] == "kitchen":
                join_room("kitchen")
            elif actor["role"] == "counter":
                join_room("admin")
            return True
        return False
