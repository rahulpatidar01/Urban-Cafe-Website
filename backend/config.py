import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent / ".env")
except ImportError:  # python-dotenv optional
    pass


def _bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


class Config:
    ENV = os.getenv("APP_ENV", "development")
    SECRET_KEY = os.getenv("SECRET_KEY", "")
    DATABASE_URL = os.getenv("DATABASE_URL", "mysql://root:password@127.0.0.1:3306/urban_cafe")

    # Public URL of the customer website (used inside QR codes) and allowed CORS origins
    FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5000").rstrip("/")
    CORS_ORIGINS = [o.strip().rstrip("/") for o in os.getenv("CORS_ORIGINS", FRONTEND_URL).split(",") if o.strip()]

    ADMIN_TOKEN_HOURS = int(os.getenv("ADMIN_TOKEN_HOURS", "12"))

    RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "")
    RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "")
    RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")

    CLOUDINARY_CLOUD_NAME = os.getenv("CLOUDINARY_CLOUD_NAME", "")
    CLOUDINARY_API_KEY = os.getenv("CLOUDINARY_API_KEY", "")
    CLOUDINARY_API_SECRET = os.getenv("CLOUDINARY_API_SECRET", "")

    # Optional generic webhook for SMS / WhatsApp (your provider or a small relay)
    # DEMO MODE (college demos / no gateway account): shows a fake checkout instead of Razorpay. NEVER enable in production.
    DEMO_PAYMENTS = _bool("DEMO_PAYMENTS", False)

    SMS_WEBHOOK_URL = os.getenv("SMS_WEBHOOK_URL", "")
    SMS_WEBHOOK_TOKEN = os.getenv("SMS_WEBHOOK_TOKEN", "")

    SERVE_FRONTEND = _bool("SERVE_FRONTEND", True)   # Flask serves ../frontend (handy locally / single-host deploys)
    START_SCHEDULER = _bool("START_SCHEDULER", True)
    SCHEDULER_INTERVAL = int(os.getenv("SCHEDULER_INTERVAL", "5"))
    UPLOAD_DIR = os.getenv("UPLOAD_DIR", str(Path(__file__).resolve().parent / "uploads"))
    RATE_LIMIT_ENABLED = _bool("RATE_LIMIT_ENABLED", True)
    TESTING = False
