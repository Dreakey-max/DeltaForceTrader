@echo off
rem Self-minimize so the game stays in the foreground during capture.
if /i not "%1"=="min" (
    start /min "" cmd /c "%~f0" min
    exit /b
)
cd /d "%~dp0"
echo [df_trader] Screen calibration capture... keep the game in front.
python calibrate.py > calib_out.txt 2>&1
echo.
echo ===== RESULT =====
type calib_out.txt
echo.
echo Saved: calib_screen.png / calib.txt / calib_out.txt
pause
