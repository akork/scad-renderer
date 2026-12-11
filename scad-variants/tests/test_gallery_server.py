from __future__ import annotations

import base64
import http.client
import shutil
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from scadvariants import gallery_server as gs


def _token(folder: Path) -> str:
    return base64.urlsafe_b64encode(str(folder.resolve()).encode()).decode().rstrip("=")


class GalleryServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="scad-gs-"))
        cls.allowed = cls.tmp / "allowed"
        cls.gallery = cls.allowed / "demo_renders"
        cls.outside = cls.tmp / "outside"
        cls.gallery.mkdir(parents=True)
        cls.outside.mkdir()
        (cls.gallery / "index.html").write_text("<html>idx</html>", encoding="utf-8")
        (cls.gallery / "model.stl").write_bytes(bytes(range(256)) * 4000)  # several chunks
        (cls.allowed / "secret.txt").write_text("secret", encoding="utf-8")
        (cls.outside / "other.txt").write_text("other", encoding="utf-8")

        cls.patch = mock.patch.object(gs, "allowed_roots", lambda: [cls.allowed.resolve()])
        cls.patch.start()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), gs.Handler)
        cls.server.daemon_threads = True
        cls.server.last_request = 0.0
        cls.port = cls.server.server_port
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.patch.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def get(self, target: str, host: str | None = "") -> tuple[int, bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.putrequest("GET", target, skip_host=True, skip_accept_encoding=True)
        header = f"127.0.0.1:{self.port}" if host == "" else host
        if header:
            conn.putheader("Host", header)
        conn.endheaders()
        response = conn.getresponse()
        body = response.read()
        conn.close()
        return response.status, body

    def test_serves_gallery_files(self) -> None:
        token = _token(self.gallery)
        self.assertEqual(self.get(f"/r/{token}/index.html"), (200, b"<html>idx</html>"))
        self.assertEqual(self.get(f"/r/{token}/"), (200, b"<html>idx</html>"))

    def test_large_file_is_sent_complete(self) -> None:
        token = _token(self.gallery)
        status, body = self.get(f"/r/{token}/model.stl?name=model.stl")
        self.assertEqual(status, 200)
        self.assertEqual(body, bytes(range(256)) * 4000)

    def test_rejects_foreign_host_header(self) -> None:
        # DNS rebinding: the request reaches 127.0.0.1 but names another host.
        token = _token(self.gallery)
        for host in ("evil.example", f"evil.example:{self.port}", None):
            with self.subTest(host=host):
                self.assertEqual(self.get(f"/r/{token}/index.html", host=host)[0], 403)
                self.assertEqual(self.get("/health", host=host)[0], 403)

    def test_accepts_localhost_host_header(self) -> None:
        self.assertEqual(self.get("/health", host=f"localhost:{self.port}")[0], 200)

    def test_path_traversal_is_refused(self) -> None:
        token = _token(self.gallery)
        for rel in ("../secret.txt", "%2e%2e/secret.txt", "..%2fsecret.txt"):
            with self.subTest(rel=rel):
                self.assertEqual(self.get(f"/r/{token}/{rel}")[0], 404)

    def test_folder_outside_allowed_roots_is_forbidden(self) -> None:
        token = _token(self.outside)
        self.assertEqual(self.get(f"/r/{token}/other.txt")[0], 403)
        self.assertEqual(self.get(f"/source?folder={token}")[0], 403)

    def test_garbage_token_is_a_bad_request(self) -> None:
        self.assertEqual(self.get("/r/!!!/index.html")[0], 400)
        self.assertEqual(self.get("/viewer-data?folder=!!!")[0], 400)

    def test_folder_token_round_trip_is_strict(self) -> None:
        self.assertEqual(gs.decode_folder(gs.encode_folder(self.gallery)), self.gallery.resolve())
        for bad in ("", "!!!", "@@@@"):
            with self.subTest(token=bad), self.assertRaises(ValueError):
                gs.decode_folder(bad)


if __name__ == "__main__":
    unittest.main()
