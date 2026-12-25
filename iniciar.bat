@echo off
setlocal
cd /d "%~dp0"
call preparar_entorno.bat
if errorlevel 1 goto fail
".venv\Scripts\python.exe" main.py
if errorlevel 1 goto fail
exit /b 0
:fail
echo Hubo un error al iniciar TifloLate. Copia el mensaje para reportarlo.
pause
exit /b 1
