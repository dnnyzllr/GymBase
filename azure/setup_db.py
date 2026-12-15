"""Used by deploy.sh: make a limited database login for the web app and load clean data.

The web app never gets the admin password. Its login can read and change rows
in gymbase, but can't drop tables or touch other databases.
"""
import os
import sys

import mysql.connector

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))

host, admin = os.environ["DB_HOST"], os.environ["ADMIN_USER"]
port = int(os.getenv("DB_PORT", "3306"))
try:
    conn = mysql.connector.connect(host=host, port=port, user=admin,
                                   password=os.environ["ADMIN_PASSWORD"], connection_timeout=20)
except mysql.connector.Error as e:
    sys.exit(f"Couldn't sign in to MySQL: {e}")
cur = conn.cursor()
cur.execute("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = 'gymbase'")
if cur.fetchone()[0] < 9:
    sys.exit("The gymbase tables aren't on this server. Run database/schema.sql on it first.")
user, password = os.environ["DB_USER"], os.environ["DB_PASSWORD"]
cur.execute(f"CREATE USER IF NOT EXISTS '{user}'@'%'")
cur.execute(f"ALTER USER '{user}'@'%' IDENTIFIED BY %s", (password,))
cur.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON gymbase.* TO '{user}'@'%'")
conn.close()

import db  # noqa: E402  (connects as the new login, so this also proves it works)
db.reset_sample_data()
print("Database ready:", db.query("SELECT COUNT(*) AS members FROM Member")[0]["members"], "members")
