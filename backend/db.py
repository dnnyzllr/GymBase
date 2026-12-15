"""Database helpers for GymBase.

Connection settings come from backend/.env (see .env.example), so the same app
can point at local MySQL for the demo or at the Azure server by changing one file.
All queries use parameter placeholders (%s), never string formatting, so user
input can't be used for SQL injection.
"""
import datetime as dt
import os
from zoneinfo import ZoneInfo
from contextlib import contextmanager

import mysql.connector
from mysql.connector import pooling
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

# Cloud servers run on UTC. Use the gym's own time zone for "today", both in
# Python and in MySQL's CURDATE(), so the date doesn't roll over at 4 PM.
GYM_TZ = ZoneInfo(os.getenv("GYM_TZ", "America/Los_Angeles"))


def today():
    return dt.datetime.now(GYM_TZ).date()


def _utc_offset():
    raw = dt.datetime.now(GYM_TZ).strftime("%z")  # -0800
    return f"{raw[:3]}:{raw[3:]}"


_config = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": int(os.getenv("DB_PORT", "3306")),
    "user": os.getenv("DB_USER", "root"),
    "password": os.getenv("DB_PASSWORD", ""),
    "database": os.getenv("DB_NAME", "gymbase"),
    "time_zone": _utc_offset(),
}
# Azure only accepts TLS connections; local MySQL doesn't need it.
if os.getenv("DB_SSL", "false").lower() == "true":
    _config["ssl_disabled"] = False

_pool = None


def _get_pool():
    global _pool
    if _pool is None:
        _pool = pooling.MySQLConnectionPool(pool_name="gymbase", pool_size=5, **_config)
    return _pool


def query(sql, params=None):
    """Run a SELECT and return a list of dict rows."""
    conn = _get_pool().get_connection()
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(sql, params or ())
        rows = cur.fetchall()
        cur.close()
        return rows
    finally:
        conn.close()


def execute(sql, params=None):
    """Run one INSERT/UPDATE/DELETE and commit. Returns affected row count."""
    with transaction() as cur:
        cur.execute(sql, params or ())
        return cur.rowcount


@contextmanager
def transaction():
    """Run several statements as one unit: commit if all succeed, roll back otherwise."""
    conn = _get_pool().get_connection()
    try:
        conn.start_transaction()
        cur = conn.cursor(dictionary=True)
        yield cur
        conn.commit()
        cur.close()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def db_info():
    """Where the app is connected, for the footer of the UI (never the password)."""
    return {"host": _config["host"], "database": _config["database"]}


def reset_sample_data():
    """Put back the original sample rows without dropping any tables.

    Runs as one transaction: if anything fails, the current data stays.
    """
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "database", "sample_data.sql")
    with open(path, encoding="utf-8") as f:
        lines = [line for line in f if line.strip() and not line.strip().startswith("--")]
    with transaction() as cur:
        # Child tables first, so no foreign key is broken along the way.
        for table in ("Books", "Taught_By", "Payment", "Membership", "Session",
                      "Member", "Trainer", "Style", "Plan"):
            cur.execute(f"DELETE FROM {table}")
        statement = []
        for line in lines:
            statement.append(line)
            if line.strip().endswith(";"):
                sql = "".join(statement)
                statement = []
                if not sql.upper().startswith("USE "):
                    cur.execute(sql)
