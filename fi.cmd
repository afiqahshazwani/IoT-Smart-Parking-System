@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run pasang.cmd first to create the Python virtual environment.
  exit /b 1
)
".venv\Scripts\python.exe" -X utf8 fi.py %*
exit /b %errorlevel%
