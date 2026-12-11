from __future__ import annotations

import base64
import contextlib
import http.client
import io
import json
import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from scadvariants import gallery_server as gs
from scadvariants import library, settings, slots


class SettingsTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.settings_file = self.tmp / "state" / "ui-settings.json"
        patches = [
            mock.patch.object(settings, "SETTINGS_PATH", self.settings_file),
            mock.patch.object(settings, "DEFAULT_ROOT", self.tmp / "default-root"),
            mock.patch.dict(os.environ, {}, clear=False),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop(settings.ENV_ROOTS, None)
        self.addCleanup(self._tmp.cleanup)

    def folder(self, name: str) -> Path:
        path = self.tmp / name
        path.mkdir(parents=True, exist_ok=True)
        return path


class WatchRootsTests(SettingsTestCase):
    def test_default_when_nothing_is_configured(self) -> None:
        self.assertEqual(settings.watch_roots(), [(self.tmp / "default-root").resolve()])

    def test_configured_roots_are_normalised_and_deduplicated(self) -> None:
        a, b = self.folder("a"), self.folder("b")
        settings.update_settings(watch_roots=[str(a), str(b), str(a), "", "   "])
        self.assertEqual(settings.watch_roots(), [a, b])

    def test_broken_settings_fall_back_to_default(self) -> None:
        self.settings_file.parent.mkdir(parents=True)
        self.settings_file.write_text("{not json", encoding="utf-8")
        self.assertEqual(settings.watch_roots(), [(self.tmp / "default-root").resolve()])
        self.settings_file.write_text(json.dumps({"watch_roots": "oops"}), encoding="utf-8")
        self.assertEqual(settings.watch_roots(), [(self.tmp / "default-root").resolve()])

    def test_environment_overrides_the_file(self) -> None:
        a, b = self.folder("a"), self.folder("b")
        settings.update_settings(watch_roots=[str(a)])
        with mock.patch.dict(os.environ, {settings.ENV_ROOTS: os.pathsep.join([str(b)])}):
            self.assertEqual(settings.watch_roots(), [b])

    def test_add_keeps_the_default_and_is_idempotent(self) -> None:
        new = self.folder("projects")
        self.assertEqual(settings.add_root(new), new)
        settings.add_root(new)
        self.assertEqual(settings.watch_roots(), [(self.tmp / "default-root").resolve(), new])

    def test_add_rejects_bad_folders(self) -> None:
        with self.assertRaises(ValueError):
            settings.add_root(self.tmp / "missing")
        with self.assertRaises(ValueError):
            settings.add_root("")
        with self.assertRaises(ValueError):
            settings.add_root(Path(self.tmp.anchor))
        with self.assertRaises(ValueError):
            settings.add_root(Path.home())

    def test_remove_never_leaves_the_list_empty(self) -> None:
        a = self.folder("a")
        settings.add_root(a)
        default = (self.tmp / "default-root").resolve()
        self.assertTrue(settings.remove_root(default))
        self.assertEqual(settings.watch_roots(), [a])
        self.assertFalse(settings.remove_root(a))  # the last one stays
        self.assertFalse(settings.remove_root(self.tmp / "unknown"))
        self.assertEqual(settings.watch_roots(), [a])

    def test_other_settings_survive_updates(self) -> None:
        settings.update_settings(auto_open_results=False, slots_root="X")
        settings.add_root(self.folder("a"))
        data = settings.read_settings()
        self.assertIs(data["auto_open_results"], False)
        self.assertEqual(data["slots_root"], "X")
        settings.update_settings(slots_root=None)
        self.assertNotIn("slots_root", settings.read_settings())

    def test_cli(self) -> None:
        a = self.folder("cli")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(settings.roots_main(["add", str(a)]), 0)
            self.assertEqual(settings.roots_main(["list"]), 0)
            self.assertEqual(settings.roots_main(["remove", str(a)]), 0)
            self.assertEqual(settings.roots_main(["remove", str(a)]), 1)
            self.assertEqual(settings.roots_main(["add", str(self.tmp / "nope")]), 1)
            self.assertEqual(settings.roots_main(["bogus"]), 2)
        self.assertIn(str(a), out.getvalue())


class AllowedRootsTests(SettingsTestCase):
    def test_watched_folders_are_allowed_everywhere(self) -> None:
        extra = self.folder("extra")
        outside = self.folder("outside")
        file_in = extra / "m.stl"
        file_in.write_bytes(b"x")
        (outside / "m.stl").write_bytes(b"x")
        settings.add_root(extra)
        self.assertTrue(settings.is_allowed(file_in))
        self.assertTrue(slots.allowed_path(file_in))
        self.assertFalse(settings.is_allowed(outside / "m.stl"))
        self.assertFalse(slots.allowed_path(outside / "m.stl"))
        self.assertIn(extra, gs.allowed_roots())

    def test_removed_folder_is_no_longer_allowed(self) -> None:
        extra = self.folder("extra")
        settings.add_root(extra)
        settings.remove_root(extra)
        self.assertFalse(settings.is_allowed(extra / "m.stl"))

    def test_server_serves_a_watched_folder(self) -> None:
        extra = self.folder("served")
        (extra / "index.html").write_text("<html>hi</html>", encoding="utf-8")
        token = base64.urlsafe_b64encode(str(extra).encode()).decode().rstrip("=")
        server = ThreadingHTTPServer(("127.0.0.1", 0), gs.Handler)
        server.daemon_threads = True
        server.last_request = 0.0
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def fetch() -> int:
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
            conn.request("GET", f"/r/{token}/index.html")
            status = conn.getresponse().status
            conn.close()
            return status

        self.assertEqual(fetch(), 403)  # not watched yet
        settings.add_root(extra)
        self.assertEqual(fetch(), 200)  # picked up without a restart
        settings.remove_root(extra)
        self.assertEqual(fetch(), 403)


class LibraryMultiRootTests(SettingsTestCase):
    def scan(self, roots) -> dict:
        index = self.tmp / "index.json"
        with mock.patch.object(library, "INDEX_PATH", index), mock.patch.object(library, "stl_preview", lambda p: None):
            return library.scan(roots)

    def test_scan_merges_folders_and_tags_entries_with_their_root(self) -> None:
        a, b = self.folder("a"), self.folder("b")
        (a / "one.scad").write_text("cube(1);", encoding="utf-8")
        (b / "two_v1.scad").write_text("cube(2);", encoding="utf-8")
        (b / "loose.stl").write_bytes(b"")
        data = self.scan([a, b, a])  # duplicates collapse
        self.assertEqual(data["roots"], [str(a), str(b)])
        self.assertEqual(data["root"], str(a))
        roots_by_name = {item["name"]: item["root"] for item in data["scad"] + data["stl"]}
        self.assertEqual(roots_by_name, {"one.scad": str(a), "two_v1.scad": str(b), "loose.stl": str(b)})
        self.assertEqual(json.loads((self.tmp / "index.json").read_text(encoding="utf-8"))["roots"], [str(a), str(b)])

    def test_same_name_in_two_folders_stays_separate(self) -> None:
        a, b = self.folder("a"), self.folder("b")
        (a / "x_v1.scad").write_text("1", encoding="utf-8")
        (b / "x_v1.scad").write_text("2", encoding="utf-8")
        data = self.scan([a, b])
        self.assertEqual(len(data["scad"]), 2)
        self.assertEqual(len({item["family"] for item in data["scad"]}), 2)

    def test_missing_folder_is_skipped(self) -> None:
        a = self.folder("a")
        (a / "one.scad").write_text("cube(1);", encoding="utf-8")
        data = self.scan([a, self.tmp / "gone"])
        self.assertEqual([item["name"] for item in data["scad"]], ["one.scad"])

    def test_single_path_still_works(self) -> None:
        a = self.folder("a")
        (a / "one.scad").write_text("cube(1);", encoding="utf-8")
        self.assertEqual(self.scan(a)["roots"], [str(a)])
        self.assertEqual(self.scan(str(a))["roots"], [str(a)])

    def test_main_collects_repeated_root_options(self) -> None:
        calls = []
        with mock.patch.object(library, "watch", lambda roots, once=False: calls.append((roots, once)) or 0):
            library.main(["--root", "/x", "--root", "/y", "--once"])
            library.main([])
        self.assertEqual(calls, [([Path("/x"), Path("/y")], True), (None, False)])


if __name__ == "__main__":
    unittest.main()
