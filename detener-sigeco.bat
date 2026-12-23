@echo off
rem SiGeCo: apaga el sistema (servidores e icono junto al reloj).
title SiGeCo
cd /d "%~dp0"
"venv\Scripts\python.exe" servidor.py detener
echo.
timeout /t 5 >nul
