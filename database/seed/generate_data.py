#!/usr/bin/env python3
"""
GymBase Iteration 3 - sample data generator.

Reads the teammate-authored schema (unchanged) plus Mockaroo CSV exports for
Member and Trainer, generates all dependent rows deterministically, and writes:

  GymBase.sql          - complete recreation script (original schema + INSERTs)
  GymBase_Managed.sql  - same INSERTs/CREATE TABLEs without DROP/CREATE/USE DATABASE,
                         for managed hosts where the database already exists
  generation_summary.json

Standard library only. Fixed seed + fixed reference date => identical output
on every run for the same inputs.

Usage:
  python3 generate_data.py \
      --schema Originals/GymBase_Schema.sql \
      --members Mockaroo_Exports/MOCK_MEMBER.csv \
      --trainers Mockaroo_Exports/MOCK_TRAINER.csv
"""
import argparse
import csv
from decimal import Decimal, ROUND_HALF_UP
import datetime as dt
import json
import random
import re
import sys
import unicodedata
from pathlib import Path

SEED = 475                      # CSS 475; fixed for reproducibility
REF_DATE = dt.date(2026, 11, 30)  # project "today"; nothing is paid/booked after this

# ---------------------------------------------------------------- manual data
PLANS = [  # P_ID, Name, current Monthly_Fee, fee charged before 2026-07-01
    (1, "Basic", "29.99", "24.99"),
    (2, "Standard", "44.99", "39.99"),
    (3, "Premium", "69.99", "59.99"),
    (4, "Student", "19.99", "17.99"),
]
PRICE_CHANGE = dt.date(2026, 7, 1)

STYLES = [  # S_ID, Name, Description
    (1, "Yoga", "Mobility, balance and breath-focused flow classes."),
    (2, "Spin", "Instructor-led indoor cycling with interval music."),
    (3, "Strength Training", "Barbell and dumbbell lifting fundamentals in small groups."),
    (4, "HIIT", "Short high-intensity interval circuits."),
    (5, "Pilates", "Mat Pilates for core strength and posture."),
    (6, "Boxing", "Bag work, footwork and conditioning; gloves provided."),
]

# SESH_ID, date, start, S_ID, Length, Capacity, members booked, trainers needed
SESSIONS = [
    (1,  "2026-11-16", "06:00:00", 2, 45, 20, 12, 1),
    (2,  "2026-11-16", "18:00:00", 1, 60, 15, 10, 1),
    (3,  "2026-11-17", "07:00:00", 3, 60, 12,  9, 1),
    (4,  "2026-11-17", "18:30:00", 6, 75,  8,  8, 2),   # fully booked, co-taught
    (5,  "2026-11-18", "12:00:00", 4, 30, 25, 11, 1),
    (6,  "2026-11-18", "17:30:00", 5, 50, 10,  6, 1),
    (7,  "2026-11-19", "06:00:00", 2, 45, 20, 10, 1),
    (8,  "2026-11-20", "18:00:00", 1, 90, 15,  7, 2),   # long workshop, co-taught
    (9,  "2026-11-23", "07:00:00", 3, 60, 12,  5, 1),
    (10, "2026-11-24", "12:00:00", 4, 30, 25,  9, 1),
    (11, "2026-11-25", "18:00:00", 5, 50, 10,  8, 1),
    (12, "2026-11-30", "06:00:00", 2, 45, 20,  7, 1),
    (13, "2026-11-30", "18:30:00", 6, 75,  8,  6, 2),   # co-taught
    (14, "2026-12-01", "18:00:00", 1, 60, 15, 10, 1),
    (15, "2026-12-02", "07:00:00", 3, 60, 12,  8, 1),
    (16, "2026-12-03", "12:00:00", 4, 30, 25,  4, 1),
    (17, "2026-12-04", "17:30:00", 5, 50, 10,  6, 1),
    (18, "2026-12-05", "09:00:00", 1, 120, 20, 9, 2),   # weekend workshop, co-taught
    (19, "2026-12-08", "06:00:00", 2, 45, 20,  5, 1),
    (20, "2026-12-11", "18:00:00", 4, 30, 25,  0, 1),   # future, no bookings yet
]

