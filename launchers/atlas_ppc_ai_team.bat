@echo off
setlocal
title Atlas PPC AI - Team Trial Server
cd /d "%~dp0.."

set "ROOT=%~dp0.."
set "PYTHON=%ROOT%\.venv\Scripts\python.exe"
set "APP=%ROOT%\app\atlas_ppc_ai.py"

echo Team members open:  http://%COMPUTERNAME%:8501
echo (or http://YOUR-PC-IP:8501 - run ipconfig to see the IPv4 address)
echo Keep this window open while the team is testing.
echo.

if not exist "%PYTHON%" (
    echo Could not find the project's virtual environment:
    echo %PYTHON%
    echo Create it with: py -m venv .venv
    pause
    exit /b 1
)

"%PYTHON%" -m streamlit run "%APP%" --server.address 0.0.0.0 --server.port 8501 --server.headless true --browser.gatherUsageStats false

echo.
echo Error Code = %errorlevel%
pause
