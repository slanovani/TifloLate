"""Pruebas sin Windows ni un lector real: backend WinCred y salida simulados."""
import unittest
import tempfile
from pathlib import Path

from session_store import SessionStore, SavedSession, SessionStoreError, DPAPIStore
from reader_feedback import ReaderFeedback
from weblate_api import Page, DemoClient, unit_label


class WindowsErrorMock(Exception):
    def __init__(self, code):
        self.winerror = code


class FakeCredentials:
    CRED_TYPE_GENERIC = 1
    CRED_PERSIST_LOCAL_MACHINE = 2

    def __init__(self):
        self.saved = None
        self.failure = None

    def CredWrite(self, credential, flags):
        if self.failure:
            raise WindowsErrorMock(self.failure)
        # pywin32 espera WCHAR Unicode y devuelve bytes UTF-16LE.
        if not isinstance(credential["CredentialBlob"], str):
            raise TypeError("Debe ser Unicode")
        self.saved = credential.copy()
        self.saved["CredentialBlob"] = credential["CredentialBlob"].encode("utf-16-le")

    def CredRead(self, name, kind, flags):
        if self.failure:
            raise WindowsErrorMock(self.failure)
        if self.saved is None:
            raise WindowsErrorMock(1168)
        return self.saved

    def CredDelete(self, name, kind, flags):
        if self.failure:
            raise WindowsErrorMock(self.failure)
        if self.saved is None:
            raise WindowsErrorMock(1168)
        self.saved = None


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.backend = FakeCredentials()
        self.store = SessionStore(self.backend)
        self.session = SavedSession("https://example.org/weblate", "wlu_test_token")

    def test_initial_no_session(self):
        self.assertIsNone(self.store.load())

    def test_remember_and_restore_exact_server_and_token(self):
        self.store.save(self.session)
        self.assertEqual(self.backend.saved["Type"], 1)
        self.assertEqual(self.backend.saved["Persist"], 2)
        self.assertIn("wlu_test_token", self.backend.saved["CredentialBlob"].decode("utf-16-le"))
        self.assertEqual(SessionStore(self.backend).load(), self.session)
        self.assertNotIn("wlu_test_token", repr(self.session))

    def test_replace_remembered_account(self):
        self.store.save(self.session)
        replacement = SavedSession("https://example.net", "wlu_replacement")
        self.store.save(replacement)
        self.assertEqual(self.store.load(), replacement)

    def test_disconnect_forgets_and_is_idempotent(self):
        self.store.save(self.session)
        self.store.forget()
        self.assertIsNone(self.store.load())
        self.store.forget()

    def test_unavailable_manager_does_not_leak_token(self):
        self.backend.failure = 5
        for method, args in ((self.store.save, (self.session,)), (self.store.load, ()), (self.store.forget, ())):
            with self.assertRaises(SessionStoreError) as err:
                method(*args)
            self.assertNotIn(self.session.token, str(err.exception))

    def test_malformed_session(self):
        self.store.save(self.session)
        self.backend.saved["CredentialBlob"] = b"not json"
        with self.assertRaises(SessionStoreError):
            self.store.load()


class FakeDPAPI:
    """Simula resultados protegidos del SO; no es cifrado real."""
    def __init__(self):
        self.blobs = {}
        self.counter = 0

    def CryptProtectData(self, data, desc, entropy, reserved, prompt, flags):
        assert flags == 1
        self.counter += 1
        blob = f"opaque-windows-blob-{self.counter}".encode()
        self.blobs[blob] = data
        return blob

    def CryptUnprotectData(self, data, entropy, reserved, prompt, flags):
        assert flags == 1
        return "TifloLate Weblate", self.blobs[data]


