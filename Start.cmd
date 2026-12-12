@echo off
setlocal
cd /d "%~dp0"
python -I -c "import sys, tkinter; assert sys.version_info >= (3,11)" >nul 2>&1
if errorlevel 1 (
  echo Please install Python 3.11 or newer with Tkinter and enable PATH.
  pause
  exit /b 1
)
python -I -X utf8 "%~dp0app.py" gui
if errorlevel 1 pause
