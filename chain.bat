@echo off
rem Chain experiment: real buy 200 then sell at lowest price after N seconds.
net session >nul 2>&1
if %errorlevel%==0 goto admin
echo [df_trader] Requesting administrator privileges, please click Yes on UAC...
powershell -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
exit /b

:admin
cd /d "%~dp0"
if "%1"=="min" goto run
echo [df_trader] Choose bullets and interval, then click Start.
python chain_menu.py
if errorlevel 1 goto badnum
start /min "" cmd /c "%~f0" min
exit /b

:run
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set /p NUM=< _chain_args.txt
more +1 _chain_args.txt > _c2.txt
set /p INTERVAL=< _c2.txt
del _c2.txt
echo %NUM%| findstr /r "^[1-8][,0-8]*$" >nul || goto badnum
echo %INTERVAL%| findstr /r "^[0-9][0-9]*$" >nul || goto badnum
python main.py chain --num %NUM% --interval %INTERVAL% > chain_out.txt 2>&1
echo.
echo ===== CHAIN RESULT =====
type chain_out.txt
echo.
echo Report: chain_out.txt
rem Auto-close after 8s: pause would wait forever in a minimized window.
timeout /t 8 /nobreak >nul
exit /b

:badnum
echo Invalid input or cancelled.
pause
