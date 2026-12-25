"""Sesiones protegidas por Windows: WinCred Unicode, con respaldo DPAPI."""
from dataclasses import dataclass, field
from pathlib import Path
import json
import os
import tempfile


class SessionStoreError(Exception):
    """Mensaje de diagnóstico seguro, sin credenciales."""


@dataclass(frozen=True)
class SavedSession:
    server: str
    token: str = field(repr=False)


def serialize(session):
    return json.dumps({"server": session.server, "token": session.token}, ensure_ascii=False)


def deserialize(text):
    try:
        data = json.loads(text)
        if not isinstance(data["server"], str) or not isinstance(data["token"], str):
            raise ValueError
        if not data["server"] or not data["token"]:
            raise ValueError
        return SavedSession(data["server"], data["token"])
    except (KeyError, ValueError, TypeError):
        raise SessionStoreError("La sesión recordada no es válida. Olvídala y vuelve a conectarte.") from None


def diagnostic(exc):
    """Solo tipo de excepción y código numérico, nunca su texto libre."""
    code = getattr(exc, "winerror", None)
    if not isinstance(code, int):
        code = getattr(exc, "errno", None)
    return f"{type(exc).__name__}, código {code}" if isinstance(code, int) else type(exc).__name__


class DPAPIStore:
    """Respaldo cifrado para el usuario de Windows actual, nunca texto plano."""
    UI_FORBIDDEN = 1

    def __init__(self, directory=None, crypto=None):
        self.directory = Path(directory) if directory is not None else None
        self.crypto = crypto

    def _directory(self):
        if self.directory is not None:
            return self.directory
        root = os.environ.get("LOCALAPPDATA")
        if not root:
            raise SessionStoreError("No se encontró la carpeta local de aplicaciones de Windows.")
        return Path(root) / "TifloLate"

    def _path(self):
        return self._directory() / "session.dpapi"

    def _crypt(self):
        if self.crypto is not None:
            return self.crypto
        import win32crypt
        return win32crypt

    def load(self):
        try:
            path = self._path()
            if not path.exists():
                return None
            if path.stat().st_size > 1024 * 1024:
                raise SessionStoreError("El archivo de sesión cifrado es demasiado grande.")
            _, plain = self._crypt().CryptUnprotectData(
                path.read_bytes(), None, None, None, self.UI_FORBIDDEN)
            return deserialize(plain.decode("utf-8"))
        except SessionStoreError:
            raise
        except Exception as exc:
            raise SessionStoreError("No se pudo recuperar la sesión cifrada con DPAPI (" + diagnostic(exc) + ").") from None

    def save(self, session):
        tmp = None
        try:
            path = self._path()
            path.parent.mkdir(parents=True, exist_ok=True)
            encrypted = self._crypt().CryptProtectData(
                serialize(session).encode("utf-8"), "TifloLate Weblate", None, None, None, self.UI_FORBIDDEN)
            if not isinstance(encrypted, bytes) or not encrypted:
                raise ValueError("Salida cifrada inválida")
            fd, name = tempfile.mkstemp(prefix="session-", dir=path.parent)
            tmp = Path(name)
            with os.fdopen(fd, "wb") as f:
                f.write(encrypted)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
            tmp = None
            if self.load() != session:
                raise ValueError("Verificación fallida")
        except Exception as exc:
            raise SessionStoreError("No se pudo guardar la sesión con DPAPI (" + diagnostic(exc) + ").") from None
        finally:
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass

    def forget(self):
        try:
            self._path().unlink(missing_ok=True)
        except Exception as exc:
            raise SessionStoreError("No se pudo eliminar la sesión cifrada (" + diagnostic(exc) + ").") from None


class SessionStore:
    TARGET = "TifloLate:Weblate:sesion-v1"

    def __init__(self, backend=None, fallback=None):
        self._backend = backend
        # Las pruebas que inyectan WinCred pueden usar un respaldo simulado.
        self.fallback = DPAPIStore() if backend is None and fallback is None else fallback

    def _credentials(self):
        if self._backend is not None:
            return self._backend
        try:
            import win32cred
        except ImportError:
            raise SessionStoreError("El Administrador de credenciales de Windows no está disponible.") from None
        return win32cred

    @staticmethod
    def _not_found(exc):
        return getattr(exc, "winerror", None) == 1168

    def _load_wincred(self):
        manager = self._credentials()
        try:
            cred = manager.CredRead(self.TARGET, manager.CRED_TYPE_GENERIC, 0)
        except Exception as exc:
            if self._not_found(exc):
                return None
            raise SessionStoreError("No se pudo leer WinCred (" + diagnostic(exc) + ").") from None
        try:
            blob = cred["CredentialBlob"]
            if isinstance(blob, bytes):
                # pywin32 escribe WCHAR Unicode y devuelve sus bytes UTF-16LE.
                try:
                    return deserialize(blob.decode("utf-16-le").rstrip("\x00"))
                except (SessionStoreError, UnicodeError):
                    return deserialize(blob.decode("utf-8").rstrip("\x00"))
            return deserialize(blob)
        except (KeyError, UnicodeError, TypeError):
            raise SessionStoreError("La credencial almacenada no tiene un formato válido.") from None

    def load(self):
        # Si se recurrió al respaldo, es la sesión más reciente.
        if self.fallback is not None:
            session = self.fallback.load()
            if session is not None:
                return session
        return self._load_wincred()

    def _save_wincred(self, session):
        manager = self._credentials()
        try:
            manager.CredWrite({
                "Flags": 0,
                "Type": manager.CRED_TYPE_GENERIC,
                "TargetName": self.TARGET,
                "UserName": "TifloLate",
                "Comment": "Sesion recordada de Weblate",
                # CredWrite de pywin32 espera str Unicode, NO bytes UTF-8.
                "CredentialBlob": serialize(session),
                "Persist": manager.CRED_PERSIST_LOCAL_MACHINE,
            }, 0)
            if self._load_wincred() != session:
                raise ValueError("Verificación fallida")
        except Exception as exc:
            raise SessionStoreError("WinCred no pudo recordar la sesión (" + diagnostic(exc) + ").") from None

    def save(self, session):
        try:
            self._save_wincred(session)
            if self.fallback is not None:
                # Si había un respaldo anterior, mantener un único valor coherente.
                try:
                    self.fallback.forget()
                except SessionStoreError:
                    self.fallback.save(session)
            return
        except SessionStoreError as primary_error:
            if self.fallback is None:
                raise
            try:
                self.fallback.save(session)
            except SessionStoreError as backup_error:
                raise SessionStoreError("No se pudo recordar la sesión. " + str(primary_error) + " " + str(backup_error)) from None

    def _forget_wincred(self):
        manager = self._credentials()
        try:
            manager.CredDelete(self.TARGET, manager.CRED_TYPE_GENERIC, 0)
        except Exception as exc:
            if self._not_found(exc):
                return
            raise SessionStoreError("No se pudo eliminar WinCred (" + diagnostic(exc) + ").") from None

    def forget(self):
        errors = []
        if self.fallback is not None:
            try:
                self.fallback.forget()
            except SessionStoreError as exc:
                errors.append(str(exc))
        try:
            self._forget_wincred()
        except SessionStoreError as exc:
            errors.append(str(exc))
        if errors:
            raise SessionStoreError("No se pudo eliminar completamente la sesión recordada. " + " ".join(errors))
