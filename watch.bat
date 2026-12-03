@echo off
rem Leave this running while you play. Every Win+Shift+S snip (or in-game screenshot)
rem of your task list makes a new raid plan.
cd /d "%~dp0"
python plan.py --watch
pause
