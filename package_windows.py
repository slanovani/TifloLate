"""Preparar los archivos de distribución tras compilar ambos ejecutables."""
from pathlib import Path
import shutil
from version import VERSION

root = Path("dist/TifloLate")
if not (root / "TifloLate.exe").is_file() or not (root / "_internal").is_dir():
    raise SystemExit("Falta la aplicación compilada.")
shutil.copy2("dist/TifloLateUpdater.exe", root / "TifloLateUpdater.exe")
for name in ("LICENSE", "README.md", "LEEME.txt", "CHANGELOG.md"):
    if Path(name).is_file():
        shutil.copy2(name, root / name)
(root / "tiflolate-version.txt").write_text(VERSION + "\n", encoding="utf-8")
