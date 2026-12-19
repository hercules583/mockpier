@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel% equ 0 (
    py -3 -m mockpier host --data "%~dp0.mockpier-state" --open %*
) else (
    python -m mockpier host --data "%~dp0.mockpier-state" --open %*
)
if errorlevel 1 (
    echo Could not start the persistent host. Check the error above.
    pause
    exit /b 1
)
