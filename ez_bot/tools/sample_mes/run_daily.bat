@echo off
rem ====================================================================
rem  Sample MES rolling generator + chatbot sync (hourly task)
rem    tools\sample_mes\build_sample_mes.py daily-sync
rem    log: tools\sample_mes\logs\daily_YYYYMMDD.log (appended)
rem ====================================================================
setlocal
cd /d "%~dp0..\.."
if not exist "tools\sample_mes\logs" mkdir "tools\sample_mes\logs"
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd"') do set "TODAY=%%i"
set "LOG=tools\sample_mes\logs\daily_%TODAY%.log"
set "PYTHONIOENCODING=utf-8"
echo ===== %DATE% %TIME% ===== >> "%LOG%"
"..\venv\Scripts\python.exe" -X utf8 tools\sample_mes\build_sample_mes.py daily-sync --keep-days 365 >> "%LOG%" 2>&1
echo ===== exit %ERRORLEVEL% ===== >> "%LOG%"
endlocal
