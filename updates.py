"""Actualizaciones portátiles de TifloLate desde su repositorio oficial."""
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
import zipfile

from version import VERSION

REPO = "slanovani/TifloLate"
API = f"https://api.github.com/repos/{REPO}/releases?per_page=50"
RELEASES = f"https://github.com/{REPO}/releases"
MARKER = "tiflolate-version.txt"
APP_EXE = "TifloLate.exe"
HELPER_EXE = "TifloLateUpdater.exe"
MAX_ARCHIVE = 300 * 1024 * 1024
MAX_EXTRACT = 900 * 1024 * 1024
CDN = {"github.com", "release-assets.githubusercontent.com",
       "objects.githubusercontent.com", "github-releases.githubusercontent.com"}
VERSION_RE = re.compile(r"v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-(alpha|beta|rc)\.(0|[1-9][0-9]*))?\Z")


class UpdateError(Exception):
    pass


def version_key(value):
    match = VERSION_RE.fullmatch(value) if isinstance(value, str) and len(value) <= 64 else None
    if not match:
        raise UpdateError("La versión no tiene un formato compatible.")
    a, b, c, stage, n = match.groups()
    return int(a), int(b), int(c), {"alpha": 0, "beta": 1, "rc": 2, None: 3}[stage], int(n or 0)


@dataclass(frozen=True)
class Release:
    tag: str
    notes: str
    url: str
    digest: str
    size: int

    @property
    def page(self):
        return f"{RELEASES}/tag/{self.tag}"


@dataclass(frozen=True)
class Preferences:
    automatic: bool = True
    betas: bool = False


def preferences_path():
    root = os.environ.get("LOCALAPPDATA")
    if not root:
        raise UpdateError("No se encontró la carpeta de aplicaciones de Windows.")
    return Path(root) / "TifloLate" / "updates.json"


def load_preferences(path=None):
    try:
        p = Path(path) if path is not None else preferences_path()
        if p.stat().st_size > 4096:
            raise ValueError
        data = json.loads(p.read_text(encoding="utf-8"))
        if type(data["automatic"]) is bool and type(data["betas"]) is bool:
            return Preferences(data["automatic"], data["betas"])
    except (OSError, ValueError, KeyError, TypeError, UpdateError):
        pass
    return Preferences()


def save_preferences(preferences, path=None):
    p = Path(path) if path is not None else preferences_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="updates-", dir=p.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"automatic": preferences.automatic, "betas": preferences.betas}, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, p)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def select_release(data, current=VERSION, betas=False):
    if not isinstance(data, list):
        raise UpdateError("La respuesta de GitHub no tiene el formato esperado.")
    candidates = []
    for item in data:
        if not isinstance(item, dict) or item.get("draft") is not False:
            continue
        tag = item.get("tag_name")
        if not isinstance(tag, str) or not tag.startswith("v"):
            continue
        try:
            key = version_key(tag)
        except UpdateError:
            continue
        if key <= version_key(current) or (not betas and (item.get("prerelease") is not False or key[3] != 3)):
            continue
        name = f"TifloLate-{tag}-Windows-x64.zip"
        url = f"https://github.com/{REPO}/releases/download/{tag}/{name}"
        assets = item.get("assets")
        if not isinstance(assets, list):
            continue
        for asset in assets:
            if not isinstance(asset, dict) or asset.get("name") != name or asset.get("state") != "uploaded":
                continue
            digest = asset.get("digest")
            size = asset.get("size")
            if (asset.get("browser_download_url") != url or
                not isinstance(digest, str) or not re.fullmatch(r"sha256:[a-fA-F0-9]{64}", digest) or
                type(size) is not int or not 0 < size <= MAX_ARCHIVE):
                continue
            notes = item.get("body")
            candidates.append((key, Release(tag, notes[:24000] if isinstance(notes, str) else "", url,
                                            digest.split(":")[1].lower(), size)))
    return max(candidates, key=lambda pair: pair[0])[1] if candidates else None


def safe_url(url, hosts):
    p = urlsplit(url)
    try:
        return (p.scheme == "https" and p.hostname in hosts and p.port in (None, 443)
                and p.username is None and p.password is None and not p.fragment)
    except ValueError:
        return False


