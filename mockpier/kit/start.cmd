@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel% equ 0 (
    py -3 start.py
) else (
    python start.py
)
if errorlevel 1 (
    echo MockPier needs Python 3.10 or newer. See https://www.python.org/downloads/
    pause
)
