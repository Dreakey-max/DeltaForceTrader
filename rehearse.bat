@echo off
rem Dry rehearsal: full buy/sell flow from the lobby, NO real clicks (simulated).
if "%1"=="min" goto run
cd /d "%~dp0"
echo [df_trader] Choose options in the popup window, then click Start.
python rehearse_menu.py
if errorlevel 1 goto bad
start /min "" cmd /c "%~f0" min
exit /b

:run
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
python rehearse_runner.py > rehearse_out.txt 2>&1
echo.
echo ===== REHEARSAL RESULT =====
type rehearse_out.txt
echo.
echo Report: rehearse_out.txt
rem Auto-close after 8s: pause would wait forever in a minimized window.
timeout /t 8 /nobreak >nul
exit /b

:bad
echo Invalid input or cancelled.
pause
