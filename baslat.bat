@echo off
cd /d "%~dp0"
python python_app/map_viewer.py
if errorlevel 1 pause
