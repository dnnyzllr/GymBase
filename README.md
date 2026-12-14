# GymBase Staff App

A staff-facing web app for the GymBase MySQL database (CSS 475, Iteration 4).
Front desk staff can look up members, manage memberships, schedule sessions,
book members into classes, record payments, and run five management reports.

**Stack:** HTML / CSS / JavaScript frontend → Python Flask API → MySQL 8

```
Browser (frontend/)  --fetch /api/...-->  Flask (backend/app.py)  --SQL-->  MySQL (gymbase)
```

The browser never talks to MySQL directly. Every query lives in
`backend/queries.py` and runs with parameter placeholders, so user input
can't change the SQL (no SQL injection). The database password stays in
`backend/.env` on the server side.

## Project layout

```
gymbase/
├── backend/
│   ├── app.py            Flask routes (API + serves the frontend)
│   ├── db.py             connection pool, query + transaction helpers
│   ├── queries.py        every SQL statement the app runs (S1-S5, C1-C5, writes)
│   ├── reset_db.py       builds/rebuilds the database from database/*.sql
│   ├── requirements.txt
│   └── .env.example      copy to .env and fill in your MySQL password
├── frontend/
│   ├── index.html
│   ├── style.css
│   └── script.js
├── database/
│   ├── schema.sql        9 tables + constraints (v2 schema with phone/email fixes)
│   ├── sample_data.sql   390 rows of synthetic sample data
│   └── application_queries.sql   all app queries in one file, for the report
├── run.bat / run.sh      one-command setup + start
├── reset.bat / reset.sh  restore the original sample data
└── README.md
```

## Quick start

**You need:** Python 3.12+ and MySQL Server 8 installed and running.
On Windows, check "Add python.exe to PATH" when installing Python.

```
git clone <repo-url>
cd <repo-folder>
```

**Windows:** double-click `run.bat`
**macOS / Linux:** `./run.sh`

The first run creates `backend/.env` and opens it. Set `DB_PASSWORD` to your
MySQL root password, save, and run it again. It then:

1. creates a `.venv` and installs the Python packages,
2. builds the `gymbase` database from `database/` if it doesn't exist yet,
3. starts the app at **http://localhost:5000**.

Every run after that just starts the app.

**Reset to clean data:** `reset.bat` (Windows) or `./reset.sh` drops and
rebuilds `gymbase` with the original 390 rows. Run it before a demo. It only
runs against localhost, so it can't wipe the Azure server.

**Manual setup** (if you'd rather not use the scripts):
```
pip install -r backend/requirements.txt
python backend/reset_db.py
python backend/app.py
```

### Troubleshooting
- *"MySQL rejected the username/password"* → fix `DB_USER` / `DB_PASSWORD` in `backend/.env`.
- *"Can't reach MySQL"* → MySQL Server isn't running. On Windows, open Services and start `MySQL84` (or `MySQL80`).
- *"Python was not found"* → reinstall Python with "Add python.exe to PATH" checked.
- Port 5000 busy → add `PORT=5050` to `backend/.env` and open http://localhost:5050 instead.

To run against the Azure server instead, change `DB_HOST`, `DB_USER`,
`DB_PASSWORD` and set `DB_SSL=true` in `.env` (your IP must be on the
server's firewall).

## Features

| Page | What it does | SQL |
|---|---|---|
| Members | Search members by name/email/phone; add, edit, delete | S1 |
| Members | Filter memberships by plan and status; add, edit, delete | S5 |
| Sessions & Bookings | Filter sessions by style and date; schedule (with 1–2 trainers); delete | S2 |
| Sessions & Bookings | Session roster; book a member; cancel a booking | S4 |
| Payments | Payment history by member/date; record, edit, delete payments | S3 |
| Reports | C1 balances · C2 trainer utilization · C3 monthly revenue · C4 engagement · C5 plan performance | C1–C5 |

Every search and report has a **Show SQL** link that displays the exact query.

### Rules enforced

**By the database** (the app shows MySQL's rejection message):
phone and email formats, unique email, positive amounts and fees,
membership end ≥ start, session length 15–180 min, capacity 1–100,
foreign keys (e.g. can't delete a member who has bookings or memberships),
no duplicate booking (composite primary key).

**By the app, inside transactions:**
- A booking locks the session row (`SELECT ... FOR UPDATE`), then checks the
  session hasn't happened yet, isn't full, and that the member has an active
  membership on the session date. Two staff can't take the last spot at once.
- A member can't hold two memberships with overlapping dates.
- A new membership locks in the plan's current fee unless one is entered.
- A session and its trainer rows (Taught_By) are saved together or not at all.
- Payment dates can't be in the future.
- New IDs are `MAX(id) + 1` taken inside the insert's transaction, since the
  schema doesn't use AUTO_INCREMENT.

### Reports

- **C1 Account balances** (Member, Membership, Plan, Payment): bills each membership
  its locked fee monthly from its start date and compares with payments.
- **C2 Trainer utilization** (Trainer, Taught_By, Session, Style, Books): sessions,
  minutes, fill rate, full and co-taught sessions per trainer.
- **C3 Monthly revenue by plan** (Payment, Membership, Plan): window function for
  each plan's share of the month.
- **C4 Member engagement** (Member, Membership, Plan, Books, Session, Style): CTEs +
  ROW_NUMBER for favorite style; flags members who haven't booked lately.
- **C5 Plan performance** (Plan, Membership, Payment, Books): active members, locked-in
  vs list fee, recurring and total revenue, classes per member, RANK by revenue.

The schema has no attendance table, so bookings are used as a proxy for
attendance in C2, C4 and C5.