class SecureRedirect(HTTPRedirectHandler):
    def __init__(self, hosts):
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not safe_url(newurl, self.hosts):
            raise UpdateError("Se rechazó una redirección fuera de GitHub por seguridad.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_url(url, hosts, accept):
    if not safe_url(url, hosts):
        raise UpdateError("La dirección de actualización no es válida.")
    req = Request(url, headers={"User-Agent": f"TifloLate/{VERSION}", "Accept": accept})
    return build_opener(SecureRedirect(hosts)).open(req, timeout=20)


def check_updates(betas=False, current=VERSION):
    try:
        with open_url(API, {"api.github.com"}, "application/vnd.github+json") as response:
            raw = response.read(4 * 1024 * 1024 + 1)
            if len(raw) > 4 * 1024 * 1024:
                raise UpdateError("La respuesta de GitHub es demasiado grande.")
        return select_release(json.loads(raw), current, betas)
    except UpdateError:
        raise
    except (OSError, ValueError, TypeError) as exc:
        raise UpdateError("No se pudo consultar GitHub. Comprueba tu conexión e inténtalo de nuevo.") from exc


def download_release(release, destination, opener=open_url):
    digest = hashlib.sha256()
    count = 0
    try:
        # La URL inicial debe ser exactamente la del activo de la release.
        expected = f"{RELEASES}/download/{release.tag}/TifloLate-{release.tag}-Windows-x64.zip"
        version_key(release.tag)
        if release.url != expected or not re.fullmatch(r"[a-f0-9]{64}", release.digest) or not 0 < release.size <= MAX_ARCHIVE:
            raise UpdateError("Metadatos de descarga no válidos.")
        with opener(release.url, CDN, "application/octet-stream") as response, open(destination, "xb") as output:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                count += len(chunk)
                if count > release.size or count > MAX_ARCHIVE:
                    raise UpdateError("La descarga supera el tamaño esperado.")
                digest.update(chunk)
                output.write(chunk)
        if count != release.size or not hmac.compare_digest(digest.hexdigest(), release.digest):
            raise UpdateError("La descarga no coincide con el tamaño o SHA-256 publicado por GitHub.")
    except UpdateError:
        raise
    except (OSError, ValueError, TypeError) as exc:
        raise UpdateError("No se pudo descargar la actualización.") from exc


def valid_part(part):
    return (part not in ("", ".", "..") and len(part) <= 255 and
            not part.endswith((" ", ".")) and not any(c in part for c in '<>:"\\|?*') and
            not any(ord(c) < 32 for c in part) and
            part.split(".")[0].upper() not in {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
                *("COM" + str(i) for i in range(1, 10)), *("LPT" + str(i) for i in range(1, 10))})


def validate_install(folder, version):
    folder = Path(folder)
    try:
        if folder.is_symlink() or not folder.is_dir():
            return False
        marker = folder / MARKER
        if marker.is_symlink() or marker.stat().st_size > 128:
            return False
        if marker.read_text(encoding="utf-8").strip() != version.removeprefix("v"):
            return False
        return all((folder / f).is_file() and not (folder / f).is_symlink() for f in (APP_EXE, HELPER_EXE)) and (folder / "_internal").is_dir() and not (folder / "_internal").is_symlink()
    except (OSError, ValueError):
        return False


def extract_package(archive, destination, tag):
    """Rechazar rutas, enlaces, colisiones Windows y tamaños desmesurados antes de extraer."""
    destination = Path(destination)
    try:
        with zipfile.ZipFile(archive) as z:
            items = z.infolist()
            if not items or len(items) > 15000 or sum(i.file_size for i in items) > MAX_EXTRACT:
                raise UpdateError("El ZIP excede los límites de seguridad.")
            entries = {}
            for item in items:
                name = item.orig_filename
                parts = name.rstrip("/").split("/")
                if len(parts) < 1 or parts[0] != "TifloLate" or not all(valid_part(p) for p in parts):
                    raise UpdateError("El ZIP contiene una ruta no permitida.")
                mode = stat.S_IFMT(item.external_attr >> 16)
                if mode not in (0, stat.S_IFREG, stat.S_IFDIR) or (item.flag_bits & 1):
                    raise UpdateError("El ZIP contiene enlaces o archivos no permitidos.")
                key = tuple(p.casefold() for p in parts)
                if key in entries:
                    raise UpdateError("El ZIP contiene nombres duplicados.")
                entries[key] = (item, parts)
            for key, (item, _) in entries.items():
                if any(prefix in entries and not entries[prefix][0].is_dir()
                       for prefix in (key[:n] for n in range(1, len(key)))):
                    raise UpdateError("El ZIP contiene una estructura de archivos incompatible.")
            destination.mkdir()
            for item, parts in entries.values():
                target = destination.joinpath(*parts)
                if item.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(item) as source, target.open("xb") as output:
                        shutil.copyfileobj(source, output, 1024 * 1024)
        root = destination / "TifloLate"
        if not validate_install(root, tag):
            raise UpdateError("El paquete no contiene una instalación completa de la versión solicitada.")
        return root
    except UpdateError:
        raise
    except (OSError, zipfile.BadZipFile, RuntimeError, ValueError) as exc:
        raise UpdateError("No se pudo extraer el paquete verificado.") from exc


def current_install():
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return None
    folder = Path(sys.executable).resolve().parent
    return folder if validate_install(folder, VERSION) else None


def prepare_update(release, install=None):
    install = Path(install) if install is not None else current_install()
    if install is None or not validate_install(install, VERSION):
        raise UpdateError("Esta instalación no admite reemplazo automático. Descarga el ZIP oficial.")
    if version_key(release.tag) <= version_key(VERSION):
        raise UpdateError("Se rechazó una versión que no es posterior a la instalada.")
    work = None
    try:
        work = Path(tempfile.mkdtemp(prefix=".tiflolate-update-", dir=install.parent))
        archive = work / "update.zip"
        download_release(release, archive)
        extract_package(archive, work / "package", release.tag)
        archive.unlink()
        shutil.copy2(install / HELPER_EXE, work / HELPER_EXE)
        return work
    except Exception as exc:
        if work is not None:
            shutil.rmtree(work, ignore_errors=True)
        if isinstance(exc, UpdateError):
            raise
        raise UpdateError("No se pudo preparar la actualización. Comprueba el espacio y los permisos de la carpeta.") from exc


def launch_update(work, install, tag):
    work, install = Path(work), Path(install)
    if not validate_install(install, VERSION) or not validate_install(work / "package" / "TifloLate", tag):
        raise UpdateError("La actualización preparada ya no es válida.")
    try:
        subprocess.Popen([str(work / HELPER_EXE), str(install), str(work), str(os.getpid()), VERSION, tag],
                         cwd=work, close_fds=True, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
    except OSError as exc:
        raise UpdateError("No se pudo iniciar el instalador externo. Los archivos actuales no se han cambiado.") from exc
