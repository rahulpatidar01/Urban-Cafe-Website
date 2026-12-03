from flask import Blueprint, g, request

from middleware.auth import require_customer, require_roles
from middleware.ratelimit import rate_limit
from services import payment_service
from utils.http import ApiError, clean_str, json_body, ok, to_int

bp = Blueprint("payments", __name__)


@bp.post("/api/payments/create")
@rate_limit(20, 60)
@require_customer()
def create():
    d = json_body()
    return ok(payment_service.create_payment(g.cust["session_id"], d.get("method"), clean_str(d.get("coupon"), "coupon", 40)), 201)


@bp.post("/api/payments/verify")
@rate_limit(30, 60)
@require_customer()
def verify():
    d = json_body()
    return ok(payment_service.verify_payment(g.cust["session_id"], clean_str(d.get("razorpay_order_id"), "razorpay_order_id", 64, True),
                                             clean_str(d.get("razorpay_payment_id"), "razorpay_payment_id", 64, True),
                                             clean_str(d.get("razorpay_signature"), "razorpay_signature", 255, True)))


@bp.post("/api/payments/failed")
@require_customer()
def failed():
    d = json_body()
    payment_service.mark_failed_by_customer(g.cust["session_id"], clean_str(d.get("razorpay_order_id"), "razorpay_order_id", 64, True), clean_str(d.get("reason"), "reason", 250))
    return ok({"recorded": True})


@bp.post("/api/payments/webhook")
def webhook():
    # raw bytes are required for signature verification – do not parse before verifying
    res = payment_service.handle_webhook(request.get_data(), request.headers.get("X-Razorpay-Signature", ""),
                                         request.headers.get("X-Razorpay-Event-Id", ""))
    return ok(res)


@bp.post("/api/payments/cash/confirm")
@require_roles("counter")
def cash_confirm():
    d = json_body()
    bill = payment_service.confirm_cash(to_int(d.get("bill_id"), "bill_id", 1), g.actor)
    return ok({"bill_id": bill["id"], "status": bill["status"], "paid_at": bill["paid_at"]})


@bp.post("/api/payments/demo/complete")
@rate_limit(30, 60)
@require_customer()
def demo_complete():
    d = json_body()
    outcome = "success" if d.get("outcome") == "success" else "fail"
    return ok(payment_service.demo_complete(g.cust["session_id"], to_int(d.get("payment_id"), "payment_id", 1), outcome))
