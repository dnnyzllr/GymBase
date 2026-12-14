@echo off
rem Wipes the gymbase database and reloads the original 390 sample rows.
rem Run before a demo so it starts from clean data.
cd /d "%~dp0"
if not exist .venv (
  echo Run run.bat once first.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
python backend\reset_db.py
pause
