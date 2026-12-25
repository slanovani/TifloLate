@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto deps
echo Creando entorno virtual de Python...
py -3.12 -m venv .venv
if not errorlevel 1 goto deps
py -3.11 -m venv .venv
if not errorlevel 1 goto deps
python -m venv .venv
if errorlevel 1 goto fail
:deps
".venv\Scripts\python.exe" -c "import sys, struct; assert sys.version_info >= (3, 10) and struct.calcsize('P') == 8, 'Se requiere Python de 64 bits, 3.10 o posterior'"
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -c "import wx, win32cred, win32crypt, accessible_output2; assert wx.VERSION >= (4, 2, 2)"
if not errorlevel 1 exit /b 0
echo Instalando dependencias de TifloLate. La primera vez requiere Internet...
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt
if errorlevel 1 goto fail
exit /b 0
:fail
echo No fue posible preparar TifloLate.
echo Instala Python 3.12 de 64 bits y vuelve a intentar.
echo Si ya existe un entorno incompatible, borra la carpeta .venv antes de repetir.
exit /b 1
