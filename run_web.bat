@echo off
setlocal
cd /d "%~dp0"
echo PPC Web uses HTTPS on port 8443.
echo If approved by IT, run in elevated PowerShell:
echo New-NetFirewallRule -DisplayName "PPC Web 8443" -Direction Inbound -Protocol TCP -LocalPort 8443 -Action Allow
echo Server log: %PROGRAMDATA%\PPC_Web\logs\server.log
python -m web.server
if errorlevel 1 (
  echo PPC Web dung do co loi. Hay xem thong bao phia tren.
  pause
)
