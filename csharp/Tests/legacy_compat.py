"""CI only: exercise the actual legacy Python 0.1.2 extraction and folder replacement."""
from pathlib import Path
import hashlib
import subprocess
import sys
import tempfile

archive, version, legacy = sys.argv[1:]
archive = Path(archive).resolve()
sys.path.insert(0, str(Path(legacy).resolve()))
from updates import extract_package, validate_install, select_release
from updater_helper import replace_install

name = archive.name
tag = "v" + version
url = f"https://github.com/slanovani/TifloLate/releases/download/{tag}/{name}"
digest = hashlib.sha256(archive.read_bytes()).hexdigest()
metadata = [{"draft": False, "prerelease": False, "tag_name": tag, "body": "",
             "assets": [{"name": name, "state": "uploaded", "browser_download_url": url,
                         "digest": "sha256:" + digest, "size": archive.stat().st_size}]}]
assert select_release(metadata, current="0.1.2", betas=False).tag == tag
with tempfile.TemporaryDirectory(prefix="tiflolate-legacy-") as tmp:
    root = Path(tmp)
    candidate = extract_package(archive, root / "unpacked", tag)
    old = root / "TifloLate"
    old.mkdir()
    (old / "_internal").mkdir()
    for filename in ("TifloLate.exe", "TifloLateUpdater.exe"):
        (old / filename).write_bytes(b"simulated previous installation")
    (old / "tiflolate-version.txt").write_text("0.1.2\n", encoding="utf-8")
    assert validate_install(old, "0.1.2")
    # The legacy updater performs the real rename, backup and launch path.
    # Substitute a smoke-test invocation to avoid an interactive GUI/network.
    def launch(exe):
        subprocess.run([str(exe), "--smoke-test"], cwd=exe.parent, check=True, timeout=90)
    backup = replace_install(old, candidate, "0.1.2", tag, start=launch)
    assert validate_install(backup, "0.1.2")
    assert validate_install(old, tag)
    print("Migración de Python a C#: selección, extracción, respaldo, reemplazo y arranque comprobados.")