class FallbackTests(unittest.TestCase):
    def test_wincred_fails_dpapi_saves_and_restores(self):
        with tempfile.TemporaryDirectory() as td:
            backend = FakeCredentials()
            backend.failure = 5
            crypto = FakeDPAPI()
            backup = DPAPIStore(td, crypto)
            store = SessionStore(backend, backup)
            session = SavedSession("https://example.org/weblate", "wlu_token_privado")
            store.save(session)
            self.assertNotIn(b"wlu_token_privado", (Path(td) / "session.dpapi").read_bytes())
            self.assertEqual(SessionStore(backend, DPAPIStore(td, crypto)).load(), session)
            backend.failure = None
            store.forget()
            self.assertFalse((Path(td) / "session.dpapi").exists())
            self.assertIsNone(store.load())

    def test_wincred_success_removes_old_backup(self):
        with tempfile.TemporaryDirectory() as td:
            backend = FakeCredentials()
            backup = DPAPIStore(td, FakeDPAPI())
            backup.save(SavedSession("https://old.example", "old"))
            store = SessionStore(backend, backup)
            new = SavedSession("https://new.example", "new")
            store.save(new)
            self.assertFalse((Path(td) / "session.dpapi").exists())
            self.assertEqual(store.load(), new)


class FakeReader:
    def __init__(self, active, result=None):
        self.active = active
        self.result = result
        self.notifications = []

    def is_active(self):
        return self.active

    def speak(self, message, interrupt):
        self.notifications.append((message, interrupt))
        return self.result


class FeedbackTests(unittest.TestCase):
    def test_speaks_only_to_one_active_reader(self):
        first, second = FakeReader(True), FakeReader(True)
        feedback = ReaderFeedback([lambda: first, lambda: second])
        self.assertTrue(feedback.speak("Guardada en el servidor."))
        self.assertEqual(first.notifications, [("Guardada en el servidor.", False)])
        self.assertEqual(second.notifications, [])

    def test_skips_inactive_and_broken_readers(self):
        inactive, active = FakeReader(False), FakeReader(True)
        def broken():
            raise ImportError("Reader absent")
        feedback = ReaderFeedback([broken, lambda: inactive, lambda: active])
        self.assertTrue(feedback.speak("Guardada."))
        self.assertEqual(inactive.notifications, [])
        self.assertEqual(active.notifications, [("Guardada.", False)])

    def test_native_dialog_fallback_if_none_active(self):
        feedback = ReaderFeedback([lambda: FakeReader(False)])
        self.assertFalse(feedback.speak("Guardada."))

    def test_failure_of_reader_attempts_next(self):
        first, second = FakeReader(True, False), FakeReader(True)
        self.assertTrue(ReaderFeedback([lambda: first, lambda: second]).speak("Guardada."))
        self.assertEqual(len(second.notifications), 1)


class TranslationListTests(unittest.TestCase):
    def test_original_and_translation_in_native_item(self):
        p = Page([{"source": ["Save changes"], "target": ["Guardar cambios"], "state": 20}],
                 2000, None, None, "", 699)
        label = p.item_label(0)
        self.assertIn("700 de 2000. Traducida.", label)
        self.assertIn("Original: Save changes.", label)
        self.assertIn("Traducción: Guardar cambios.", label)

    def test_no_translation_and_plural(self):
        self.assertIn("Traducción: sin traducción.", unit_label({"source": ["Open"], "target": [""], "state": 0}))
        text = unit_label({"source": ["One", "Many"], "target": ["Uno", ""], "state": 10})
        self.assertIn("Original: Forma 1: One; Forma 2: Many.", text)
        self.assertIn("Traducción: Forma 1: Uno; Forma 2: vacía.", text)

    def test_long_strings_are_not_truncated(self):
        original = "long original " * 50 + "end-source"
        target = "traducción " * 60 + "fin-destino"
        text = unit_label({"source": [original], "target": [target], "state": 20})
        self.assertIn("end-source", text)
        self.assertIn("fin-destino", text)

    def test_demo_save_updates_list_translation(self):
        demo = DemoClient()
        page = demo.units(demo.translations({})[0], 0, "")
        page.results[0] = demo.save(page.results[0], ["Abrir archivo"], False)
        self.assertIn("Traducción: Abrir archivo.", page.item_label(0))


if __name__ == "__main__":
    unittest.main()
