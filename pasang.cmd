@echo off
setlocal EnableExtensions
cd /d "%~dp0" || exit /b 1
echo Setting up Python in the project directory only.
if not exist "requirements.txt" goto gagal
if exist ".venv\Scripts\python.exe" goto install
py -3.11 -c "import sys; sys.exit(sys.version_info[:2] < (3,11))" 2>nul
if not errorlevel 1 (
  py -3.11 -m venv .venv
  if errorlevel 1 goto gagal
  goto install
)
py -3 -c "import sys; sys.exit(sys.version_info[:2] < (3,11))" 2>nul
if not errorlevel 1 (
  py -3 -m venv .venv
  if errorlevel 1 goto gagal
  goto install
)
python -c "import sys; sys.exit(sys.version_info[:2] < (3,11))" 2>nul
if errorlevel 1 goto perlu
python -m venv .venv
if errorlevel 1 goto gagal
:install
".venv\Scripts\python.exe" -c "import sys; print(sys.version); sys.exit(sys.version_info[:2] < (3,11))"
if errorlevel 1 goto perlu
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto gagal
".venv\Scripts\python.exe" -m pip check
if errorlevel 1 goto gagal
".venv\Scripts\python.exe" -X utf8 -c "import lab,cse,bcrypt,flask,waitress,paho.mqtt.client"
if errorlevel 1 goto gagal
echo INSTALLATION OK - Run fi.cmd setup only once.
exit /b 0
:perlu
echo Python 3.11 or later is required. Check py -0p and python --version.
exit /b 1
:gagal
echo Installation failed. Check the first error above before continuing.
exit /b 1