# Styles each trainer (by T_ID) is qualified to teach.
TRAINER_STYLES = {
    1: {1, 5}, 2: {2, 4}, 3: {3, 6}, 4: {1},
    5: {4, 2}, 6: {6, 3}, 7: {5, 1}, 8: {3, 4},
}

# Offline fallback names (used only with --local-people).
FALLBACK_FIRST = ["Avery", "Jordan", "Maya", "Diego", "Priya", "Liam", "Noor", "Ethan",
                  "Sofia", "Kenji", "Amara", "Lucas", "Hana", "Mateo", "Zoe", "Omar",
                  "Grace", "Ravi", "Elena", "Tyler", "Leah", "Andre", "Mia", "Samuel",
                  "Ines", "Caleb", "Yara", "Felix", "Nora", "Isaac", "June", "Marco",
                  "Tessa", "Malik", "Ruby", "Owen", "Anya", "Hugo"]
FALLBACK_LAST = ["Nguyen", "Garcia", "Patel", "Kim", "Johnson", "O'Neill", "Lopez",
                 "Chen", "Smith-Jones", "Okafor", "Brooks", "Silva", "Tanaka", "Reyes",
                 "Murphy", "Haddad", "Larsen", "Diaz", "Wright", "Fischer", "Bennett",
                 "Morales", "Ito", "Price", "Sato", "Ward", "Cruz", "Hughes", "Novak",
                 "Bailey", "Ortiz", "Kaur", "Mendes", "Russo", "Park", "Ellis"]


