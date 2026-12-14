"""Database helpers for GymBase.

Connection settings come from backend/.env (see .env.example), so the same app
can point at local MySQL for the demo or at the Azure server by changing one file.
All queries use parameter placeholders (%s), never string formatting, so user
input can't be used for SQL injection.
"""
import os
from contextlib import contextmanager

import mysql.connector
from mysql.connector import pooling
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

_config = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": int(os.getenv("DB_PORT", "3306")),
    "user": os.getenv("DB_USER", "root"),
    "password": os.getenv("DB_PASSWORD", ""),
    "database": os.getenv("DB_NAME", "gymbase"),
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
