@echo off
rem One-click live rehearsal: sell 7.62x39mm PS, REAL clicks, stops at the listing panel
rem (until=sell_panel -> no final listing, no money step).
rem Afterwards the bot saves bot_sell_panel.png + _sell_panel_ocr.txt for calibration.
net session >nul 2>&1
if %errorlevel%==0 goto admin
echo [df_trader] Requesting administrator privileges, please click Yes on UAC...
powershell -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
exit /b

:admin
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
python main.py livetest --num 4 --side 2 --until 1 > live_test_out.txt 2>&1
echo.
echo ===== LIVE TEST RESULT =====
type live_test_out.txt
echo.
echo Report: live_test_out.txt
timeout /t 15 /nobreak >nul
exit /b
