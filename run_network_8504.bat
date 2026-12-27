@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=D:\BIOEXPERT_PORTABLE\PYTHON_PORTABLE\python.exe"
set "PATH=D:\BIOEXPERT_PORTABLE\GIT_PORTABLE\cmd;D:\BIOEXPERT_PORTABLE\GIT_PORTABLE\bin;%PATH%"
echo Local IP:
ipconfig | findstr IPv4
echo.
echo Starting background workers (if not running)...
start "" /B "%PY%" worker.py
start "" /B "%PY%" kb_engine\inst_worker.py
echo Server will be available at http://127.0.0.1:8504
echo.
"%PY%" -m streamlit run bioexpert_portal.py --server.address 0.0.0.0 --server.port 8504 --server.headless true --server.enableCORS false --server.enableXsrfProtection false
pause
