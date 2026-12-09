@echo off
title Atlas PPC AI - Team Trial Server

cd /d "%~dp0"

echo Team members open:  http://%COMPUTERNAME%:8501
echo (or http://YOUR-PC-IP:8501 - run ipconfig to see the IPv4 address)
echo Keep this window open while the team is testing.
echo.

C:\Users\gm.ppc\AppData\Local\anaconda3\python.exe -m streamlit run "ATLAS PPCAI.py" --server.address 0.0.0.0 --server.port 8501 --server.headless true --browser.gatherUsageStats false

echo.
echo Error Code = %errorlevel%
pause
