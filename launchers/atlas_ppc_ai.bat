@echo off
setlocal
title Atlas PPC AI
cd /d "%~dp0.."

set "ROOT=%~dp0.."
set "PYTHON=%ROOT%\.venv\Scripts\python.exe"
set "APP=%ROOT%\app\atlas_ppc_ai.py"

if not exist "%PYTHON%" (
    echo Could not find the project's virtual environment:
    echo %PYTHON%
    echo.
    echo Create it with: py -m venv .venv
    echo Then install: .venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
    exit /b 1
)

if not exist "%APP%" (
    echo Could not find the Streamlit app:
    echo %APP%
    pause
    exit /b 1
)

"%PYTHON%" -m streamlit run "%APP%"
pause
