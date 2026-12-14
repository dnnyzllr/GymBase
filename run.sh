#!/usr/bin/env bash
# GymBase: one-command start on macOS / Linux.
# First run: makes a virtual environment, installs packages, creates
# backend/.env, and builds the gymbase database if it's missing.
set -e
cd "$(dirname "$0")"

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 was not found. Install Python 3.12+ first."
  exit 1
fi

if [ ! -d .venv ]; then
  echo "Creating virtual environment..."
  python3 -m venv .venv
fi
. .venv/bin/activate
python -m pip install -q --disable-pip-version-check -r backend/requirements.txt

if [ ! -f backend/.env ]; then
  cp backend/.env.example backend/.env
  echo
  echo "Created backend/.env. Set DB_PASSWORD to your MySQL root password, then run ./run.sh again."
  exit 1
fi

python backend/reset_db.py --if-missing

echo
echo "GymBase is running at http://localhost:5000  (Ctrl+C to stop)"
python backend/app.py
