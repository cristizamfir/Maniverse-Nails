@echo off
cd /d "%~dp0"
py -c "from zoneinfo import ZoneInfo; ZoneInfo('Europe/Bucharest')" 2>nul
if errorlevel 1 py -m pip install tzdata
if errorlevel 1 goto fail
set /p ADMIN_PASSWORD=Seteaza parola temporara a Mariei: 
if "%ADMIN_PASSWORD%"=="" goto fail
start "" http://127.0.0.1:8000
py app.py
pause
exit /b
:fail
echo Verifica instalarea Python 3.10+ si parola.
pause
