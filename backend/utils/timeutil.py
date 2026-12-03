"""All datetimes are stored as naive UTC. Business days are computed in Asia/Kolkata (UTC+05:30)."""
import re
from datetime import datetime, timedelta, timezone

IST = timedelta(hours=5, minutes=30)
_FMT = "%Y-%m-%d %H:%M:%S"
_SQL_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")


def now_utc():
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def fmt(dt):
    return dt.strftime(_FMT) if dt else None


def parse(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    v = str(value).replace("T", " ").rstrip("Z")[:19]
    return datetime.strptime(v, _FMT)


def to_api(value):
    """DB value -> ISO-8601 UTC string for the frontend."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(microsecond=0).isoformat() + "Z"
    if isinstance(value, str) and _SQL_RE.match(value):
        return value.replace(" ", "T") + "Z"
    return value


def ist_day_bounds_utc(day=None):
    """(start, end) of an IST calendar day expressed in UTC. day: date or None for today."""
    if day is None:
        day = (now_utc() + IST).date()
    start_ist = datetime(day.year, day.month, day.day)
    return start_ist - IST, start_ist + timedelta(days=1) - IST


def to_ist(dt):
    return dt + IST
