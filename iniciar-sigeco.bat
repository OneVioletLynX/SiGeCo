@echo off
rem SiGeCo: levanta el sistema (si no estaba andando) y lo abre en el navegador.
rem Queda un icono de SiGeCo junto al reloj, con el menu para detenerlo.
title SiGeCo
cd /d "%~dp0"
if not exist "venv\Scripts\python.exe" (
    echo ERROR: no se encuentra el entorno de Python ^(carpeta venv^).
    echo Ver el manual de instalacion.
    pause
    exit /b 1
)
"venv\Scripts\python.exe" servidor.py iniciar
if errorlevel 1 (
    echo.
    echo No se pudo iniciar SiGeCo. Revisar el mensaje de arriba.
    pause
    exit /b 1
)
timeout /t 3 >nul
