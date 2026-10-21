@echo off
REM Dong goi PPC Tool: goi build.ps1 (toan bo cac buoc nam trong file do)
REM   build.bat       -> ban day du
REM   build.bat log   -> ban demo chi co Task 7 / 7.1
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build.ps1" -Edition "%~1"
