"""GymBase staff app: Flask API + static frontend.

Run:  python backend/app.py   then open http://localhost:5000
The browser never talks to MySQL. It calls the /api/... routes below, and
each route runs parameterized SQL from queries.py through db.py.
"""
import datetime as dt
import hmac
import os
import re
from decimal import Decimal, InvalidOperation

from flask import Flask, jsonify, request, send_from_directory
from flask.json.provider import DefaultJSONProvider
from flask_cors import CORS
from mysql.connector import Error as MySQLError
from mysql.connector import errorcode

import db
import queries as Q

FRONTEND = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend")


class GymJSON(DefaultJSONProvider):
    """Send MySQL types to the browser as plain values."""

    def default(self, o):
        if isinstance(o, dt.datetime):
            return o.isoformat(sep=" ")
        if isinstance(o, dt.date):
            return o.isoformat()  # 2026-12-15, not an HTTP-style date
        if isinstance(o, dt.timedelta):  # MySQL TIME comes back as timedelta
            minutes = int(o.total_seconds()) // 60
            return f"{minutes // 60:02d}:{minutes % 60:02d}"
        if isinstance(o, Decimal):
            return float(o)
        return super().default(o)


app = Flask(__name__, static_folder=None)
app.json = GymJSON(app)
CORS(app)


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
class AppError(Exception):
    """A rule the app checks itself (e.g. session full) -> 400 with a message."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


@app.errorhandler(AppError)
def handle_app_error(e):
    return jsonify(error=e.message), e.status


# Which CHECK constraint failed -> what to tell the user.
CHECK_MESSAGES = {
    "check_member_phone": "Phone must look like 206-555-0123.",
    "check_trainer_phone": "Phone must look like 206-555-0123.",
    "check_member_email": "Email must look like name@example.com.",
    "check_trainer_email": "Email must look like name@example.com.",
    "check_payment_amount": "Payment amount must be more than $0 and at most $9,999.99.",
    "check_locked_fee": "Locked fee must be more than $0 and at most $9,999.99.",
    "check_membership_dates": "End date can't be before the start date.",
    "check_length": "Session length must be between 15 and 180 minutes.",
    "check_capacity": "Capacity must be between 1 and 100.",
    "check_monthly_fee": "Monthly fee must be more than $0 and at most $9,999.99.",
}


@app.errorhandler(MySQLError)
def handle_mysql_error(e):
    """Turn database rejections into readable messages. The UI shows the
    message plus MySQL's own text, so the demo can show the *database*
    enforcing our constraints, not just the app."""
    code = getattr(e, "errno", None)
    msg = e.msg or ""
    if code in (3819, 4025):  # CHECK constraint violated (MySQL / MariaDB)
        name = next((n for n in CHECK_MESSAGES if n in msg), None)
        friendly = CHECK_MESSAGES.get(name, "A value breaks one of the table's CHECK constraints.")
    elif code == errorcode.ER_DUP_ENTRY:
        if "Email" in msg:
            friendly = "That email is already used by someone else."
        elif request.path.startswith("/api/bookings"):
            friendly = "That member is already booked into this session."
        else:
            friendly = "That record already exists (duplicate key)."
    # MySQL uses the shorter codes when the login has limited rights (the hosted app).
    elif code in (errorcode.ER_NO_REFERENCED_ROW_2, errorcode.ER_NO_REFERENCED_ROW):
        friendly = "That refers to a record that doesn't exist (foreign key)."
    elif code in (errorcode.ER_ROW_IS_REFERENCED_2, errorcode.ER_ROW_IS_REFERENCED):
        friendly = "Can't delete: other records still depend on this one (foreign key)."
    elif code == errorcode.ER_BAD_NULL_ERROR:
        friendly = "A required field is missing."
    elif code == errorcode.ER_DATA_TOO_LONG:
        friendly = "A value is too long for its column."
    elif code in (errorcode.ER_TRUNCATED_WRONG_VALUE, errorcode.ER_TRUNCATED_WRONG_VALUE_FOR_FIELD):
        friendly = "A value has the wrong format."
    else:
        app.logger.exception("database error")
        return jsonify(error="Database error.", detail=msg), 500
    return jsonify(error=friendly, detail=msg), 400


# ---------------------------------------------------------------------------
# Input helpers (light checks only; the database enforces the real rules)
# ---------------------------------------------------------------------------
def body():
    return request.get_json(silent=True) or {}


def text(data, key, required=True):
    value = str(data.get(key, "") or "").strip()
    if required and not value:
        raise AppError(f"{key.replace('_', ' ')} is required.")
    return value or None


def integer(data, key, required=True):
    raw = str(data.get(key, "") or "").strip()
    if not raw:
        if required:
            raise AppError(f"{key.replace('_', ' ')} is required.")
        return None
    try:
        return int(raw)
    except ValueError:
        raise AppError(f"{key.replace('_', ' ')} must be a whole number.")


def money(data, key, required=True):
    raw = str(data.get(key, "") or "").strip().lstrip("$").replace(",", "")
    if not raw:
        if required:
            raise AppError(f"{key.replace('_', ' ')} is required.")
        return None
    try:
        return Decimal(raw)
    except InvalidOperation:
        raise AppError(f"{key.replace('_', ' ')} must be a number.")


def date(data, key, required=True):
    raw = str(data.get(key, "") or "").strip()
    if not raw:
        if required:
            raise AppError(f"{key.replace('_', ' ')} is required.")
        return None
    try:
        return dt.date.fromisoformat(raw)
    except ValueError:
        raise AppError(f"{key.replace('_', ' ')} must be a date (YYYY-MM-DD).")


def arg(name):
    return request.args.get(name, "").strip()


def opt(name):
    """Optional filter: None when blank, so the SQL can test `IS NULL`."""
    return arg(name) or None


def arg_date(name, default=None):
    """Optional date filter: None when blank (or `default`)."""
    raw = arg(name)
    if not raw:
        return default
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        raise AppError(f"{name} must be a date (YYYY-MM-DD).")
    return raw


def today():
    return db.today()


def with_sql(rows, sql):
    """Searches and reports return their SQL so the UI can show it."""
    return jsonify(rows=rows, sql=sql.strip())


# ---------------------------------------------------------------------------
# Health + lookups
# ---------------------------------------------------------------------------
@app.get("/api/health")
def health():
    db.query("SELECT 1 AS ok")
    return jsonify(ok=True, **db.db_info())


@app.get("/api/lookups")
def lookups():
    return jsonify(
        plans=db.query(Q.PLANS),
        styles=db.query(Q.STYLES),
        trainers=db.query(Q.TRAINERS),
        members=db.query(Q.MEMBERS_LIST),
        memberships=db.query(Q.MEMBERSHIPS_LIST),
        today=today(),
    )


# ---------------------------------------------------------------------------
# Members (S1 + CRUD)
# ---------------------------------------------------------------------------
@app.get("/api/members")
def search_members():
    q = arg("q")
    # The % wildcards are added here; any % or _ the user types is matched literally.
    q_like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    return with_sql(db.query(Q.S1_MEMBER_SEARCH, {"q": q, "q_like": q_like}), Q.S1_MEMBER_SEARCH)


def member_fields(data):
    return {
        "Fname": text(data, "Fname"),
        "Lname": text(data, "Lname"),
        "Phone": text(data, "Phone"),
        "Email": text(data, "Email"),
    }


@app.post("/api/members")
def create_member():
    fields = member_fields(body())
    with db.transaction() as cur:
        cur.execute(Q.NEXT_MEMBER_ID)
        fields["M_ID"] = cur.fetchone()["next_id"]
        cur.execute(Q.INSERT_MEMBER, fields)
    return jsonify(ok=True, id=fields["M_ID"]), 201


@app.put("/api/members/<int:m_id>")
def update_member(m_id):
    fields = member_fields(body())
    fields["M_ID"] = m_id
    if db.execute(Q.UPDATE_MEMBER, fields) == 0 and not db.query(
            "SELECT 1 FROM Member WHERE M_ID = %(M_ID)s", fields):
        raise AppError("Member not found.", 404)
    return jsonify(ok=True)


@app.delete("/api/members/<int:m_id>")
def delete_member(m_id):
    if db.execute(Q.DELETE_MEMBER, {"M_ID": m_id}) == 0:
        raise AppError("Member not found.", 404)
    return jsonify(ok=True)


# ---------------------------------------------------------------------------
# Memberships (S5 + CRUD)
# ---------------------------------------------------------------------------
@app.get("/api/memberships")
def search_memberships():
    params = {"plan": opt("plan"), "status": opt("status")}
    return with_sql(db.query(Q.S5_MEMBERSHIP_SEARCH, params), Q.S5_MEMBERSHIP_SEARCH)


def save_membership(data, ms_id=None):
    fields = {
        "M_ID": integer(data, "M_ID"),
        "P_ID": integer(data, "P_ID"),
        "Start_Date": date(data, "Start_Date"),
        "End_Date": date(data, "End_Date", required=False),
        "Locked_Fee": money(data, "Locked_Fee", required=False),
        "MS_ID": ms_id or 0,
    }
    with db.transaction() as cur:
        # App rule: a member can't hold two memberships that overlap in time.
        cur.execute(Q.OVERLAPPING_MEMBERSHIP, fields)
        clash = cur.fetchone()
        if clash:
            raise AppError(f"This member already has membership #{clash['MS_ID']} "
                           f"covering those dates. End it first.")
        if fields["Locked_Fee"] is None:  # default: lock in the plan's current fee
            cur.execute(Q.PLAN_FEE, fields)
            plan = cur.fetchone()
            if not plan:
                raise AppError("That plan doesn't exist.")
            fields["Locked_Fee"] = plan["Monthly_Fee"]
        if ms_id is None:
            cur.execute(Q.NEXT_MEMBERSHIP_ID)
            fields["MS_ID"] = cur.fetchone()["next_id"]
            cur.execute(Q.INSERT_MEMBERSHIP, fields)
        else:
            cur.execute(Q.UPDATE_MEMBERSHIP, fields)
    return fields["MS_ID"]


@app.post("/api/memberships")
def create_membership():
    return jsonify(ok=True, id=save_membership(body())), 201


@app.put("/api/memberships/<int:ms_id>")
def update_membership(ms_id):
    save_membership(body(), ms_id)
    return jsonify(ok=True)


@app.delete("/api/memberships/<int:ms_id>")
def delete_membership(ms_id):
    if db.execute(Q.DELETE_MEMBERSHIP, {"MS_ID": ms_id}) == 0:
        raise AppError("Membership not found.", 404)
    return jsonify(ok=True)


# ---------------------------------------------------------------------------
# Sessions (S2, S4, create/delete) and bookings
# ---------------------------------------------------------------------------
@app.get("/api/sessions")
def search_sessions():
    params = {"style": opt("style"), "date_from": arg_date("from"), "date_to": arg_date("to")}
    return with_sql(db.query(Q.S2_SESSION_SEARCH, params), Q.S2_SESSION_SEARCH)


@app.get("/api/sessions/<int:sesh_id>/roster")
def session_roster(sesh_id):
    return with_sql(db.query(Q.S4_SESSION_ROSTER, {"sesh_id": sesh_id}), Q.S4_SESSION_ROSTER)


@app.post("/api/sessions")
def create_session():
    data = body()
    start = text(data, "Start_Time")
    if not re.fullmatch(r"\d{2}:\d{2}(:\d{2})?", start):
        raise AppError("Start time must look like 18:00.")
    start = start[:5]
    fields = {
        "S_ID": integer(data, "S_ID"),
        "Date": date(data, "Date"),
        "Start_Time": start + ":00",
        "Length": integer(data, "Length"),
        "Capacity": integer(data, "Capacity"),
    }
    trainers = {integer(data, "T_ID")}
    second = integer(data, "T_ID_2", required=False)
    if second:
        trainers.add(second)
    # Session + its trainer rows are saved together or not at all.
    with db.transaction() as cur:
        cur.execute(Q.NEXT_SESSION_ID)
        fields["SESH_ID"] = cur.fetchone()["next_id"]
        cur.execute(Q.INSERT_SESSION, fields)
        for t_id in sorted(trainers):
            cur.execute(Q.INSERT_TAUGHT_BY, {"SESH_ID": fields["SESH_ID"], "T_ID": t_id})
    return jsonify(ok=True, id=fields["SESH_ID"]), 201


@app.delete("/api/sessions/<int:sesh_id>")
def delete_session(sesh_id):
    params = {"SESH_ID": sesh_id}
    with db.transaction() as cur:
        cur.execute(Q.SESSION_BOOKING_COUNT, params)
        booked = cur.fetchone()["n"]
        if booked:
            raise AppError(f"Can't delete: {booked} member(s) are booked. Cancel their bookings first.")
        cur.execute(Q.DELETE_TAUGHT_BY, params)
        cur.execute(Q.DELETE_SESSION, params)
        if cur.rowcount == 0:
            raise AppError("Session not found.", 404)
    return jsonify(ok=True)


@app.post("/api/bookings")
def create_booking():
    data = body()
    fields = {
        "M_ID": integer(data, "M_ID"),
        "SESH_ID": integer(data, "SESH_ID"),
        "Booking_Date": today(),
    }
    with db.transaction() as cur:
        cur.execute(Q.LOCK_SESSION, fields)  # locks the row until commit
        session = cur.fetchone()
        if not session:
            raise AppError("Session not found.", 404)
        if session["Date"] < fields["Booking_Date"]:
            raise AppError("That session already happened. Members can only book upcoming sessions.")
        cur.execute(Q.SESSION_BOOKING_COUNT, fields)
        if cur.fetchone()["n"] >= session["Capacity"]:
            raise AppError(f"Session is full ({session['Capacity']} of {session['Capacity']} spots taken).")
        cur.execute(Q.MEMBER_ACTIVE_ON, {**fields, "Date": session["Date"]})
        if cur.fetchone()["n"] == 0:
            raise AppError("This member has no active membership on the session date.")
        cur.execute(Q.INSERT_BOOKING, fields)  # duplicate booking -> primary key error
    return jsonify(ok=True), 201


@app.delete("/api/bookings/<int:m_id>/<int:sesh_id>")
def delete_booking(m_id, sesh_id):
    if db.execute(Q.DELETE_BOOKING, {"M_ID": m_id, "SESH_ID": sesh_id}) == 0:
        raise AppError("Booking not found.", 404)
    return jsonify(ok=True)


# ---------------------------------------------------------------------------
# Payments (S3 + CRUD)
# ---------------------------------------------------------------------------
@app.get("/api/payments")
def search_payments():
    params = {"member": opt("member"), "date_from": arg_date("from"), "date_to": arg_date("to")}
    return with_sql(db.query(Q.S3_PAYMENT_SEARCH, params), Q.S3_PAYMENT_SEARCH)


def payment_fields(data):
    fields = {
        "MS_ID": integer(data, "MS_ID"),
        "Date": date(data, "Date"),
        "Amount": money(data, "Amount"),
    }
    if fields["Date"] > today():
        raise AppError("Payment date can't be in the future.")
    return fields


@app.post("/api/payments")
def create_payment():
    fields = payment_fields(body())
    with db.transaction() as cur:
        cur.execute(Q.NEXT_PAYMENT_ID)
        fields["PAY_ID"] = cur.fetchone()["next_id"]
        cur.execute(Q.INSERT_PAYMENT, fields)
    return jsonify(ok=True, id=fields["PAY_ID"]), 201


@app.put("/api/payments/<int:pay_id>")
def update_payment(pay_id):
    fields = payment_fields(body())
    fields["PAY_ID"] = pay_id
    db.execute(Q.UPDATE_PAYMENT, fields)
    return jsonify(ok=True)


@app.delete("/api/payments/<int:pay_id>")
def delete_payment(pay_id):
    if db.execute(Q.DELETE_PAYMENT, {"PAY_ID": pay_id}) == 0:
        raise AppError("Payment not found.", 404)
    return jsonify(ok=True)


# ---------------------------------------------------------------------------
# Reports C1-C5
# ---------------------------------------------------------------------------
@app.get("/api/reports/c1")
def report_balances():
    params = {"as_of": arg_date("as_of", today().isoformat()),
              "only_owing": 1 if arg("only_owing") == "1" else 0}
    return with_sql(db.query(Q.C1_BALANCES, params), Q.C1_BALANCES)


@app.get("/api/reports/c2")
def report_trainers():
    params = {"date_from": arg_date("from"), "date_to": arg_date("to")}
    return with_sql(db.query(Q.C2_TRAINER_UTILIZATION, params), Q.C2_TRAINER_UTILIZATION)


@app.get("/api/reports/c3")
def report_revenue():
    year = arg("year")
    if year and not year.isdigit():
        raise AppError("Year must be a number.")
    return with_sql(db.query(Q.C3_MONTHLY_REVENUE, {"year": year or None}), Q.C3_MONTHLY_REVENUE)


@app.get("/api/reports/c4")
def report_engagement():
    days = arg("days") or "14"
    if not days.isdigit():
        raise AppError("Days must be a whole number.")
    params = {"as_of": arg_date("as_of", today().isoformat()), "days": int(days)}
    return with_sql(db.query(Q.C4_MEMBER_ENGAGEMENT, params), Q.C4_MEMBER_ENGAGEMENT)


@app.get("/api/reports/c5")
def report_plans():
    params = {"as_of": arg_date("as_of", today().isoformat())}
    return with_sql(db.query(Q.C5_PLAN_VALUE, params), Q.C5_PLAN_VALUE)


# ---------------------------------------------------------------------------
# Reset page for the hosted demo. Off unless RESET_CODE is set on the server.
# ---------------------------------------------------------------------------
RESET_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Reset GymBase</title><link rel="stylesheet" href="style.css"></head><body>
<main><h1>Reset sample data</h1><p class="subtitle">Puts back the original rows and removes every change.</p>
<form method="post" class="panel"><label for="code">Reset code</label>
<input id="code" name="code" type="password" autocomplete="off" required>
<button type="submit">Reset</button><p role="status">{message}</p><p><a href="/">Back to GymBase</a></p></form></main></body></html>"""


@app.route("/reset", methods=["GET", "POST"])
def reset_page():
    code = os.getenv("RESET_CODE", "")
    if not code:
        raise AppError("Reset is turned off on this server.", 404)
    message = ""
    if request.method == "POST":
        given = request.form.get("code", "").strip()
        if not hmac.compare_digest(given.encode(), code.encode()):
            return RESET_PAGE.format(message="Wrong code. Nothing was changed."), 403
        db.reset_sample_data()
        message = "Done. The original sample data is back."
    return RESET_PAGE.format(message=message)


# ---------------------------------------------------------------------------
# Frontend
# ---------------------------------------------------------------------------
@app.get("/")
def index():
    return send_from_directory(FRONTEND, "index.html")


@app.get("/<path:filename>")
def static_files(filename):
    return send_from_directory(FRONTEND, filename)


if __name__ == "__main__":
    # HOST=0.0.0.0 inside Docker so the container's port can be published.
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "5000")), debug=False)
