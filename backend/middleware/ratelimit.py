"""Tiny in-memory sliding-window rate limiter (per process). For multi-instance deployments put Redis /
Flask-Limiter behind it – the decorator interface stays the same."""
import threading
import time
from functools import wraps

from flask import current_app

from utils.http import ApiError, client_ip

_hits, _lock = {}, threading.Lock()


def rate_limit(limit, seconds, scope="ip"):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if not current_app.config.get("RATE_LIMIT_ENABLED", True):
                return fn(*a, **kw)
            key = (fn.__module__, fn.__name__, client_ip())
            now = time.time()
            with _lock:
                q = [t for t in _hits.get(key, []) if now - t < seconds]
                if len(q) >= limit:
                    raise ApiError("Too many requests, please slow down.", 429)
                q.append(now)
                _hits[key] = q
            return fn(*a, **kw)
        return wrapper
    return deco


def reset_limits():
    with _lock:
        _hits.clear()
