@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Local IP:
ipconfig | findstr IPv4
echo.
echo Server will be available at http://10.22.10.109:8504
echo.
streamlit run bioexpert_portal.py --server.address 0.0.0.0 --server.port 8504 --server.enableCORS false --server.enableXsrfProtection false
pause