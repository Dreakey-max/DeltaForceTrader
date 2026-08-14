@echo off
rem Self-minimize so the game stays in the foreground during capture.
if /i not "%1"=="min" (
    start /min "" cmd /c "%~f0" min
    exit /b
)
cd /d "%~dp0"
echo [df_trader] Capturing screen... keep the game in front.
python main.py dryrun > dryrun_out.txt 2>&1
echo.
echo ===== RESULT =====
type dryrun_out.txt
echo.
echo Report: dryrun_out.txt   Screenshot: dryrun_screen.png
pause
