"""Proceso independiente: espera el cierre, sustituye la carpeta y conserva el respaldo."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import sys
import uuid

from updates import APP_EXE, validate_install, version_key, UpdateError


def replace_install(install, stage, old_version, new_version, start=None):
    """No se borra la instalación anterior; restaurar si falla el reemplazo o lanzamiento."""
    install, stage = Path(install), Path(stage)
    if version_key(new_version) <= version_key(old_version) or not validate_install(install, old_version) or not validate_install(stage, new_version):
        raise UpdateError("No se pudo validar la instalación y el paquete preparado.")
    if start is None:
        start = lambda exe: subprocess.Popen([str(exe)], cwd=exe.parent, close_fds=True, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
    backup = install.with_name(install.name + "-respaldo-" + uuid.uuid4().hex[:10])
    install.rename(backup)
    try:
        stage.rename(install)
    except Exception:
        backup.rename(install)
        raise
    try:
        start(install / APP_EXE)
    except Exception:
        # Mantener también la nueva copia si falla su inicio.
        failed = install.with_name(install.name + "-actualizacion-fallida-" + uuid.uuid4().hex[:10])
        install.rename(failed)
        backup.rename(install)
        raise
    return backup


def wait_for_exit(pid):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x00100000, False, pid)
    if not handle:
        if ctypes.get_last_error() == 87:  # El PID ya no existe.
            return
        raise UpdateError("No se pudo confirmar el cierre de TifloLate.")
    try:
        if kernel.WaitForSingleObject(handle, 60000) != 0:
            raise UpdateError("TifloLate no terminó a tiempo. No se modificó la instalación.")
    finally:
        kernel.CloseHandle(handle)


def message(text, error=False):
    ctypes.windll.user32.MessageBoxW(None, text, "Actualización de TifloLate", 0x10 if error else 0x40)


def main():
    if os.name != "nt":
        return
    try:
        if len(sys.argv) != 6:
            raise UpdateError("El actualizador debe iniciarse desde TifloLate.")
        install, work = map(lambda p: Path(p).resolve(), sys.argv[1:3])
        pid, old, new = int(sys.argv[3]), sys.argv[4], sys.argv[5]
        if work.parent != install.parent or not work.name.startswith(".tiflolate-update-") or work == install:
            raise UpdateError("La carpeta de preparación no es válida.")
        stage = work / "package" / "TifloLate"
        wait_for_exit(pid)
        backup = replace_install(install, stage, old, new)
        message(f"Se instaló TifloLate {new.removeprefix('v')}. Se ha iniciado la nueva versión. "
                f"La instalación anterior se conservó en {backup}.")
    except Exception as exc:
        message("No se pudo completar la actualización. La copia anterior se conserva; "
                "si TifloLate no abre, busca la carpeta de respaldo junto a su carpeta original. "
                f"Detalle: {exc if isinstance(exc, UpdateError) else type(exc).__name__}.", True)


if __name__ == "__main__":
    main()
