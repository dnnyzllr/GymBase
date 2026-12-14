#!/usr/bin/env bash
# Wipes the gymbase database and reloads the original 390 sample rows.
set -e
cd "$(dirname "$0")"
[ -d .venv ] || { echo "Run ./run.sh once first."; exit 1; }
. .venv/bin/activate
python backend/reset_db.py
