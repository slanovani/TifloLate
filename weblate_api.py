"""Cliente REST de Weblate. No depende de wxPython ni guarda credenciales."""
from dataclasses import dataclass, replace
from copy import deepcopy
import json
from urllib.parse import urlsplit, urljoin, urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError


class ApiError(Exception):
    pass


class ConflictError(ApiError):
    pass


class BatchHaltError(ApiError):
    """Fallo global: continuar el lote podría multiplicar errores o esperas."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


STATES = {0: "Sin traducir", 10: "Necesita edición", 20: "Traducida",
          30: "Aprobada", 100: "Solo lectura"}
FILTERS = (("Todas", ""), ("Pendientes", "state:<translated"),
           ("Sin traducir", "state:empty"), ("Necesitan edición", "state:needs-editing"),
           ("Traducidas", "state:translated"), ("Aprobadas", "state:approved"),
           ("Con errores de validación", "has:check"))


def forms(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(x, str) for x in value):
        return list(value)
    raise ApiError("Weblate devolvió un formato de cadena inesperado.")


def targets(unit):
    return forms(unit.get("target", [""]))


def target_forms(unit, plural_number=0):
    result = targets(unit)
    if len(forms(unit.get("source", []))) > 1 and isinstance(plural_number, int) and len(result) <= 1 and not any(result):
        result += [""] * max(0, plural_number - len(result))
    return result or [""]


def editable(unit):
    # No degradar traducciones aprobadas ni modificar estados desconocidos.
    return unit.get("state") in (0, 10, 20) and not unit.get("approved")


def state_name(unit):
    return STATES.get(unit.get("state"), "Estado no compatible: " + str(unit.get("state")))


def spoken_forms(values, empty_label):
    """Texto completo, con las formas plurales diferenciadas en una línea."""
    normalized = [" ".join(value.split()) for value in forms(values)]
    if len(normalized) <= 1:
        return normalized[0] if normalized and normalized[0] else empty_label
    return "; ".join(f"Forma {i + 1}: {value or 'vacía'}"
                     for i, value in enumerate(normalized))


def unit_label(unit):
    original = spoken_forms(unit.get("source", []), "cadena vacía")
    translation = spoken_forms(unit.get("target", []), "sin traducción")
    return f"{state_name(unit)}. Original: {original}. Traducción: {translation}."


def search_query(filter_index, search):
    condition = FILTERS[filter_index][1]
    search = search.strip()
    return f"({condition}) AND ({search})" if condition and search else condition or search


def fingerprint(unit):
    return (unit.get("id"), forms(unit.get("source", [])), targets(unit),
            unit.get("state"), unit.get("content_hash"), unit.get("last_updated"))


def validate_save(unit, values, needs_editing=False, plural_number=0):
    if not editable(unit):
        raise ApiError("Esta cadena no admite edición en esta versión.")
    if len(values) != len(target_forms(unit, plural_number)) or not all(isinstance(v, str) for v in values):
        raise ApiError("La cantidad de formas de traducción no es válida.")
    if all(v == "" for v in values):
        return {"target": values, "state": 0}
    if any(v == "" for v in values) and not needs_editing:
        raise ApiError("Completa todas las formas o marca «Necesita edición».")
    return {"target": values, "state": 10 if needs_editing else 20}


@dataclass
class Page:
    results: list
    count: int
    next: str | None
    previous: str | None
    url: str
    offset: int = 0

    def position(self, index):
        """Posición de base 1 dentro de los resultados completos, no de la página."""
        if not 0 <= index < len(self.results):
            raise IndexError("Índice de cadena fuera de la página.")
        return self.offset + index + 1

    def position_label(self, index):
        return f"{self.position(index)} de {self.count}"

    def item_label(self, index):
        # El texto del elemento nativo es lo que recibe el lector de pantalla.
        return f"{self.position_label(index)}. {unit_label(self.results[index])}"

    def range_label(self):
        if not self.results:
            return f"Sin cadenas en esta página. Total de resultados: {self.count}."
        return (f"Cadenas {self.position(0)} a {self.position(len(self.results) - 1)} "
                f"de {self.count} resultados.")

    def adjacent(self, page, direction):
        """Conserva la posición global al seguir los enlaces de paginación."""
        if direction == 1:
            offset = self.offset + len(self.results)
        elif direction == -1:
            offset = max(0, self.offset - len(page.results))
        else:
            raise ValueError("Dirección de paginación no válida.")
        return replace(page, offset=offset)


def page_from(data, url):
    if isinstance(data, list):
        data = {"results": data, "count": len(data)}
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise ApiError("La respuesta no es una lista de Weblate.")
    if not all(isinstance(item, dict) for item in data["results"]):
        raise ApiError("La lista contiene elementos no válidos.")
    return Page(data["results"], data.get("count", len(data["results"])),
                data.get("next"), data.get("previous"), url)


class WeblateClient:
    def __init__(self, server, token):
        server = server.strip().rstrip("/")
        p = urlsplit(server)
        if p.scheme != "https" and not (p.scheme == "http" and p.hostname in ("localhost", "127.0.0.1", "::1")):
            raise ApiError("Usa una URL HTTPS. HTTP solo está permitido en localhost.")
        if not p.hostname or p.username or p.password or p.query or p.fragment:
            raise ApiError("Introduce la dirección base del servidor, sin parámetros ni credenciales.")
        if not token.strip() or any(c.isspace() for c in token.strip()):
            raise ApiError("Introduce una clave API válida.")
        if server.endswith("/api"):
            server = server[:-4]
        self.server = server
        self.api = server + "/api/"
        self._token = token.strip()
        self._opener = build_opener(NoRedirect())

    def resolve(self, url, relative_to=None):
        full = urljoin(relative_to or self.api, url)
        p, base = urlsplit(full), urlsplit(self.api)
        if (p.scheme, p.netloc) != (base.scheme, base.netloc) or p.username or p.password:
            raise ApiError("Se rechazó una dirección API de otro servidor.")
        if not p.path.startswith(base.path) or p.fragment:
            raise ApiError("La dirección no corresponde a la API de este servidor.")
        return full

    def request(self, url, method="GET", payload=None):
        full_url = self.resolve(url)
        headers = {"Authorization": "Token " + self._token, "Accept": "application/json",
                   "User-Agent": "TifloLate/0.1.0-beta5"}
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = Request(full_url, data=data, headers=headers, method=method)
        try:
            with self._opener.open(req, timeout=25) as response:
                raw = response.read()
            return json.loads(raw.decode("utf-8")) if raw else None
        except HTTPError as exc:
            messages = {401: "Clave API no válida o caducada.", 403: "Tu cuenta no tiene permiso para esta operación.",
                        404: "No se encontró el recurso.", 429: "Demasiadas solicitudes; espera un momento.",
                        423: "El componente está bloqueado; inténtalo más tarde."}
            if 300 <= exc.code < 400:
                raise ApiError("El servidor redirigió la solicitud. Usa su dirección HTTPS definitiva.") from None
            detail = ""
            try:
                obj = json.loads(exc.read(8192).decode("utf-8"))
                detail = json.dumps(obj, ensure_ascii=False)[:1200].replace(self._token, "[oculto]")
            except (ValueError, OSError):
                pass
            error_type = BatchHaltError if exc.code in (401, 429, 502, 503, 504) else ApiError
            raise error_type(f"HTTP {exc.code}. {messages.get(exc.code, 'Weblate rechazó la solicitud.')} {detail}".strip()) from None
        except (URLError, TimeoutError, OSError):
            raise BatchHaltError("No se pudo conectar con Weblate o se agotó el tiempo de espera. Comprueba la conexión y el servidor.") from None
        except (ValueError, UnicodeError):
            raise ApiError("El servidor no devolvió JSON válido. Comprueba que sea un servidor Weblate.") from None

    def page(self, url):
        full = self.resolve(url)
        page = page_from(self.request(full), full)
        if page.next:
            page.next = self.resolve(page.next, full)
        if page.previous:
            page.previous = self.resolve(page.previous, full)
        return page

    def all(self, url):
        result, seen = [], set()
        while url:
            if url in seen:
                raise ApiError("El servidor devolvió un ciclo de paginación.")
            seen.add(url)
            page = self.page(url)
            result.extend(page.results)
            url = page.next
        return result

    def projects(self):
        return self.all("projects/")

    def components(self, project):
        return self.all(project["components_list_url"])

    def translations(self, component):
        return self.all(component["translations_url"])

    def units(self, translation, filter_index, search):
        url = self.resolve(translation["units_list_url"])
        q = search_query(filter_index, search)
        if q:
            url += ("&" if "?" in url else "?") + urlencode({"q": q})
        return self.page(url)

    def save(self, unit, values, needs_editing, plural_number=0):
        payload = validate_save(unit, values, needs_editing, plural_number)
        uid = int(unit["id"])
        path = f"units/{uid}/"
        current = self.request(path)
        if fingerprint(current) != fingerprint(unit):
            raise ConflictError("La cadena cambió en el servidor. No se envió tu edición. Copia tu borrador y recarga antes de volver a intentar.")
        try:
            result = self.request(path, "PATCH", payload)
            if isinstance(result, dict) and result.get("id") == uid and "source" in result and "target" in result and "state" in result:
                updated = result
            else:
                # Algunas versiones devuelven una respuesta parcial tras PATCH.
                updated = self.request(path)
        except ApiError as exc:
            error_type = BatchHaltError if isinstance(exc, BatchHaltError) else ApiError
            raise error_type("No se confirmó el guardado. Conserva tu borrador; comprueba la cadena antes de reintentar. " + str(exc)) from None
        if targets(updated) != values:
            raise ApiError("La escritura se envió, pero el texto devuelto es diferente. Conserva tu borrador y recarga para comprobarlo.")
        if updated.get("state") != payload["state"]:
            raise ApiError("El servidor devolvió un estado distinto al solicitado. Conserva tu borrador y recarga para comprobarlo.")
        return updated


class DemoClient:
    """Servidor en memoria: no realiza ninguna solicitud de red."""
    server = "Demostración sin conexión"

    def __init__(self):
        rows = [
            (["Open file"], [""], 0, "menu.file.open", ""),
            (["Save changes"], ["Guardar cambios"], 20, "menu.file.save", ""),
            (["Delete %s?"], ["¿Eliminar %s?"], 10, "dialog.delete", "Conserva el marcador %s."),
            (["%d file selected", "%d files selected"], ["", ""], 0, "selection.count", "Conserva %d en ambas formas."),
            (["Screen reader"], ["Lector de pantalla"], 30, "settings.accessibility", ""),
            (["Version 1.0"], ["Versión 1.0"], 100, "about.version", ""),
            (["Connection lost.\nTry again."], [""], 0, "network.error", "Mensaje de dos líneas."),
        ]
        self.data = [{"id": i + 1, "source": s, "target": t, "state": state,
                      "context": ctx, "note": note} for i, (s, t, state, ctx, note) in enumerate(rows)]
        self.query = (0, "")

    def projects(self):
        return [{"name": "Proyecto de demostración", "slug": "demo"}]

    def components(self, project):
        return [{"name": "Interfaz del programa", "slug": "app"}]

    def translations(self, component):
        return [{"language": {"name": "Español", "code": "es", "plural": {"number": 2}},
                 "language_code": "es", "translated_percent": 57.1}]

    def units(self, translation, filter_index, search):
        self.query = (filter_index, search)
        return self.page("0")

    def page(self, url):
        idx, search = self.query
        allowed = {0: None, 1: (0, 10), 2: (0,), 3: (10,), 4: (20,), 5: (30,), 6: ()}[idx]
        filtered = [u for u in self.data if (allowed is None or u["state"] in allowed)
                    and search.casefold() in (" ".join(u["source"] + u["target"]) + " " + u["context"]).casefold()]
        start = int(url)
        size = 4
        return Page(deepcopy(filtered[start:start+size]), len(filtered),
                    str(start+size) if start+size < len(filtered) else None,
                    str(start-size) if start else None, url)

    def save(self, unit, values, needs_editing, plural_number=0):
        payload = validate_save(unit, values, needs_editing, plural_number)
        current = next(u for u in self.data if u["id"] == unit["id"])
        if fingerprint(current) != fingerprint(unit):
            raise ConflictError("La cadena ha cambiado. Recarga el proyecto.")
        current.update(deepcopy(payload))
        return deepcopy(current)
