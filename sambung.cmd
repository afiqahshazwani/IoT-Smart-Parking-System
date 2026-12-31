@echo off
setlocal EnableExtensions
cd /d "%~dp0" || exit /b 1
echo Use this launcher for later sessions after all five servers have run successfully.
if defined FI_LAB_HOME (
  echo Custom path detected. Start the services manually with fi.cmd.
  exit /b 1
)
if not exist "%USERPROFILE%\FiParkingPrivateV2\acp-checked.json" (
  echo Complete initial setup and ACP verification first. No servers were started.
  exit /b 1
)
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; $ip=(Get-Content -LiteralPath (Join-Path $env:USERPROFILE 'FiParkingPrivateV2\ip.txt') -Raw).Trim(); if(-not (Get-NetIPAddress -AddressFamily IPv4 -IPAddress $ip -ErrorAction SilentlyContinue)){throw 'Check the laptop IP address'}; $used=Get-NetTCPConnection -State Listen | Where-Object {$_.LocalPort -in 1883,8883,7580,8443,5001,1881}; if($used){$used | Select-Object LocalAddress,LocalPort,OwningProcess | Format-Table;exit 1}"
if errorlevel 1 (
 echo Check the IP address and ports. No servers were started.
 exit /b 1
)
call fi.cmd status
if errorlevel 1 exit /b 1
echo Verify that the Fi firewall rule uses the current ESP32 IP address.
choice /C YN /N /M "Open five Command Prompt windows for the lab? Press Y or N "
if errorlevel 2 exit /b 0
if not "%errorlevel%"=="1" exit /b 1
start "A - Mosquitto 8883" cmd.exe /d /k "fi.cmd broker"
start "B - Mobius 7580" cmd.exe /d /k "fi.cmd mobius"
start "C - CSE 8443" cmd.exe /d /k "fi.cmd edge"
timeout /t 6 /nobreak >nul
start "D - Dashboard 5001" cmd.exe /d /k "fi.cmd dashboard"
start "E - Node-RED 1881" cmd.exe /d /k "fi.cmd node"
echo Check logs A-E, then run fi.cmd check, fi.cmd read and fi.cmd latest in order.
