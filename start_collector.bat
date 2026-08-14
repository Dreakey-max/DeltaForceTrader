@echo off
cd /d "%~dp0"
echo [df_trader] Hourly price collector started.
echo Close this window to stop collecting.
echo Log: collector.log
echo.
python main.py --db prices.db collect --loop --interval 900
pause
