@echo off
rem Self-elevate so clicks can reach an admin-elevated game window.
net session >nul 2>&1
if %errorlevel%==0 goto admin
echo [df_trader] Requesting administrator privileges, please click Yes on UAC...
powershell -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
exit /b

:admin
cd /d "%~dp0"
rem LIVE rehearsal: real clicks but stops BEFORE the money step.
if "%1"=="min" goto run
echo [df_trader] Choose options in the popup window, then click Start.
python livetest_menu.py
if errorlevel 1 goto badnum
start /min "" cmd /c "%~f0" min
exit /b

:run
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set /p NUM=< _trade_args.txt
more +1 _trade_args.txt > _t2.txt
set /p SIDE=< _t2.txt
more +1 _t2.txt > _t3.txt
set /p UNTIL=< _t3.txt
del _t2.txt _t3.txt
echo %NUM%| findstr /r "^[1-8][,0-8]*$" >nul || goto badnum
echo %SIDE%| findstr /r "^[12]$" >nul || goto badnum
echo %UNTIL%| findstr /r "^[12]$" >nul || goto badnum
python main.py livetest --num %NUM% --side %SIDE% --until %UNTIL% > live_test_out.txt 2>&1
echo.
echo ===== LIVE TEST RESULT =====
type live_test_out.txt
echo.
echo Report: live_test_out.txt
rem Auto-close after 8s: pause would wait forever in a minimized window.
timeout /t 8 /nobreak >nul
exit /b

:badnum
echo Invalid input or cancelled.
pause
