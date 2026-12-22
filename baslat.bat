@echo off
cd /d "%~dp0"
python python_app/build_engine.py --if-needed
if errorlevel 1 (
    pause
    exit /b 1
)
python python_app/control_panel.py
if errorlevel 1 pause
