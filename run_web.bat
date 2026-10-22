@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
echo PPC Web dung HTTPS, cong mac dinh 8443 (bi chiem thi tu chuyen sang cong du phong, xem thong bao ben duoi).
echo Server log: %PROGRAMDATA%\PPC_Web\logs\server.log
python -m web.server
if errorlevel 1 (
  echo PPC Web dung do co loi. Hay xem thong bao phia tren.
  pause
)
