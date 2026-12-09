@echo off
setlocal
title Atlas PPC AI
cd /d "%~dp0"

set "PYTHON=%~dp0.venv\Scripts\python.exe"
set "APP=%~dp0ATLAS PPCAI optimize.py"

if not exist "%PYTHON%" (
    echo Could not find the project's virtual environment:
    echo %PYTHON%
    echo.
    echo Create it with: py -m venv .venv
    pause
    exit /b 1
)

if not exist "%APP%" (
    echo Could not find the optimized Streamlit app:
    echo %APP%
    pause
    exit /b 1
)

"%PYTHON%" -m streamlit run "%APP%"
pause
