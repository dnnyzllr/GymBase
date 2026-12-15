# GymBase

**A gym management system built on a normalized MySQL database, with a Flask API and a staff web app.**

![Python](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.1-000000?logo=flask&logoColor=white)
![MySQL](https://img.shields.io/badge/MySQL-8-4479A1?logo=mysql&logoColor=white)
![JavaScript](https://img.shields.io/badge/JavaScript-vanilla-F7DF1E?logo=javascript&logoColor=black)

![GymBase demo](docs/demo.gif)

Front-desk staff use GymBase to manage members and memberships, schedule classes,
book members into sessions, record payments, and run management reports. Every
business rule is enforced either by the database itself (constraints, keys) or by
the app inside a transaction, and every query is visible in the UI.

Built as the team project for **CSS 475 (Database Systems) at the University of
Washington Bothell**. I built the application layer (Flask API + frontend), the
sample data pipeline, the Azure hosting, and the constraint test suite; the schema
was designed as a team.

---

## Features

- **Members & memberships:** search by name, email or phone; create, edit and delete
  members; plans with *locked-in pricing* (a member keeps the fee they signed up at).
- **Sessions & bookings:** schedule classes with one or two trainers, view rosters,
  book and cancel. Capacity is enforced under concurrency with row locking.
- **Payments:** record and edit payments; history by member and date range.
- **Five analytical reports:** account balances, trainer utilization, monthly revenue
  share, member engagement / churn risk, and plan performance.
- **Show SQL:** every search and report can display the exact query it ran.
- **Readable errors:** when MySQL rejects a change (bad phone format, duplicate email,
  foreign key), the UI explains which rule was broken.

## Screenshots

| | |
|---|---|
| ![Members](docs/screenshots/members.png) | ![Sessions](docs/screenshots/sessions.png) |
| **Member search** with current plan | **Sessions** with fill status and trainers |
| ![Session full](docs/screenshots/session-full.png) | ![Constraint](docs/screenshots/constraint-rejection.png) |
| **Capacity check** inside a locked transaction | **CHECK constraint** rejection surfaced from MySQL |
| ![Balances](docs/screenshots/report-balances.png) | ![SQL](docs/screenshots/report-sql.png) |
| **C1 Account balances** (billed vs paid) | **C4 query** with CTEs and `ROW_NUMBER()` |

## Architecture

```mermaid
flowchart LR
    A["Browser<br/>HTML · CSS · JS"] -- "fetch /api/..." --> B["Flask API<br/>app.py"]
    B -- "parameterized SQL<br/>(queries.py)" --> C[("MySQL 8<br/>gymbase")]
```

- The browser never touches the database. All SQL lives in
  [`backend/queries.py`](backend/queries.py) and runs with bound parameters, so user
  input can't alter a query (no SQL injection).
- Multi-step writes run in a single transaction ([`db.transaction()`](backend/db.py)):
  they commit together or roll back together.
- Credentials live in `backend/.env` (git-ignored). The same code runs against local
  MySQL or a hosted server (Azure Database for MySQL) by changing that file.

## Database design

Nine tables in 3NF: five core tables, two lookup tables (`Plan`, `Style`) and two many-to-many link tables (`Books`, `Taught_By`).

```mermaid
erDiagram
    MEMBER ||--o{ MEMBERSHIP : holds
    PLAN ||--o{ MEMBERSHIP : "priced by"
    MEMBERSHIP ||--o{ PAYMENT : "paid through"
    MEMBER ||--o{ BOOKS : makes
    SESSION ||--o{ BOOKS : "booked in"
    STYLE ||--o{ SESSION : categorizes
    SESSION ||--o{ TAUGHT_BY : "taught in"
    TRAINER ||--o{ TAUGHT_BY : teaches
```

**38 declared constraints** (17 CHECK, 9 primary key, 8 foreign key, 4 UNIQUE), including:
- `CHECK` rules for phone and email formats (`REGEXP`), positive amounts, session
  length (15–180 min), capacity (1–100) and membership end ≥ start
- `UNIQUE` emails and plan/style names; composite primary keys on `Books` and `Taught_By`
- foreign keys on every relationship

**Rules the app adds** (where a single-row constraint can't express them):

| Rule | How |
|---|---|
| A session can't be overbooked | `SELECT ... FOR UPDATE` locks the session row, then counts bookings before inserting |
| Only upcoming sessions can be booked | checked against the locked session's date |
| Member needs an active membership on the session date | date-range check in the same transaction |
| No overlapping memberships per member | interval-overlap query before insert/update |
| A session and its trainers are saved atomically | `Session` + `Taught_By` inserts in one transaction |

## SQL highlights

All five reports are in [`backend/queries.py`](backend/queries.py) and
[`database/application_queries.sql`](database/application_queries.sql).

| Report | Tables | Techniques |
|---|---|---|
| **C1** Account balances | Member, Membership, Plan, Payment | derived tables, `TIMESTAMPDIFF` billing cycles, billed vs paid |
| **C2** Trainer utilization | Trainer, Taught_By, Session, Style, Books | 5-table outer joins, conditional aggregation, `GROUP_CONCAT` |
| **C3** Monthly revenue by plan | Payment, Membership, Plan | window function `SUM(SUM(...)) OVER (PARTITION BY month)` for share of month |
| **C4** Member engagement | Member, Membership, Plan, Books, Session, Style | CTEs, `ROW_NUMBER()` for favorite style, churn-risk flag |
| **C5** Plan performance | Plan, Membership, Payment, Books | CTEs, `RANK()` by revenue, locked vs list pricing |

Together the reports use all nine tables.

## Getting started

### Option 1: Docker (recommended, nothing else to install)

Requires [Docker Desktop](https://www.docker.com/products/docker-desktop/).

```bash
git clone https://github.com/dnnyzllr/GymBase.git
cd GymBase
docker compose up
```

Open **http://localhost:5000**. Compose starts MySQL 8.4, loads the schema and 390
rows of sample data, then starts the app once the database is healthy.

| Task | Command |
|---|---|
| Stop | `Ctrl+C`, or `docker compose down` |
| Reset to the original sample data | `docker compose down -v` then `docker compose up` |
| Connect with MySQL Workbench | `localhost:3307`, user `root`, password `gymbase_dev` |

### Option 2: Local Python + MySQL

Requires Python 3.12+ and MySQL Server 8.

| | Windows | macOS / Linux |
|---|---|---|
| Start | double-click `run.bat` | `./run.sh` |
| Reset to sample data | `reset.bat` | `./reset.sh` |

The first run creates `backend/.env`. Set `DB_PASSWORD` to your MySQL password and
run it again. The script then creates a virtual environment, installs dependencies,
builds the `gymbase` database, and serves the app at **http://localhost:5000**.

**No local MySQL?** Point `backend/.env` at any hosted MySQL 8 server that has the
`gymbase` schema loaded (set `DB_HOST`, `DB_USER`, `DB_PASSWORD` and `DB_SSL=true`).
The run script detects a remote host and starts the app without touching the database.

<details>
<summary>Manual setup and troubleshooting</summary>

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt
cp backend/.env.example backend/.env                # then set DB_PASSWORD
python backend/reset_db.py
python backend/app.py
```

- *MySQL rejected the username/password:* fix `DB_USER` / `DB_PASSWORD` in `backend/.env`.
- *Can't reach MySQL:* start MySQL Server (Windows: Services → `MySQL84` or `MySQL80`).
- *Port 5000 in use:* add `PORT=5050` to `backend/.env`.
- `reset_db.py` only runs against `localhost`, so it can't wipe a hosted database.

</details>

## Hosting on Azure

With the database already on Azure Database for MySQL, open Azure Cloud Shell (Bash) and run
this from the project folder:

```bash
bash azure/deploy.sh
```

It creates a free App Service web app, gives it a database login that can only read and change
rows in `gymbase`, loads the sample data, and prints the public link. `/reset` on that link puts
the sample data back, using the reset code the script prints. There is no user login, so share
the link only with people who should be able to edit the data.

## Project structure

```
backend/
  app.py            Flask routes, input validation, error mapping
  db.py             connection pool + transaction helper
  queries.py        every SQL statement the app runs
  reset_db.py       builds / rebuilds the database
frontend/
  index.html  style.css  script.js
database/
  schema.sql                 tables and constraints
  sample_data.sql            390 rows of synthetic data
  application_queries.sql    all app queries in one file
  seed/                      data generator + Mockaroo inputs
docs/                        demo GIF and screenshots
docker-compose.yml           MySQL + app in containers
Dockerfile                   app image
run.bat / run.sh             setup and start without Docker
```

## Sample data

All data is synthetic. Member and trainer identities come from
[Mockaroo](https://mockaroo.com) exports; memberships, sessions, bookings and payments
are produced by a seeded Python generator ([`database/seed/generate_data.py`](database/seed/generate_data.py))
so the dataset is reproducible. Phone numbers use the reserved 555-01XX range and
emails use `example.com`.
