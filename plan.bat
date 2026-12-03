@echo off
rem Double-click: plan from the screenshot on your clipboard.
rem Drag a screenshot file onto this: plan from that file.
cd /d "%~dp0"
if "%~1"=="" (
    python plan.py
) else (
    python plan.py "%~1"
)
pause
