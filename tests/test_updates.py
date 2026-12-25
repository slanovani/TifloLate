import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

from updates import (API, APP_EXE, HELPER_EXE, MARKER, RELEASES, Preferences, Release, UpdateError,
                     version_key, select_release, safe_url, download_release, extract_package,
                     validate_install, load_preferences, save_preferences, prepare_update)
from updater_helper import replace_install
from version import VERSION


def release_data(tag="v0.2.0", *, beta=False, digest="sha256:" + "a" * 64,
                 state="uploaded", size=100, url=None):
    name = f"TifloLate-{tag}-Windows-x64.zip"
    return {"draft": False, "prerelease": beta, "tag_name": tag, "body": "Novedades",
            "assets": [{"name": name, "browser_download_url": url or f"{RELEASES}/download/{tag}/{name}",
                        "digest": digest, "size": size, "state": state}]}


def install_at(path, version):
    path.mkdir()
    (path / APP_EXE).write_bytes(b"app")
    (path / HELPER_EXE).write_bytes(b"helper")
    (path / "_internal").mkdir()
    (path / MARKER).write_text(version, encoding="utf-8")
    return path


def package(path, version="0.2.0", extras=()):
    with zipfile.ZipFile(path, "w") as z:
        for name, content in [(APP_EXE, b"app"), (HELPER_EXE, b"helper"),
                              (MARKER, version.encode()), ("_internal/example.dll", b"library"), *extras]:
            z.writestr("TifloLate/" + name, content)


