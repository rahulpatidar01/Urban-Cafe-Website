"""Database access layer (MySQL via mysql-connector-python in production, SQLite for local tests) + Socket.IO."""
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse, unquote

from utils.timeutil import to_api

try:
    from flask_socketio import SocketIO
except ImportError:  # allows running tests without the package
    SocketIO = None

try:
    import mysql.connector
    from mysql.connector import errors as mysql_errors
except ImportError:
    mysql = None
    mysql_errors = None

_tl = threading.local()


class Database:
    def __init__(self):
        self.url = None
        self.kind = None
        self._params = {}
        IE = [sqlite3.IntegrityError]
        if mysql_errors:
            IE.append(mysql_errors.IntegrityError)
        self.IntegrityError = tuple(IE)

    # ------------------------------------------------------------------ setup
    def init(self, url):
        self.url = url
        u = urlparse(url)
        if u.scheme.startswith("sqlite"):
            self.kind = "sqlite"
            self._params = {"path": url.split("sqlite:///", 1)[1]}
        elif u.scheme.startswith("mysql"):
            if mysql_errors is None:
                raise RuntimeError("mysql-connector-python is not installed")
            self.kind = "mysql"
            self._params = dict(host=u.hostname, port=u.port or 3306, user=unquote(u.username or ""),
                                password=unquote(u.password or ""), database=u.path.lstrip("/"),
                                charset="utf8mb4", autocommit=True, connection_timeout=10)
            # Optional TLS for managed MySQL providers: DATABASE_URL=...?ssl=true
            if "ssl=true" in (u.query or ""):
                self._params["ssl_disabled"] = False
        else:
            raise ValueError("DATABASE_URL must start with mysql:// or sqlite:///")
        _tl.__dict__.clear()

    @property
    def is_mysql(self):
        return self.kind == "mysql"

    def for_update(self):
        return " FOR UPDATE" if self.is_mysql else ""

    # ------------------------------------------------------------- connection
    def _conn(self):
        c = getattr(_tl, "conn", None)
        if c is not None and getattr(_tl, "url", None) == self.url:
            if self.is_mysql:
                try:
                    c.ping(reconnect=True, attempts=2, delay=0)
                except Exception:
                    c = None
            else:
                return c
            if c is not None:
                return c
        if self.kind == "sqlite":
            c = sqlite3.connect(self._params["path"], isolation_level=None, check_same_thread=False, timeout=15)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA foreign_keys=ON")
        else:
            c = mysql.connector.connect(**self._params)
        _tl.conn, _tl.url, _tl.depth = c, self.url, 0
        return c

    def close(self):
        c = getattr(_tl, "conn", None)
        if c is not None:
            try:
                c.close()
            except Exception:
                pass
        _tl.conn = None

    # --------------------------------------------------------------- helpers
    def _sql(self, sql):
        return sql.replace("%s", "?") if self.kind == "sqlite" else sql

    def _prm(self, params):
        out = []
        for p in params or ():
            if isinstance(p, Decimal) and self.kind == "sqlite":
                p = str(p)
            elif isinstance(p, datetime):
                p = p.strftime("%Y-%m-%d %H:%M:%S")
            elif isinstance(p, bool):
                p = int(p)
            out.append(p)
        return tuple(out)

    @staticmethod
    def _norm_row(row):
        if row is None:
            return None
        d = dict(row)
        for k, v in d.items():
            if isinstance(v, Decimal):
                d[k] = float(v)
            elif isinstance(v, datetime):
                d[k] = to_api(v)
            elif isinstance(v, str) and len(v) == 19 and v[4] == "-" and v[10] == " " and v[13] == ":":
                d[k] = to_api(v)
        return d

    def _cursor(self, conn):
        return conn.cursor() if self.kind == "sqlite" else conn.cursor(dictionary=True)

    # ------------------------------------------------------------------ API
    def query(self, sql, params=None):
        conn = self._conn()
        cur = self._cursor(conn)
        try:
            cur.execute(self._sql(sql), self._prm(params))
            return [self._norm_row(r) for r in cur.fetchall()]
        finally:
            cur.close()

    def one(self, sql, params=None):
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def scalar(self, sql, params=None, default=0):
        r = self.one(sql, params)
        if not r:
            return default
        v = list(r.values())[0]
        return default if v is None else v

    def execute(self, sql, params=None):
        """Returns lastrowid."""
        return self._exec(sql, params)[0]

    def execute_rc(self, sql, params=None):
        """Returns affected row count."""
        return self._exec(sql, params)[1]

    def _exec(self, sql, params):
        conn = self._conn()
        cur = self._cursor(conn)
        try:
            cur.execute(self._sql(sql), self._prm(params))
            return cur.lastrowid, cur.rowcount
        finally:
            cur.close()

    @contextmanager
    def tx(self):
        """Nestable transaction. Outermost block commits / rolls back."""
        conn = self._conn()
        depth = getattr(_tl, "depth", 0)
        if depth == 0:
            if self.kind == "sqlite":
                conn.execute("BEGIN IMMEDIATE")
            else:
                conn.start_transaction()
        _tl.depth = depth + 1
        try:
            yield self
        except BaseException:
            _tl.depth -= 1
            if _tl.depth == 0:
                (conn.execute("ROLLBACK") if self.kind == "sqlite" else conn.rollback())
            raise
        else:
            _tl.depth -= 1
            if _tl.depth == 0:
                (conn.execute("COMMIT") if self.kind == "sqlite" else conn.commit())

    # --------------------------------------------------------------- schema
    def init_schema(self, schema_path):
        text = Path(schema_path).read_text(encoding="utf-8")
        text = re.sub(r"--[^\n]*", "", text)
        for stmt in [s.strip() for s in text.split(";") if s.strip()]:
            up = stmt.upper()
            if up.startswith("CREATE DATABASE") or up.startswith("USE "):
                continue
            if self.kind == "sqlite":
                stmt = re.sub(r"INT AUTO_INCREMENT PRIMARY KEY", "INTEGER PRIMARY KEY AUTOINCREMENT", stmt)
                stmt = re.sub(r"ENGINE=\w+", "", stmt)
                stmt = re.sub(r"ENUM\([^)]*\)", "TEXT", stmt)
                stmt = stmt.replace("CREATE INDEX ", "CREATE INDEX IF NOT EXISTS ")
            try:
                self.execute(stmt)
            except Exception as e:  # duplicate index on re-run in MySQL
                if "Duplicate key name" in str(e) or "already exists" in str(e):
                    continue
                raise


db = Database()
socketio = SocketIO() if SocketIO else None
