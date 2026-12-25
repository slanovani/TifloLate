import unittest
from drafts import DraftQueue, save_batch
from weblate_api import DemoClient, ApiError, ConflictError, BatchHaltError
from unittest.mock import Mock


class DraftTests(unittest.TestCase):
    def setUp(self):
        self.demo = DemoClient()
        self.translation = self.demo.translations({})[0]
        self.page = self.demo.units(self.translation, 0, "")
        self.queue = DraftQueue()

    def test_across_pages_and_reload(self):
        u1 = self.page.results[0]
        self.queue.stage(u1, ["Abrir archivo"], False, 2)
        page2 = self.demo.page(self.page.next)
        u2 = page2.results[-1]
        self.queue.stage(u2, ["Conexión perdida"], False, 2)
        self.assertEqual(len(self.queue), 2)
        self.assertIn("Borrador sin guardar", self.queue.label(self.page, 0))
        self.assertIn("Abrir archivo", self.queue.label(self.page, 0))
        result = save_batch(self.demo, self.queue.snapshot())
        self.assertEqual(len(result.confirmed), 2)
        self.assertFalse(result.failed)
        self.assertIn("2 traducciones guardadas", result.summary(True))
        self.assertEqual(self.demo.units(self.translation, 0, "").results[0]["target"], ["Abrir archivo"])

    def test_reverting_removes_draft(self):
        u = self.page.results[0]
        self.queue.stage(u, ["Abrir"], False, 0)
        self.queue.stage(u, [""], False, 0)
        self.assertEqual(len(self.queue), 0)

    def test_plural_invalid_draft_survives(self):
        u = self.page.results[3]
        self.queue.stage(u, ["%d archivo", ""], False, 2)
        self.queue.stage(self.page.results[0], ["Abrir"], False, 2)
        result = save_batch(self.demo, self.queue.snapshot())
        self.assertIn(u["id"], result.failed)
        self.assertIn(self.page.results[0]["id"], result.confirmed)
        self.assertEqual(self.queue.get(u["id"]).values, ("%d archivo", ""))

    def test_original_snapshot_preserved_when_server_changes(self):
        u = self.page.results[0]
        self.queue.stage(u, ["Abrir"], False, 2)
        self.demo.save(u, ["Abrir documento"], False, 2)
        latest = self.demo.units(self.translation, 0, "").results[0]
        self.queue.stage(latest, ["Abrir archivo"], False, 2)
        draft = self.queue.get(u["id"])
        self.assertEqual(draft.unit["target"], [""])
        result = save_batch(self.demo, self.queue.snapshot())
        self.assertIn(u["id"], result.failed)
        self.assertEqual(self.demo.units(self.translation, 0, "").results[0]["target"], ["Abrir documento"])

    def test_global_failure_stops_remaining_requests_and_keeps_drafts(self):
        for unit in self.page.results[:3]:
            self.queue.stage(unit, ["Cambio"], False, 0)
        client = Mock()
        client.save.side_effect = BatchHaltError("Sin conexión")
        result = save_batch(client, self.queue.snapshot())
        self.assertEqual(client.save.call_count, 1)
        self.assertEqual(len(result.failed), 3)
        self.assertEqual(len(result.confirmed), 0)
        self.assertIn("No se intentó guardar", result.report())

    def test_pending_erasure_requires_confirmation_marker(self):
        u = self.page.results[1]
        self.queue.stage(u, [""], False, 0)
        self.assertTrue(self.queue.get(u["id"]).removes_existing_translation)

    def test_discard_only_one(self):
        for unit in self.page.results[:2]:
            self.queue.stage(unit, ["Cambio"], False, 0)
        self.queue.discard(self.page.results[0]["id"])
        self.assertEqual(len(self.queue), 1)
        self.queue.clear()
        self.assertEqual(len(self.queue), 0)


if __name__ == "__main__":
    unittest.main()
