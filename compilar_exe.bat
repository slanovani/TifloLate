@echo off
setlocal
cd /d "%~dp0"
call preparar_entorno.bat
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements-build.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m unittest discover -s tests -v
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onedir --windowed --collect-all accessible_output2 --collect-all libloader --name TifloLate main.py
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed --name TifloLateUpdater updater_helper.py
if errorlevel 1 goto fail
".venv\Scripts\python.exe" package_windows.py
if errorlevel 1 goto fail
echo Compilacion terminada. Abre dist\TifloLate\TifloLate.exe
echo Para compartirlo conserva toda la carpeta dist\TifloLate.
pause
exit /b 0
:fail
echo No se pudo compilar. Copia el mensaje de error.
pause
exit /b 1
