@echo off
rem Local Jarvis bot (only if the cloud webhook is NOT set). Exit code 0 = bot runs in the cloud, stop looping.
cd /d "%~dp0"
:loop
.venv\Scripts\python.exe -X utf8 -m app.telegram_bot >> ..\data\bot.log 2>&1
if %errorlevel%==0 goto :eof
timeout /t 30 /nobreak >nul
goto loop
