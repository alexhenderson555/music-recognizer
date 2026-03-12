@echo off
cd /d "%~dp0"
if exist venv\Scripts\pythonw.exe (
    start "" venv\Scripts\pythonw.exe tray_app.py
) else (
    start "" pythonw tray_app.py
)
