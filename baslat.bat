@echo off
setlocal
cd /d "%~dp0"
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if errorlevel 1 (
    echo Python 3.10 veya daha yeni bir surum kurun ve PATH'e ekleyin.
    goto :failed
)
python -c "from PyQt6 import QtWidgets; import matplotlib" >nul 2>&1
if errorlevel 1 (
    echo PyQt6 veya matplotlib yuklenemedi. Kurulum komutu:
    echo python -m pip install -r requirements.txt
    goto :failed
)
python -c "import psutil" >nul 2>&1
if errorlevel 1 (
    echo Canli RAM olcumu icin python -m pip install -r requirements.txt
)
python python_app/build_engine.py --if-needed
if errorlevel 1 goto :failed
python python_app/control_panel.py
if errorlevel 1 goto :failed
exit /b 0
:failed
pause
exit /b 1
