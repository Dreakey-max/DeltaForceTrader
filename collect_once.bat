@echo off
cd /d "%~dp0"
echo [df_trader] Collecting prices from kkrb.net ...
python main.py --db prices.db collect
if errorlevel 1 goto :err
echo.
echo [df_trader] Signal report (7-day window):
python main.py --db prices.db signals --window 168 > report.txt 2>&1
type report.txt
echo.
echo Result saved to report.txt
pause
exit /b 0
:err
echo.
echo Collect failed. Check collector.log for details.
pause
exit /b 1
