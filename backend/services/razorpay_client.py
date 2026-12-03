"""Minimal Razorpay REST client (Orders API) + signature helpers. Secrets only ever live on the server."""
import base64
import hashlib
import hmac
import json
import urllib.error
import urllib.request

from flask import current_app

from utils.http import ApiError


def configured():
    c = current_app.config
    return bool(c.get("RAZORPAY_KEY_ID") and c.get("RAZORPAY_KEY_SECRET"))


def create_order(amount_paise, receipt, notes=None):
    if not configured():
        raise ApiError("Online payments are not configured yet. Please choose Cash at Counter.", 503, "GATEWAY_NOT_CONFIGURED")
    c = current_app.config
    auth = base64.b64encode(f"{c['RAZORPAY_KEY_ID']}:{c['RAZORPAY_KEY_SECRET']}".encode()).decode()
    body = json.dumps({"amount": amount_paise, "currency": "INR", "receipt": receipt[:40], "notes": notes or {}}).encode()
    req = urllib.request.Request("https://api.razorpay.com/v1/orders", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Basic {auth}"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        current_app.logger.error("Razorpay order error: %s %s", e.code, e.read()[:300])
        raise ApiError("Payment gateway error. Please try again.", 502)
    except Exception as e:  # noqa
        current_app.logger.error("Razorpay unreachable: %s", e)
        raise ApiError("Payment gateway unreachable. Please try again.", 502)


def verify_checkout_signature(order_id, payment_id, signature):
    secret = current_app.config.get("RAZORPAY_KEY_SECRET", "")
    if not (secret and order_id and payment_id and signature):
        return False
    exp = hmac.new(secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(exp, str(signature))


def verify_webhook_signature(raw_body, signature):
    secret = current_app.config.get("RAZORPAY_WEBHOOK_SECRET", "")
    if not (secret and signature):
        return False
    exp = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(exp, signature)
