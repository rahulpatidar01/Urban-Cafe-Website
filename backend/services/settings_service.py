from extensions import db
from utils.timeutil import fmt, now_utc

DEFAULTS = {
    "cafe_name": "Urban Café",
    "cafe_tagline": "Brewing Happiness, One Cup at a Time",
    "cafe_address": "12 Coffee Lane, Arera Colony, Bhopal, Madhya Pradesh 462016",
    "cafe_phone": "+91 98765 43210",
    "cafe_email": "hello@urbancafe.com",
    "gstin": "",
    "tax_name": "GST",
    "tax_percent": "5",
    "discount_before_tax": "0",      # 0 = discount on (subtotal+tax) ; 1 = discount on subtotal, tax recalculated
    "grace_period_seconds": "120",   # billing countdown after all items are SERVED
    "idle_session_minutes": "120",   # empty sessions (no orders) are auto-closed after this long
    "bill_footer": "Thank you for visiting Urban Café! Please visit again.",
}
PUBLIC_KEYS = ["cafe_name", "cafe_tagline", "cafe_address", "cafe_phone", "cafe_email", "tax_name", "tax_percent",
               "grace_period_seconds"]


def all_settings():
    s = dict(DEFAULTS)
    for r in db.query("SELECT setting_key, setting_value FROM restaurant_settings"):
        if r["setting_key"] in DEFAULTS:
            s[r["setting_key"]] = r["setting_value"]
    return s


def get(key):
    return all_settings().get(key, DEFAULTS.get(key))


def set_many(values):
    now = fmt(now_utc())
    with db.tx():
        for k, v in values.items():
            if k not in DEFAULTS:
                continue
            if db.execute_rc("UPDATE restaurant_settings SET setting_value=%s, updated_at=%s WHERE setting_key=%s",
                             (str(v), now, k)) == 0:
                db.execute("INSERT INTO restaurant_settings(setting_key, setting_value, updated_at) VALUES (%s,%s,%s)",
                           (k, str(v), now))
    return all_settings()


def public_settings():
    s = all_settings()
    return {k: s[k] for k in PUBLIC_KEYS}