class UpdatesTests(unittest.TestCase):
    def test_versions_and_prerelease_order(self):
        self.assertLess(version_key("v0.1.0-beta.5"), version_key("0.1.0"))
        self.assertLess(version_key("0.2.0-beta.9"), version_key("0.2.0-beta.10"))
        self.assertLess(version_key("0.2.0-beta.10"), version_key("0.2.0-rc.1"))
        self.assertLess(version_key("0.9.0"), version_key("0.10.0"))
        with self.assertRaises(UpdateError):
            version_key("1.0.0;malicious")

    def test_select_channel_without_downgrades(self):
        entries = [release_data("v0.1.0"), release_data("v0.2.0"),
                   release_data("v0.3.0-beta.2", beta=True), release_data("v0.0.9")]
        self.assertEqual(select_release(entries, "0.1.0").tag, "v0.2.0")
        self.assertEqual(select_release(entries, "0.1.0", betas=True).tag, "v0.3.0-beta.2")
        self.assertIsNone(select_release(entries, "1.0.0"))
        self.assertEqual(select_release(entries, "0.1.0-beta.5").tag, "v0.2.0")

    def test_draft_missing_digest_invalid_asset_skipped(self):
        draft = dict(release_data("v0.9.0"), draft=True)
        self.assertIsNone(select_release([draft, release_data(digest=None),
            release_data(state="new"), release_data(size=0), release_data(url="https://evil.org/file.zip")]))
        self.assertIsNone(select_release([release_data("v0.2.0-beta.1", beta=False)]))

    def test_only_https_trusted_host(self):
        self.assertTrue(safe_url("https://github.com/path", {"github.com"}))
        for url in ("http://github.com/a", "https://github.com.evil.org/a", "https://github.com@evil.org/a",
                    "https://user@github.com/path", "https://github.com:12/path"):
            self.assertFalse(safe_url(url, {"github.com"}))

    def test_download_integrity_and_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "update.zip"
            data = b"test download"
            tag = "v0.2.0"
            good = Release(tag, "", f"{RELEASES}/download/{tag}/TifloLate-{tag}-Windows-x64.zip",
                           hashlib.sha256(data).hexdigest(), len(data))
            download_release(good, dest, opener=lambda *_: io.BytesIO(data))
            self.assertEqual(dest.read_bytes(), data)
            for idx, replacement in enumerate((b"bad", b"X" * len(data), data + b"!")):
                with self.assertRaises(UpdateError):
                    download_release(good, dest.with_name(f"bad{idx}"), opener=lambda *_: io.BytesIO(replacement))

    def test_extract_and_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package(root / "ok.zip")
            path = extract_package(root / "ok.zip", root / "out", "v0.2.0")
            self.assertTrue(validate_install(path, "0.2.0"))
            self.assertFalse(validate_install(path, "0.1.0"))

    def test_extract_rejects_traversal_duplicates_and_ads(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for idx, name in enumerate(("../outside", "C:/file", "_internal/secret:stream",
                                        APP_EXE.lower(), "CON.txt", "_internal\\escape")):
                archive = root / f"bad{idx}.zip"
                # zipfile normaliza las barras inversas al escribir en Windows;
                # introducirlas en ambos encabezados para crear el mismo ZIP en cada SO.
                safe_name = name.replace("\\", "/")
                package(archive, extras=[(safe_name, b"malicious")])
                if safe_name != name:
                    archive.write_bytes(archive.read_bytes().replace(
                        ("TifloLate/" + safe_name).encode(), ("TifloLate/" + name).encode()))
                with self.subTest(name=name), self.assertRaises(UpdateError):
                    extract_package(archive, root / f"out{idx}", "v0.2.0")
            self.assertFalse((root / "outside").exists())

    def test_extract_rejects_wrong_version_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package(root / "mismatch.zip", "0.1.0")
            with self.assertRaises(UpdateError):
                extract_package(root / "mismatch.zip", root / "out1", "v0.2.0")
            archive = root / "linked.zip"
            package(archive)
            with zipfile.ZipFile(archive, "a") as z:
                info = zipfile.ZipInfo("TifloLate/link")
                info.create_system = 3
                info.external_attr = 0o120777 << 16
                z.writestr(info, "/etc/passwd")
            with self.assertRaises(UpdateError):
                extract_package(archive, root / "out2", "v0.2.0")

    def test_preferences_default_and_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config" / "updates.json"
            self.assertEqual(load_preferences(path), Preferences())
            save_preferences(Preferences(False, True), path)
            self.assertEqual(load_preferences(path), Preferences(False, True))
            path.write_text('{"automatic":"false","betas":true}')
            self.assertEqual(load_preferences(path), Preferences())

    def test_prepared_update_preserves_original_and_failed_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = install_at(root / "TifloLate", VERSION)
            archive = root / "package.zip"
            package(archive)
            release = select_release([release_data()])
            def download(_, target):
                target.write_bytes(archive.read_bytes())
            with patch("updates.download_release", side_effect=download):
                work = prepare_update(release, old)
            self.assertTrue(validate_install(old, VERSION))
            self.assertTrue(validate_install(work / "package" / "TifloLate", "0.2.0"))
            self.assertTrue((work / HELPER_EXE).exists())
            before = set(root.iterdir())
            with patch("updates.download_release", side_effect=UpdateError("bad")):
                with self.assertRaises(UpdateError):
                    prepare_update(release, old)
            self.assertEqual(set(root.iterdir()), before)

    def test_swap_keeps_original_and_restarts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            install = install_at(root / "TifloLate", "0.1.0")
            stage = install_at(root / "stage", "0.2.0")
            (install / "user-file.txt").write_text("preserve")
            start = Mock()
            backup = replace_install(install, stage, "0.1.0", "v0.2.0", start=start)
            self.assertTrue(validate_install(install, "0.2.0"))
            self.assertTrue(validate_install(backup, "0.1.0"))
            self.assertEqual((backup / "user-file.txt").read_text(), "preserve")
            start.assert_called_once_with(install / APP_EXE)

    def test_swap_rolls_back_if_restart_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            install = install_at(root / "TifloLate", "0.1.0")
            stage = install_at(root / "stage", "0.2.0")
            with self.assertRaises(OSError):
                replace_install(install, stage, "0.1.0", "v0.2.0", start=Mock(side_effect=OSError("launch")))
            self.assertTrue(validate_install(install, "0.1.0"))
            self.assertEqual(len(list(root.glob("TifloLate-actualizacion-fallida-*"))), 1)


if __name__ == "__main__":
    unittest.main()
