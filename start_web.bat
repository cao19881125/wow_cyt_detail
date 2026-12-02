@echo off
chcp 65001 >nul
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
    set "PY=python"
) else (
    set "PY=py -3"
)

%PY% -m wowlog --web %*
if errorlevel 1 (
    echo.
    echo Failed to start. Check that Python 3 is installed and see the error above.
    pause
)
