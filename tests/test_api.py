import json
import threading
import unittest
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
from weblate_api import (WeblateClient, DemoClient, ApiError, ConflictError, search_query,
                         validate_save, target_forms, editable, page_from, Page)


class FakeWeblate(BaseHTTPRequestHandler):
    unit = {"id": 7, "source": ["Open"], "target": [""], "state": 0,
            "context": "menu.open", "content_hash": "1", "last_updated": "old"}
    patch_count = 0
    requests = []
    partial_patch = False
    wrong_state = False
    redirected = False

    def log_message(self, *args):
        pass

    def send_data(self, data, status=200):
        raw = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        p = urlsplit(self.path)
        type(self).requests.append(("GET", p.path, p.query))
        if self.headers.get("Authorization") != "Token test-secret":
            self.send_data({"detail": "Invalid token"}, 401)
            return
        if p.path == "/api/projects/":
            if type(self).redirected:
                self.send_response(302)
                self.send_header("Location", "http://localhost:1/")
                self.end_headers()
            elif parse_qs(p.query).get("page") == ["2"]:
                self.send_data({"count": 2, "results": [{"name": "Second"}], "next": None})
            else:
                self.send_data({"count": 2, "results": [{"name": "Demo", "components_list_url": "/api/projects/demo/components/"}], "next": "?page=2"})
        elif p.path == "/api/projects/demo/components/":
            self.send_data({"results": [{"name": "App", "translations_url": "/api/components/demo/app/translations/"}]})
        elif p.path == "/api/components/demo/app/translations/":
            self.send_data({"results": [{"language_code": "es", "units_list_url": "/api/translations/demo/app/es/units/"}]})
        elif p.path == "/api/translations/demo/app/es/units/":
            self.send_data({"count": 1, "results": [type(self).unit], "next": None, "previous": None})
        elif p.path == "/api/units/7/":
            self.send_data(type(self).unit)
        else:
            self.send_data({"detail": "Forbidden"}, 403)

    def do_PATCH(self):
        type(self).requests.append(("PATCH", self.path, ""))
        if self.headers.get("Authorization") != "Token test-secret":
            self.send_data({"detail": "Invalid token"}, 401)
            return
        if self.path != "/api/units/7/":
            self.send_data({"detail": "Forbidden"}, 403)
            return
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).patch_count += 1
        type(self).unit.update(payload)
        if type(self).wrong_state:
            type(self).unit["state"] = 10
        type(self).unit["last_updated"] = "new"
        self.send_data(payload if type(self).partial_patch else type(self).unit)


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeWeblate)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = "http://127.0.0.1:" + str(cls.server.server_port)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        FakeWeblate.unit = {"id": 7, "source": ["Open"], "target": [""], "state": 0,
                            "context": "menu.open", "content_hash": "1", "last_updated": "old"}
        FakeWeblate.patch_count = 0
        FakeWeblate.requests = []
        FakeWeblate.partial_patch = False
        FakeWeblate.wrong_state = False
        FakeWeblate.redirected = False
        self.client = WeblateClient(self.base, "test-secret")

    def test_workflow_pagination_query_and_save(self):
        projects = self.client.projects()
        self.assertEqual(len(projects), 2)
        components = self.client.components(projects[0])
        translations = self.client.translations(components[0])
        page = self.client.units(translations[0], 2, "open file")
        query = FakeWeblate.requests[-1][2]
        self.assertEqual(parse_qs(query)["q"], ["(state:empty) AND (open file)"])
        updated = self.client.save(page.results[0], ["Abrir"], False)
        self.assertEqual(updated["target"], ["Abrir"])
        self.assertEqual(updated["state"], 20)
        self.assertEqual(FakeWeblate.patch_count, 1)

    def test_partial_patch_response(self):
        FakeWeblate.partial_patch = True
        updated = self.client.save(deepcopy(FakeWeblate.unit), ["Abrir"], False)
        self.assertEqual(updated["id"], 7)
        self.assertEqual(FakeWeblate.patch_count, 1)

    def test_save_rejects_wrong_returned_state(self):
        FakeWeblate.wrong_state = True
        with self.assertRaisesRegex(ApiError, "estado distinto"):
            self.client.save(deepcopy(FakeWeblate.unit), ["Abrir"], False)
        self.assertEqual(FakeWeblate.patch_count, 1)

    def test_conflict_blocks_writes(self):
        old = deepcopy(FakeWeblate.unit)
        FakeWeblate.unit["target"] = ["Abrir archivo"]
        with self.assertRaises(ConflictError):
            self.client.save(old, ["Abrir"], False)
        self.assertEqual(FakeWeblate.patch_count, 0)

    def test_bad_token(self):
        with self.assertRaisesRegex(ApiError, "401"):
            WeblateClient(self.base, "invalid").projects()

    def test_forbidden(self):
        with self.assertRaisesRegex(ApiError, "403"):
            self.client.request("forbidden/")

    def test_cross_origin_is_blocked(self):
        with self.assertRaises(ApiError):
            self.client.request("https://other.example/api/projects/")
        self.assertEqual(FakeWeblate.requests, [])

    def test_redirect_blocked(self):
        FakeWeblate.redirected = True
        with self.assertRaisesRegex(ApiError, "redirigió"):
            self.client.projects()
        self.assertEqual(len(FakeWeblate.requests), 1)

    def test_https_required_for_remote_servers(self):
        with self.assertRaises(ApiError):
            WeblateClient("http://example.org", "token")

    def test_outside_api_blocked(self):
        with self.assertRaises(ApiError):
            self.client.resolve("/admin/")

    def test_prefix_server_url(self):
        client = WeblateClient("https://example.org/weblate/api/", "token")
        self.assertEqual(client.resolve("projects/"), "https://example.org/weblate/api/projects/")


