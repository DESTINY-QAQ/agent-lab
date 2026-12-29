@echo off
setlocal
cd /d "%~dp0"
set "QUIZ_MODE=offline"
if not exist ".venv\Scripts\python.exe" (
  echo Please follow the Python setup instructions in README.md first.
  pause
  exit /b 1
)
echo Open http://127.0.0.1:8000 in your browser. Press Ctrl+C to stop.
".venv\Scripts\python.exe" -m uvicorn api:app --host 127.0.0.1 --port 8000 --no-access-log
if errorlevel 1 pause
