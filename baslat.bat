@echo off
cd /d "%~dp0"
if not exist c_core\engine.dll python python_app/build_engine.py
python python_app/control_panel.py
if errorlevel 1 pause