class ModelTests(unittest.TestCase):
    def test_demo_plural_and_save(self):
        demo = DemoClient()
        project = demo.projects()[0]
        component = demo.components(project)[0]
        translation = demo.translations(component)[0]
        page = demo.units(translation, 0, "")
        self.assertEqual(page.count, 7)
        self.assertEqual(len(page.results), 4)
        unit = page.results[3]
        updated = demo.save(unit, ["%d archivo", "%d archivos"], False, 2)
        self.assertEqual(updated["target"], ["%d archivo", "%d archivos"])
        self.assertEqual(demo.page(page.next).results[0]["state"], 30)

    def test_demo_filter_and_search(self):
        demo = DemoClient()
        tr = demo.translations({})[0]
        page = demo.units(tr, 2, "connection")
        self.assertEqual(page.count, 1)
        self.assertEqual(page.results[0]["id"], 7)

    def test_partial_plural_validation(self):
        unit = {"source": ["one", "many"], "target": [""], "state": 0}
        self.assertEqual(target_forms(unit, 3), ["", "", ""])
        with self.assertRaises(ApiError):
            validate_save(unit, ["uno", "", ""], False, 3)
        self.assertEqual(validate_save(unit, ["uno", "", ""], True, 3)["state"], 10)

    def test_empty_clear(self):
        unit = {"source": ["x"], "target": ["y"], "state": 20}
        self.assertEqual(validate_save(unit, [""], False), {"target": [""], "state": 0})

    def test_readonly_approved_unknown(self):
        for state in (30, 100, 55):
            unit = {"source": ["x"], "target": ["y"], "state": state}
            self.assertFalse(editable(unit))
            with self.assertRaises(ApiError):
                validate_save(unit, ["z"])

    def test_exact_text(self):
        unit = {"source": ["x"], "target": [""], "state": 0}
        self.assertEqual(validate_save(unit, ["  línea\nsegunda  "])["target"], ["  línea\nsegunda  "])

    def test_filter_query(self):
        self.assertEqual(search_query(0, " phrase "), "phrase")
        self.assertEqual(search_query(1, ""), "state:<translated")

    def test_invalid_list(self):
        with self.assertRaises(ApiError):
            page_from({"detail": "wrong"}, "url")


class GlobalPositionTests(unittest.TestCase):
    @staticmethod
    def make_page(count, size):
        return Page([{"source": ["Open"], "target": [""], "state": 0}
                     for _ in range(size)], count, None, None, "")

    def test_first_page_label(self):
        page = self.make_page(2000, 100)
        self.assertTrue(page.item_label(0).startswith("1 de 2000. Sin traducir"))
        self.assertEqual(page.position_label(99), "100 de 2000")
        self.assertEqual(page.range_label(), "Cadenas 1 a 100 de 2000 resultados.")

    def test_global_position_700_and_next_page(self):
        page = self.make_page(2000, 100)
        for _ in range(6):
            page = page.adjacent(self.make_page(2000, 100), 1)
        self.assertEqual(page.position_label(99), "700 de 2000")
        self.assertTrue(page.item_label(99).startswith("700 de 2000."))
        page = page.adjacent(self.make_page(2000, 100), 1)
        self.assertEqual(page.position_label(0), "701 de 2000")

    def test_partial_final_page_and_back(self):
        page = self.make_page(205, 100)
        page = page.adjacent(self.make_page(205, 100), 1)
        final = page.adjacent(self.make_page(205, 5), 1)
        self.assertEqual(final.position_label(0), "201 de 205")
        self.assertEqual(final.position_label(4), "205 de 205")
        back = final.adjacent(self.make_page(205, 100), -1)
        self.assertEqual(back.position_label(0), "101 de 205")
        self.assertEqual(back.position_label(99), "200 de 205")

    def test_demo_pagination_and_filter_reset(self):
        demo = DemoClient()
        tr = demo.translations({})[0]
        page = demo.units(tr, 0, "")
        second = page.adjacent(demo.page(page.next), 1)
        self.assertEqual(second.position_label(0), "5 de 7")
        self.assertEqual(second.position_label(2), "7 de 7")
        first = second.adjacent(demo.page(second.previous), -1)
        self.assertEqual(first.position_label(0), "1 de 7")
        filtered = demo.units(tr, 2, "")
        self.assertEqual(filtered.position_label(0), f"1 de {filtered.count}")

    def test_save_keeps_global_position(self):
        page = self.make_page(2000, 100)
        page = page.adjacent(self.make_page(2000, 100), 1)
        page.results[36] = {"source": ["Open"], "target": ["Abrir"], "state": 20}
        self.assertTrue(page.item_label(36).startswith("137 de 2000. Traducida"))

    def test_empty_results(self):
        page = self.make_page(0, 0)
        self.assertEqual(page.range_label(), "Sin cadenas en esta página. Total de resultados: 0.")
        with self.assertRaises(IndexError):
            page.position(0)


if __name__ == "__main__":
    unittest.main()
