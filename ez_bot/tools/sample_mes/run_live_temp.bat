@echo off
rem ====================================================================
rem  Sample MES live temperature (every minute task, EZBOT live temp)
rem    collector live PV/SV -> tb_temp_log (this minute) -> bot_prc_temp
rem    log: tools\sample_mes\logs\live_temp_YYYYMMDD.log (appended)
rem ====================================================================
setlocal
cd /d "%~dp0..\.."
if not exist "tools\sample_mes\logs" mkdir "tools\sample_mes\logs"
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd"') do set "TODAY=%%i"
set "LOG=tools\sample_mes\logs\live_temp_%TODAY%.log"
set "PYTHONIOENCODING=utf-8"
"..\venv\Scripts\python.exe" -X utf8 tools\sample_mes\build_sample_mes.py live-temp >> "%LOG%" 2>&1
endlocal
