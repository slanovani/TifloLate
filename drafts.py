"""Borradores locales y guardado por lote con resultados individuales."""
from copy import deepcopy
from dataclasses import dataclass, field
from weblate_api import ApiError, BatchHaltError, target_forms, validate_save, unit_label


@dataclass(frozen=True)
class Draft:
    unit: dict
    values: tuple
    needs_editing: bool
    plural_number: int

    @property
    def uid(self):
        return int(self.unit["id"])

    @property
    def removes_existing_translation(self):
        return all(v == "" for v in self.values) and any(target_forms(self.unit, self.plural_number))


class DraftQueue:
    """Una cola por traducción (componente e idioma); sobrevive páginas y filtros."""

    def __init__(self):
        self._drafts = {}

    def __len__(self):
        return len(self._drafts)

    def get(self, uid):
        return self._drafts.get(int(uid))

    def discard(self, uid):
        self._drafts.pop(int(uid), None)

    def clear(self):
        self._drafts.clear()

    def snapshot(self):
        return tuple(self._drafts.values())

    def stage(self, unit, values, needs_editing, plural_number):
        uid = int(unit["id"])
        existing = self.get(uid)
        original = existing.unit if existing else deepcopy(unit)
        number = existing.plural_number if existing else plural_number
        baseline = target_forms(original, number)
        baseline_needs = original.get("state") == 10
        if list(values) == baseline and bool(needs_editing) == baseline_needs:
            self.discard(uid)
            return
        self._drafts[uid] = Draft(original, tuple(values), bool(needs_editing), number)

    def label(self, page, index):
        unit = page.results[index]
        draft = self.get(unit["id"])
        if draft is None:
            return page.item_label(index)
        preview = dict(unit, target=list(draft.values))
        return f"{page.position_label(index)}. Borrador sin guardar. {unit_label(preview)}"


@dataclass
class BatchResult:
    confirmed: dict = field(default_factory=dict)
    failed: dict = field(default_factory=dict)

    def summary(self, demo=False):
        n, m = len(self.confirmed), len(self.failed)
        destination = "en la demostración (sin envío al servidor)" if demo else "correctamente en el servidor"
        if n == 1:
            message = f"1 traducción guardada {destination}."
        else:
            message = f"{n} traducciones guardadas {destination}."
        if m:
            message += f" {m} {'borrador pendiente' if m == 1 else 'borradores pendientes'} sin guardar."
        return message

    def report(self):
        lines = []
        for uid, (draft, error) in self.failed.items():
            source = " ".join(draft.unit.get("source", [])) if isinstance(draft.unit.get("source"), list) else str(draft.unit.get("source", ""))
            lines.append(f"Cadena {uid}: {source[:160]}\n{error}")
        return "\n\n".join(lines)


def save_batch(client, drafts):
    """Guarda cada unidad exactamente una vez; conserva no confirmadas para revisar."""
    result = BatchResult()
    halted = False
    for draft in drafts:
        if halted:
            result.failed[draft.uid] = (draft, "No se intentó guardar: se detuvo el lote por un problema de conexión, autenticación o disponibilidad.")
            continue
        try:
            values = list(draft.values)
            validate_save(draft.unit, values, draft.needs_editing, draft.plural_number)
            updated = client.save(draft.unit, values, draft.needs_editing, draft.plural_number)
            result.confirmed[draft.uid] = updated
        except BatchHaltError as exc:
            result.failed[draft.uid] = (draft, str(exc))
            halted = True
        except ApiError as exc:
            result.failed[draft.uid] = (draft, str(exc))
        except Exception as exc:
            # No reintentar una escritura cuyo resultado podría ser incierto.
            result.failed[draft.uid] = (draft, f"Error inesperado: {type(exc).__name__}. Comprueba la cadena antes de volver a guardar.")
    return result
