"""Management CLI.
  python manage.py init-db                       create all tables (MySQL or SQLite from DATABASE_URL)
  python manage.py create-admin                  create an administrator (prompts; or ADMIN_EMAIL / ADMIN_PASSWORD env vars)
  python manage.py create-staff kitchen|counter  create a kitchen / counter staff login
  python manage.py seed                          sample menu, 10% online offer and tables 01-05
"""
import getpass
import os
import sys
from pathlib import Path

os.environ["START_SCHEDULER"] = "false"   # CLI must not start the billing loop

from app import create_app
from extensions import db
from middleware.auth import hash_password
from services import qr_service
from utils.timeutil import fmt, now_utc

ROOT = Path(__file__).resolve().parent.parent


def run_sql_file(path):
    import re
    text = re.sub(r"--[^\n]*", "", Path(path).read_text(encoding="utf-8"))
    for stmt in [s.strip() for s in text.split(";") if s.strip()]:
        if stmt.upper().startswith(("USE ", "CREATE DATABASE")):
            continue
        db.execute(stmt)


def main():
    app = create_app()
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    with app.app_context():
        if cmd == "init-db":
            db.init_schema(ROOT / "database" / "schema.sql")
            print("Database tables are ready.")
        elif cmd == "create-admin":
            email = (os.getenv("ADMIN_EMAIL") or input("Admin email: ")).strip().lower()
            name = os.getenv("ADMIN_NAME") or (input("Admin name: ").strip() if sys.stdin.isatty() else "") or "Admin"
            pw = os.getenv("ADMIN_PASSWORD") or getpass.getpass("Password (min 10 chars): ")
            if len(pw) < 10:
                sys.exit("Password must be at least 10 characters.")
            db.execute("INSERT INTO admins(name,email,password_hash,is_active,created_at) VALUES (%s,%s,%s,1,%s)",
                       (name, email, hash_password(pw), fmt(now_utc())))
            print(f"Admin {email} created.")
        elif cmd == "create-staff":
            role = sys.argv[2] if len(sys.argv) > 2 else ""
            if role not in ("kitchen", "counter"):
                sys.exit("Usage: python manage.py create-staff kitchen|counter")
            username = (os.getenv("STAFF_USERNAME") or input("Username: ")).strip().lower()
            name = os.getenv("STAFF_NAME") or input("Display name: ").strip() or username
            pw = os.getenv("STAFF_PASSWORD") or getpass.getpass("Password (min 8 chars): ")
            if len(pw) < 8:
                sys.exit("Password must be at least 8 characters.")
            db.execute("INSERT INTO staff(name,username,password_hash,role,is_active,created_at) VALUES (%s,%s,%s,%s,1,%s)",
                       (name, username, hash_password(pw), role, fmt(now_utc())))
            print(f"{role} user {username} created.")
        elif cmd == "seed":
            if db.scalar("SELECT COUNT(*) FROM categories") == 0:
                run_sql_file(ROOT / "database" / "sample_data.sql")
                print("Sample menu + offer inserted.")
            if db.scalar("SELECT COUNT(*) FROM restaurant_tables") == 0:
                for n in range(1, 6):
                    db.execute("INSERT INTO restaurant_tables(table_number,label,capacity,qr_token,is_active,created_at) VALUES (%s,%s,4,%s,1,%s)",
                               (f"{n:02d}", f"Table {n:02d}", qr_service.new_token(), fmt(now_utc())))
                print("Tables 01-05 created. Generate/print QR codes from Admin → Tables.")
        else:
            print(__doc__)


if __name__ == "__main__":
    main()
