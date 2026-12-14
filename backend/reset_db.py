"""Build (or rebuild) the gymbase database from database/schema.sql + sample_data.sql.

    python backend/reset_db.py               wipe and rebuild (clean demo data)
    python backend/reset_db.py --if-missing  build only if gymbase doesn't exist yet

schema.sql starts with DROP DATABASE IF EXISTS gymbase, so a full reset wipes
any changes made while clicking around. It only runs against a local server.
"""
import os
import sys

import mysql.connector
from mysql.connector import errorcode
from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
ENV = os.path.join(HERE, ".env")
DB_DIR = os.path.join(HERE, "..", "database")


def fail(message):
    print(f"\nERROR: {message}\n")
    sys.exit(1)


def connect():
    if not os.path.exists(ENV):
        fail("backend/.env is missing. Copy backend/.env.example to backend/.env and set DB_PASSWORD.")
    load_dotenv(ENV)
    host = os.getenv("DB_HOST", "localhost")
    if host not in ("localhost", "127.0.0.1"):
        if "--if-missing" in sys.argv:
            # Hosted database (e.g. Azure): it's managed separately, so just start the app.
            print(f"Using hosted database at {host}.")
            sys.exit(0)
        fail(f"reset_db.py only runs against local MySQL, but DB_HOST is {host}.")
    try:
        return mysql.connector.connect(
            host=host,
            port=int(os.getenv("DB_PORT", "3306")),
            user=os.getenv("DB_USER", "root"),
            password=os.getenv("DB_PASSWORD", ""),
        )
    except mysql.connector.Error as e:
        if e.errno == errorcode.ER_ACCESS_DENIED_ERROR:
            fail("MySQL rejected the username/password. Check DB_USER and DB_PASSWORD in backend/.env.")
        if e.errno in (2003, 2002):
            fail("Can't reach MySQL on this computer. Is MySQL Server installed and running?\n"
                 "  Windows: open Services and start 'MySQL84' (or MySQL80).")
        fail(str(e))


def run_file(cur, path):
    with open(path, encoding="utf-8") as f:
        sql = f.read()
    # Split on semicolons at line ends; the scripts contain no procedures or triggers.
    statement = []
    for line in sql.splitlines():
        stripped = line.strip()
        if stripped.startswith("--") or not stripped:
            continue
        statement.append(line)
        if stripped.endswith(";"):
            cur.execute("\n".join(statement))
            if cur.with_rows:
                cur.fetchall()
            statement = []


def main():
    conn = connect()
    cur = conn.cursor()
    if "--if-missing" in sys.argv:
        cur.execute("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = 'gymbase'")
        if cur.fetchone()[0] >= 9:
            print("gymbase database found.")
            return
        print("gymbase database not found, building it...")
    for name in ("schema.sql", "sample_data.sql"):
        run_file(cur, os.path.join(DB_DIR, name))
    conn.commit()
    cur.execute("USE gymbase")
    cur.execute("SHOW TABLES")
    tables = [t[0] for t in cur.fetchall()]
    total = 0
    for t in tables:
        cur.execute(f"SELECT COUNT(*) FROM `{t}`")
        total += cur.fetchone()[0]
    print(f"gymbase ready: {len(tables)} tables, {total} rows")
    conn.close()


if __name__ == "__main__":
    main()
