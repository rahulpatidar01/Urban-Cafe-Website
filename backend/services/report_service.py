import csv
import io
from collections import defaultdict
from datetime import date, datetime, timedelta

from extensions import db
from utils.http import ApiError
from utils.money import D, q2
from utils.timeutil import fmt, ist_day_bounds_utc, now_utc, parse, to_ist


def dashboard():
    start, end = ist_day_bounds_utc()
    s, e = fmt(start), fmt(end)
    c = lambda sql, p=(): int(db.scalar(sql, p))  # noqa
    rev = db.scalar("SELECT COALESCE(SUM(payable_amount),0) FROM bills WHERE status='PAID' AND paid_at>=%s AND paid_at<%s", (s, e))
    return {
        "today_orders": c("SELECT COUNT(*) FROM orders WHERE created_at>=%s AND created_at<%s", (s, e)),
        "today_revenue": float(rev),
        "total_products": c("SELECT COUNT(*) FROM products WHERE is_active=1"),
        "active_tables": c("SELECT COUNT(*) FROM restaurant_tables WHERE is_active=1"),
        "occupied_tables": c("SELECT COUNT(*) FROM table_sessions WHERE status IN ('ACTIVE','BILLED')"),
"pending_orders": c("""
    SELECT COUNT(*)
    FROM orders o
    JOIN table_sessions s ON s.id = o.session_id
    WHERE o.status = 'PLACED'
    AND s.status = 'ACTIVE'
"""),

"preparing_orders": c("""
    SELECT COUNT(*)
    FROM orders o
    JOIN table_sessions s ON s.id = o.session_id
    WHERE o.status IN ('ACCEPTED', 'PREPARING')
    AND s.status = 'ACTIVE'
"""),

"ready_orders": c("""
    SELECT COUNT(*)
    FROM orders o
    JOIN table_sessions s ON s.id = o.session_id
    WHERE o.status = 'READY'
    AND s.status = 'ACTIVE'
"""),
        "completed_orders": c("SELECT COUNT(*) FROM orders WHERE status='SERVED' AND created_at>=%s AND created_at<%s", (s, e)),
        "pending_cash": c("SELECT COUNT(*) FROM bills WHERE status='CASH_PENDING'"),
        "online_payments_today": c("SELECT COUNT(*) FROM bills WHERE status='PAID' AND payment_method='ONLINE' AND paid_at>=%s AND paid_at<%s", (s, e)),
    }


def _range(from_s, to_s):
    today = to_ist(now_utc()).date()
    try:
        d_to = date.fromisoformat(to_s) if to_s else today
        d_from = date.fromisoformat(from_s) if from_s else d_to - timedelta(days=29)
    except ValueError:
        raise ApiError("Dates must be YYYY-MM-DD", 422)
    if d_from > d_to or (d_to - d_from).days > 366:
        raise ApiError("Invalid date range (max 366 days)", 422)
    return d_from, d_to, ist_day_bounds_utc(d_from)[0], ist_day_bounds_utc(d_to)[1]


def sales_report(from_s=None, to_s=None, group="day"):
    d_from, d_to, start, end = _range(from_s, to_s)
    s, e = fmt(start), fmt(end)
    bills = db.query("SELECT * FROM bills WHERE status='PAID' AND paid_at>=%s AND paid_at<%s", (s, e))
    series = defaultdict(lambda: {"sales": D(0), "bills": 0})
    tot = {"sales": D(0), "online": D(0), "cash": D(0), "discount": D(0), "tax": D(0), "subtotal": D(0)}
    for b in bills:
        ist = to_ist(parse(b["paid_at"]))
        key = {"day": ist.strftime("%Y-%m-%d"), "month": ist.strftime("%Y-%m"),
               "week": (ist.date() - timedelta(days=ist.weekday())).isoformat()}.get(group, ist.strftime("%Y-%m-%d"))
        pay = D(b["payable_amount"])
        series[key]["sales"] += pay; series[key]["bills"] += 1
        tot["sales"] += pay; tot["discount"] += D(b["discount_amount"]); tot["tax"] += D(b["tax_amount"]); tot["subtotal"] += D(b["subtotal"])
        tot["online" if b["payment_method"] == "ONLINE" else "cash"] += pay
    orders = int(db.scalar("SELECT COUNT(*) FROM orders WHERE created_at>=%s AND created_at<%s AND status NOT IN ('REJECTED','CANCELLED')", (s, e)))
    best = db.query("""SELECT bi.product_name AS name, SUM(bi.quantity) AS qty, SUM(bi.line_total) AS revenue
                       FROM bill_items bi JOIN bills b ON b.id=bi.bill_id
                       WHERE b.status='PAID' AND b.paid_at>=%s AND b.paid_at<%s GROUP BY bi.product_name ORDER BY qty DESC, revenue DESC LIMIT 10""", (s, e))
    cats = db.query("""SELECT COALESCE(bi.category_name,'Other') AS category, SUM(bi.quantity) AS qty, SUM(bi.line_total) AS revenue
                       FROM bill_items bi JOIN bills b ON b.id=bi.bill_id
                       WHERE b.status='PAID' AND b.paid_at>=%s AND b.paid_at<%s GROUP BY COALESCE(bi.category_name,'Other') ORDER BY revenue DESC""", (s, e))
    return {
        "from": d_from.isoformat(), "to": d_to.isoformat(), "group": group,
        "summary": {"total_orders": orders, "paid_bills": len(bills), "total_sales": float(q2(tot["sales"])),
                    "online_revenue": float(q2(tot["online"])), "cash_revenue": float(q2(tot["cash"])),
                    "discounts_given": float(q2(tot["discount"])), "tax_collected": float(q2(tot["tax"]))},
        "series": [{"period": k, "sales": float(q2(v["sales"])), "bills": v["bills"]} for k, v in sorted(series.items())],
        "best_sellers": best, "category_sales": cats,
    }


def sales_csv(report):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Urban Café sales report", report["from"], report["to"]])
    w.writerow([])
    for k, v in report["summary"].items():
        w.writerow([k, v])
    w.writerow([]); w.writerow(["Period", "Sales", "Bills"])
    for r in report["series"]:
        w.writerow([r["period"], r["sales"], r["bills"]])
    w.writerow([]); w.writerow(["Best seller", "Qty", "Revenue"])
    for r in report["best_sellers"]:
        w.writerow([r["name"], r["qty"], r["revenue"]])
    w.writerow([]); w.writerow(["Category", "Qty", "Revenue"])
    for r in report["category_sales"]:
        w.writerow([r["category"], r["qty"], r["revenue"]])
    return out.getvalue()
