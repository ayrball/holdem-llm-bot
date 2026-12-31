@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Follow the setup guide in README.md first.
  pause
  exit /b 1
)
.venv\Scripts\python.exe serve.py --open
if errorlevel 1 pause
