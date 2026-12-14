@echo off
rem GymBase: one-click start on Windows.
rem First run: makes a Python virtual environment, installs packages,
rem creates backend\.env, and builds the gymbase database if it's missing.
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.12+ from python.org and check "Add python.exe to PATH".
  pause
  exit /b 1
)

if not exist .venv (
  echo Creating virtual environment...
  python -m venv .venv || (pause & exit /b 1)
)
call .venv\Scripts\activate.bat
python -m pip install -q --disable-pip-version-check -r backend\requirements.txt || (pause & exit /b 1)

if not exist backend\.env (
  copy backend\.env.example backend\.env >nul
  echo.
  echo Created backend\.env. Set DB_PASSWORD to your MySQL root password, save, then run run.bat again.
  notepad backend\.env
  pause
  exit /b 1
)

python backend\reset_db.py --if-missing || (pause & exit /b 1)

echo.
echo GymBase is running at http://localhost:5000  (close this window to stop it)
start "" http://localhost:5000
python backend\app.py
pause
