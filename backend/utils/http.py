import json
from datetime import datetime
from decimal import Decimal

from flask import jsonify, request


class ApiError(Exception):
    def __init__(self, message, status=400, code=None, extra=None):
        super().__init__(message)
        self.message, self.status, self.code, self.extra = message, status, code, extra or {}


def ok(data=None, status=200, **extra):
    body = {"success": True}
    if data is not None:
        body["data"] = data
    body.update(extra)
    return jsonify(body), status


def json_body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError("JSON body required", 400)
    return data


def clean_str(v, field, max_len=255, required=False):
    if v is None:
        if required:
            raise ApiError(f"{field} is required", 422)
        return None
    if not isinstance(v, str):
        v = str(v)
    v = v.strip()
    if required and not v:
        raise ApiError(f"{field} is required", 422)
    if len(v) > max_len:
        raise ApiError(f"{field} is too long (max {max_len})", 422)
    return v or None


def to_decimal(v, field, minimum=0, maximum=1_000_000, required=True):
    if v is None or v == "":
        if required:
            raise ApiError(f"{field} is required", 422)
        return None
    try:
        d = Decimal(str(v))
    except Exception:
        raise ApiError(f"{field} must be a number", 422)
    if d < minimum or d > maximum:
        raise ApiError(f"{field} must be between {minimum} and {maximum}", 422)
    return d


def to_int(v, field, minimum=0, maximum=10**9, required=True):
    if v is None or v == "":
        if required:
            raise ApiError(f"{field} is required", 422)
        return None
    try:
        i = int(v)
    except Exception:
        raise ApiError(f"{field} must be an integer", 422)
    if i < minimum or i > maximum:
        raise ApiError(f"{field} must be between {minimum} and {maximum}", 422)
    return i


def to_bool(v, default=False):
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def client_ip():
    fwd = request.headers.get("X-Forwarded-For", "")
    return (fwd.split(",")[0].strip() if fwd else request.remote_addr) or "unknown"
