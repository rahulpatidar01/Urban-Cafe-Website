import logging
import os
import threading
import time
from pathlib import Path

from flask import Flask, jsonify, redirect, request, send_from_directory
from werkzeug.exceptions import HTTPException

from config import Config
from extensions import db, socketio
from utils.http import ApiError

ROOT = Path(__file__).resolve().parent
FRONTEND_DIR = ROOT.parent / "frontend"


def create_app(overrides=None):
    cfg = Config
    serve = cfg.SERVE_FRONTEND and FRONTEND_DIR.is_dir()
    app = Flask(__name__, static_folder=str(FRONTEND_DIR) if serve else None, static_url_path="")
    app.config.from_object(cfg)
    if overrides:
        app.config.update(overrides)
    if not app.config.get("SECRET_KEY") or len(app.config["SECRET_KEY"]) < 24:
        raise RuntimeError("SECRET_KEY must be set (24+ random characters). See .env.example")
    app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
    logging.basicConfig(level=logging.INFO)

    if app.config.get("DEMO_PAYMENTS"):
        app.logger.warning("DEMO_PAYMENTS is ON – fake checkout enabled. Do NOT use this in production.")
    db.init(app.config["DATABASE_URL"])

    from routes import admin, customer, payments, public
    for m in (public, customer, payments, admin):
        app.register_blueprint(m.bp)

    if socketio is not None:
        from sockets import register_socket_events
        socketio.init_app(app, cors_allowed_origins=app.config["CORS_ORIGINS"], async_mode="threading")
        register_socket_events()

    # ----------------------------------------------------------- CORS / headers
    @app.before_request
    def preflight():
        if request.method == "OPTIONS":
            return "", 204

    @app.after_request
    def headers(resp):
        origin = request.headers.get("Origin", "").rstrip("/")
        if origin and origin in app.config["CORS_ORIGINS"]:
            resp.headers["Access-Control-Allow-Origin"] = origin
            resp.headers["Vary"] = "Origin"
            resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-Session-Token"
            resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
            resp.headers["Access-Control-Max-Age"] = "600"
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ------------------------------------------------------------------ errors
    @app.errorhandler(ApiError)
    def api_error(e):
        body = {"success": False, "error": e.message}
        if e.code:
            body["code"] = e.code
        body.update(e.extra)
        return jsonify(body), e.status

    @app.errorhandler(HTTPException)
    def http_error(e):
        return jsonify({"success": False, "error": e.description if request.path.startswith("/api/") else e.name}), e.code

    @app.errorhandler(Exception)
    def crash(e):
        app.logger.exception("Unhandled error")
        return jsonify({"success": False, "error": "Internal server error"}), 500

    @app.teardown_request
    def _cleanup(exc):
        pass

    # --------------------------------------------------------- frontend (dev)
    if serve:
        @app.get("/")
        def home():
            return send_from_directory(FRONTEND_DIR, "index.html")

        @app.get("/admin")
        @app.get("/admin/")
        def admin_home():
            return redirect("/admin/login.html")

    if app.config["START_SCHEDULER"] and not app.config.get("TESTING"):
        start_scheduler(app)
    return app


def start_scheduler(app):
    """Background loop: generates bills when the grace-period countdown expires (also closes idle empty sessions)."""
    from services import billing_service

    def loop():
        while True:
            try:
                with app.app_context():
                    billing_service.process_due_sessions()
            except Exception:
                app.logger.exception("scheduler error")
            time.sleep(app.config["SCHEDULER_INTERVAL"])

    t = threading.Thread(target=loop, name="billing-scheduler", daemon=True)
    t.start()


app = None
try:
    if os.getenv("SECRET_KEY"):
        app = create_app()
except Exception:  # surfaced clearly by `python app.py`
    raise

if __name__ == "__main__":
    if app is None:
        app = create_app()
    port = int(os.getenv("PORT", "5000"))
    if socketio is not None:
        socketio.run(app, host="0.0.0.0", port=port, allow_unsafe_werkzeug=True)
    else:
        app.run(host="0.0.0.0", port=port)
