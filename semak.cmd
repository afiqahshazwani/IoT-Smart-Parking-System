@echo off
setlocal
echo ==== Read-only checks. No changes will be made to this laptop. ====
py -3 --version 2>nul || python --version
where node
node --version
where node-red.cmd
if exist "%ProgramFiles%\mosquitto\mosquitto.exe" (echo Mosquitto OK) else (where mosquitto)
sc.exe query mosquitto | findstr /I "STATE FAILED"
sc.exe query MySQL84 | findstr /I "STATE FAILED"
if exist "C:\IoT\Mobius\package.json" (node -p "require('C:/IoT/Mobius/package.json').version") else (echo Locate the Mobius installation directory)
echo ==== Wi-Fi IPv4 address ====
powershell.exe -NoProfile -Command "Get-NetIPConfiguration | Where-Object {$_.IPv4DefaultGateway} | Select-Object InterfaceAlias, @{Name='IP';Expression={$_.IPv4Address.IPAddress}} | Format-Table"
echo ==== Listening ports for the project ====
powershell.exe -NoProfile -Command "Get-NetTCPConnection -State Listen | Where-Object {$_.LocalPort -in 1883,8883,1880,1881,5000,5001,7579,7580,8443,3306} | Select-Object LocalAddress,LocalPort,OwningProcess | Format-Table"
