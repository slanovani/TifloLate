"""Notificaciones explícitas de accesibilidad a JAWS o NVDA; ninguna voz propia."""

def jaws_reader():
    from accessible_output2.outputs.jaws import Jaws
    return Jaws()


def nvda_reader():
    from accessible_output2.outputs.nvda import NVDA
    return NVDA()


class ReaderFeedback:
    def __init__(self, factories=None):
        self.factories = (jaws_reader, nvda_reader) if factories is None else factories

    def speak(self, message):
        """Envía texto al lector activo. Devuelve False para el respaldo nativo."""
        for factory in self.factories:
            try:
                reader = factory()
                if not reader.is_active():
                    continue
                result = reader.speak(message, interrupt=False)
                if result is not False:
                    return True
            except Exception:
                # Un lector no instalado o un puente inaccesible no bloquea el cliente.
                continue
        return False
