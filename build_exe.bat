@echo off
cd /d "%~dp0"
echo Installing PyInstaller if needed...
.\venv\Scripts\pip.exe install pyinstaller -q
echo Building tray executable...
.\venv\Scripts\pyinstaller.exe --onefile --noconsole --name MusicRecognizerTray --clean tray_app.py
echo Done: dist\MusicRecognizerTray.exe
pause