# ---------------------------------------------------------------- helpers
def add_months(d, n):
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    days = [31, 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28,
            31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return dt.date(y, m, min(d.day, days))


def clean_name(raw):
    """Fold to ASCII and keep only letters, spaces, hyphens, apostrophes (report D_NAMES)."""
    s = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode()
    s = re.sub(r"[^A-Za-z '\-]", "", s).strip()
    s = re.sub(r"\s+", " ", s)[:50]
    if not s or not re.search(r"[A-Za-z]", s):
        raise ValueError(f"name {raw!r} is empty after normalisation")
    return s


def email_local(fname, lname):
    return re.sub(r"[^a-z]", "", fname.lower()) + "." + re.sub(r"[^a-z]", "", lname.lower())


def q(v):
    """SQL literal. None -> NULL, numbers unquoted, strings single-quoted and escaped."""
    if v is None:
        return "NULL"
    if isinstance(v, (int, Decimal)):
        return str(v)
    s = str(v)
    if any(ord(c) > 127 for c in s):
        raise ValueError(f"non-ASCII value {s!r}")
    return "'" + s.replace("\\", "\\\\").replace("'", "''") + "'"


def money(x):
    return Decimal(x).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------- people
def load_people(path, id_col, n_expected):
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            rows.append({"id": int(r[id_col]), "Fname_raw": r["Fname"], "Lname_raw": r["Lname"],
                         "Phone_raw": r.get("Phone", ""), "Email_raw": r.get("Email", "")})
    if len(rows) != n_expected:
        sys.exit(f"{path}: expected {n_expected} rows, found {len(rows)}")
    if sorted(r["id"] for r in rows) != list(range(1, n_expected + 1)):
        sys.exit(f"{path}: {id_col} must be 1..{n_expected}")
    return sorted(rows, key=lambda r: r["id"])


def fallback_people(rng, n):
    return [{"id": i, "Fname_raw": rng.choice(FALLBACK_FIRST), "Lname_raw": rng.choice(FALLBACK_LAST),
             "Phone_raw": "", "Email_raw": ""} for i in range(1, n + 1)]


def normalise_people(rows, area_code, domain):
    """Deterministic post-processing applied to the Mockaroo export.
    Names: ASCII-folded, restricted to the report's name alphabet.
    Phone: reserved fictional 555-01XX numbers (XXX-XXX-XXXX).
    Email: first.lastID@<example domain>, guaranteeing uniqueness and no real addresses."""
    out = []
    for r in rows:
        fn, ln = clean_name(r["Fname_raw"]), clean_name(r["Lname_raw"])
        if r["id"] > 99:
            raise ValueError("phone scheme supports at most 99 people per table")
        out.append({"id": r["id"], "Fname": fn, "Lname": ln,
                    "Phone": f"{area_code}-555-01{r['id']:02d}",
                    "Email": f"{email_local(fn, ln)}{r['id']}@{domain}"})
    return out


# ---------------------------------------------------------------- relational rows
def build(members, trainers, rng):
    plan_price = {p[0]: (p[2], p[3]) for p in PLANS}

    def fee_for(pid, start):
        cur, old = map(money, plan_price[pid])
        return old if start < PRICE_CHANGE else cur

    memberships = []

    def add_ms(mid, pid, start, end, fee):
        memberships.append({"MS_ID": len(memberships) + 1, "M_ID": mid, "P_ID": pid,
                            "Start_Date": start, "End_Date": end, "Locked_Fee": fee})

    # Members 1-6: expired 4-month contract at the pre-July price, then renewal
    # (starting the day after) at the current price, still active (End NULL).
    for mid in range(1, 7):
        pid = rng.choice([1, 2, 3, 4])
        start = dt.date(2026, rng.choice([2, 3]), rng.randint(1, 28))
        end = add_months(start, 4) - dt.timedelta(days=1)
        add_ms(mid, pid, start, end, fee_for(pid, start))
        new_pid = pid if mid % 2 else min(pid + 1, 3)          # even members upgrade
        s2 = end + dt.timedelta(days=1)
        add_ms(mid, new_pid, s2, None, fee_for(new_pid, s2))
    # Members 7-20: single active month-to-month contracts.
    for mid in range(7, 21):
        pid = rng.choice([1, 1, 2, 2, 3, 4])
        start = dt.date(2026, 8, 1) + dt.timedelta(days=rng.randint(0, 92))
        fee = fee_for(pid, start)
        if mid in (9, 15):        # promotional locked rate, 10% off current price
            fee = money(fee * Decimal("0.9"))
        add_ms(mid, pid, start, None, fee)
    # Members 21-23: short contracts that have already expired (no renewal).
    for mid in range(21, 24):
        pid = rng.choice([1, 2, 4])
        start = dt.date(2026, rng.choice([5, 6]), rng.randint(1, 28))
        add_ms(mid, pid, start, add_months(start, 3) - dt.timedelta(days=1), fee_for(pid, start))
    # Members 24-26: 12-month fixed-term contracts ending in 2027.
    for mid in range(24, 27):
        pid = rng.choice([2, 3])
        start = dt.date(2026, 10, rng.randint(1, 28))
        add_ms(mid, pid, start, add_months(start, 12) - dt.timedelta(days=1), fee_for(pid, start))
    # Members 27-30: no contracts (allowed by Assumption 1).

    # Payments: one per month on the contract anniversary day, through
    # min(End_Date, REF_DATE); amount = the contract's Locked_Fee.
    pays = []
    for ms in memberships:
        stop = min(ms["End_Date"] or REF_DATE, REF_DATE)
        k = 0
        while (d := add_months(ms["Start_Date"], k)) <= stop:
            pays.append((d, ms["MS_ID"], ms["Locked_Fee"]))
            k += 1
    pays.sort()
    payments = [{"PAY_ID": i + 1, "MS_ID": m, "Date": d, "Amount": a}
                for i, (d, m, a) in enumerate(pays)]

    # Sessions
    sessions = [{"SESH_ID": s[0], "S_ID": s[3], "Date": dt.date.fromisoformat(s[1]),
                 "Start_Time": s[2], "Length": s[4], "Capacity": s[5],
                 "_booked": s[6], "_trainers": s[7]} for s in SESSIONS]

    # Taught_By: qualified trainers, least-loaded first, no overlapping sessions.
    def interval(s):
        h, m, _ = map(int, s["Start_Time"].split(":"))
        start = dt.datetime.combine(s["Date"], dt.time(h, m))
        return start, start + dt.timedelta(minutes=s["Length"])

    schedule = {t["id"]: [] for t in trainers}
    load = {t["id"]: 0 for t in trainers}
    taught = []
    for s in sessions:
        a, b = interval(s)
        cands = [t for t, st in TRAINER_STYLES.items()
                 if s["S_ID"] in st and t in schedule
                 and all(b <= x or a >= y for x, y in schedule[t])]
        cands.sort(key=lambda t: (load[t], t))
        if len(cands) < s["_trainers"]:
            raise RuntimeError(f"not enough free trainers for session {s['SESH_ID']}")
        for t in cands[:s["_trainers"]]:
            taught.append({"SESH_ID": s["SESH_ID"], "T_ID": t})
            schedule[t].append((a, b))
            load[t] += 1

    # Books: only members whose contract covers the session date; booking made
    # 0-7 days before the session, never after REF_DATE or before contract start.
    books = []
    for s in sessions:
        eligible = []
        for ms in memberships:
            if ms["Start_Date"] <= s["Date"] and (ms["End_Date"] is None or s["Date"] <= ms["End_Date"]):
                eligible.append(ms)
        if len(eligible) < s["_booked"]:
            raise RuntimeError(f"session {s['SESH_ID']}: only {len(eligible)} eligible members")
        for ms in sorted(rng.sample(eligible, s["_booked"]), key=lambda m: m["M_ID"]):
            bd = min(s["Date"] - dt.timedelta(days=rng.randint(0, 7)), REF_DATE)
            bd = max(bd, ms["Start_Date"])
            books.append({"M_ID": ms["M_ID"], "SESH_ID": s["SESH_ID"], "Booking_Date": bd})

    return memberships, payments, sessions, taught, books


# ---------------------------------------------------------------- SQL output
def inserts(table, cols, rows):
    lines = [f"INSERT INTO {table} ({', '.join(cols)}) VALUES"]
    vals = []
    for r in rows:
        vals.append("    (" + ", ".join(q(v) for v in r) + ")")
    return "\n".join(lines) + "\n" + ",\n".join(vals) + ";\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--schema", required=True)
    ap.add_argument("--members")
    ap.add_argument("--trainers")
    ap.add_argument("--local-people", action="store_true",
                    help="offline fallback: generate names locally instead of Mockaroo")
    ap.add_argument("--outdir", default=".")
    ap.add_argument("--schema-note", default="Schema section: teammate-authored schema, unchanged.",
                    help="describes the schema section in the script header (use \\n between lines)")
    a = ap.parse_args()

    rng = random.Random(SEED)
    if a.local_people:
        src = "LOCAL FALLBACK (generate_data.py name lists) - NOT Mockaroo"
        m_raw, t_raw = fallback_people(rng, 30), fallback_people(rng, 8)
    else:
        if not (a.members and a.trainers):
            sys.exit("give --members and --trainers Mockaroo CSVs, or --local-people")
        src = f"Mockaroo CSV exports: {Path(a.members).name}, {Path(a.trainers).name}"
        m_raw = load_people(a.members, "M_ID", 30)
        t_raw = load_people(a.trainers, "T_ID", 8)
    members = normalise_people(m_raw, "206", "example.com")
    trainers = normalise_people(t_raw, "425", "staff.example.com")

    memberships, payments, sessions, taught, books = build(members, trainers, rng)

    schema = Path(a.schema).read_text(encoding="ascii")
    header = (
        "-- GymBase - complete recreation script (schema + sample data)\n"
        + "".join(f"-- {line}\n" for line in a.schema_note.split("\\n")) +
        f"-- Sample data: synthetic, generated by generate_data.py (seed {SEED}, reference date {REF_DATE}).\n"
        f"-- Member/Trainer person data source: {src}.\n"
        "-- No real customer information. Phones use reserved 555-01XX numbers; emails use example.com.\n"
        "-- Target: MySQL 8.0.16+ (CHECK constraints enforced), InnoDB.\n\n")
    data = ["\n-- =============================== SAMPLE DATA ===============================\n",
            "-- Parent tables first, then dependents.\n\n"]
    data.append(inserts("Plan", ["P_ID", "Name", "Monthly_Fee"], [(p[0], p[1], money(p[2])) for p in PLANS]))
    data.append("\n" + inserts("Member", ["M_ID", "Fname", "Lname", "Phone", "Email"],
                               [(m["id"], m["Fname"], m["Lname"], m["Phone"], m["Email"]) for m in members]))
    data.append("\n" + inserts("Style", ["S_ID", "Name", "Description"], STYLES))
    data.append("\n" + inserts("Trainer", ["T_ID", "Fname", "Lname", "Phone", "Email"],
                               [(t["id"], t["Fname"], t["Lname"], t["Phone"], t["Email"]) for t in trainers]))
    data.append("\n" + inserts("Membership", ["MS_ID", "M_ID", "P_ID", "Start_Date", "End_Date", "Locked_Fee"],
                               [(m["MS_ID"], m["M_ID"], m["P_ID"], m["Start_Date"].isoformat(),
                                 m["End_Date"].isoformat() if m["End_Date"] else None, m["Locked_Fee"])
                                for m in memberships]))
    data.append("\n" + inserts("Session", ["SESH_ID", "S_ID", "Date", "Start_Time", "Length", "Capacity"],
                               [(s["SESH_ID"], s["S_ID"], s["Date"].isoformat(), s["Start_Time"],
                                 s["Length"], s["Capacity"]) for s in sessions]))
    data.append("\n" + inserts("Payment", ["PAY_ID", "MS_ID", "Date", "Amount"],
                               [(p["PAY_ID"], p["MS_ID"], p["Date"].isoformat(), p["Amount"]) for p in payments]))
    data.append("\n" + inserts("Books", ["M_ID", "SESH_ID", "Booking_Date"],
                               [(b["M_ID"], b["SESH_ID"], b["Booking_Date"].isoformat()) for b in books]))
    data.append("\n" + inserts("Taught_By", ["SESH_ID", "T_ID"],
                               [(t["SESH_ID"], t["T_ID"]) for t in taught]))
    body = "".join(data)

    out = Path(a.outdir)
    full = header + schema.rstrip() + "\n" + body
    (out / "GymBase.sql").write_text(full, encoding="ascii")

    managed_schema = "\n".join(l for l in schema.splitlines()
                               if not re.match(r"\s*(DROP DATABASE|CREATE DATABASE|USE)\b", l, re.I))
    managed = (header.replace("complete recreation script",
                              "MANAGED-HOST VARIANT (no DROP/CREATE/USE DATABASE)") +
               "-- Run this while connected to an EMPTY, already-selected project database.\n"
               "-- It does not drop anything; it fails if the tables already exist.\n\n" +
               managed_schema.strip() + "\n" + body)
    (out / "GymBase_Managed.sql").write_text(managed, encoding="ascii")

    counts = {"Plan": len(PLANS), "Member": len(members), "Style": len(STYLES),
              "Trainer": len(trainers), "Membership": len(memberships), "Session": len(sessions),
              "Payment": len(payments), "Books": len(books), "Taught_By": len(taught)}
    counts["Total"] = sum(counts.values())
    summary = {"seed": SEED, "reference_date": REF_DATE.isoformat(), "person_source": src,
               "row_counts": counts}
    (out / "generation_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
