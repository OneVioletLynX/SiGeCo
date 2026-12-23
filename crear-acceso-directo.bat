@echo off
rem SiGeCo: crea el acceso directo "SiGeCo" en el Escritorio y pregunta si
rem SiGeCo tiene que arrancar solo al prender la PC. Se corre una vez al
rem terminar la instalacion (si se mueve la carpeta, correrlo de nuevo).
title SiGeCo
cd /d "%~dp0"
"venv\Scripts\python.exe" servidor.py acceso-directo
if errorlevel 1 goto fin
echo.
echo Si SiGeCo arranca solo al prender la PC, las tareas diarias (cuotas,
echo copia de seguridad, mensajes programados) corren aunque nadie lo abra.
choice /C SN /M "Iniciar SiGeCo automaticamente al prender la PC"
if errorlevel 2 (
    "venv\Scripts\python.exe" servidor.py inicio-automatico no
) else (
    "venv\Scripts\python.exe" servidor.py inicio-automatico si
)
echo Se puede cambiar despues desde el icono de SiGeCo junto al reloj.
:fin
echo.
pause
