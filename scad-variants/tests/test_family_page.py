from __future__ import annotations

import base64
import http.client
import json
import re
import shutil
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from scadvariants import family_page
from scadvariants import gallery_server as gs


def token_for(folder: Path) -> str:
    return base64.urlsafe_b64encode(str(folder.resolve()).encode()).decode().rstrip("=")


def make_render(folder: Path, stem: str, *, dims=None, status="ok") -> None:
    render = folder / f"{stem}_renders"
    render.mkdir()
    (render / "contact.png").write_bytes(b"png")
    (render / "index.html").write_text("<html></html>", encoding="utf-8")
    variant = {"id": "default", "label": "default", "stl": "m.stl", "status": status}
    if dims:
        variant.update({"dims_mm": dims, "volume_mm3": dims[0] * dims[1] * dims[2], "area_mm2": 100.0, "closed": True})
    (render / "manifest.json").write_text(
        json.dumps({"status": status, "variants": [variant, {"id": "alias", "alias_of": "default"}]}),
        encoding="utf-8",
    )


def payload_of(page: str) -> dict:
    match = re.search(r'<script type="application/json" id="family-data">(.*?)</script>', page, re.S)
    assert match, "family-data block is missing"
    return json.loads(match.group(1))


class RenderPageTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_lists_versions_newest_first(self) -> None:
        for name in ("box_v1.scad", "box_v2.scad", "box_v3.scad", "other.scad"):
            (self.folder / name).write_text("cube(1);", encoding="utf-8")
        make_render(self.folder, "box_v1")
        make_render(self.folder, "box_v3", dims=[20, 30, 5])

        page = family_page.render_page(self.folder, "box", token_for)
        assert page is not None
        data = payload_of(page)
        self.assertEqual([m["label"] for m in data["members"]], ["v3", "v2", "v1"])
        self.assertEqual(data["base"], "box")
        self.assertEqual(data["folder"], token_for(self.folder))
        self.assertEqual(page.count('class="card variant-card family-card'), 3)
        self.assertIn("v3 · последняя", page)
        self.assertIn("3 версии", page)

        latest, middle, oldest = data["members"]
        token = token_for(self.folder / "box_v3_renders")
        self.assertEqual(latest["contact"], f"/r/{token}/contact.png")
        self.assertEqual(latest["gallery"], f"/r/{token}/index.html")
        self.assertEqual(latest["dims"], [20.0, 30.0, 5.0])
        self.assertEqual(latest["variants"], 1)  # aliases are not counted
        self.assertIn("20 × 30 × 5 мм", " ".join(latest["chips"]))
        self.assertEqual(middle["status"], "none")
        self.assertEqual(middle["contact"], "")
        self.assertIsNone(middle["dims"])
        self.assertEqual(oldest["status"], "ok")
        self.assertIn("нет рендера", page)

    def test_unknown_model_gives_none(self) -> None:
        (self.folder / "box_v1.scad").write_text("x", encoding="utf-8")
        self.assertIsNone(family_page.render_page(self.folder, "missing", token_for))

    def test_hostile_names_are_escaped(self) -> None:
        name = "a<i>x_v1.scad"
        try:
            (self.folder / name).write_text("x", encoding="utf-8")
        except OSError:
            self.skipTest("file system refuses '<' in names")
        page = family_page.render_page(self.folder, "a<i>x", token_for)
        assert page is not None
        self.assertNotIn("<i>", page)
        self.assertIn("a&lt;i&gt;x", page)
        self.assertEqual(payload_of(page)["base"], "a<i>x")


class FamilyRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="scad-fam-"))
        cls.allowed = cls.tmp / "allowed"
        cls.outside = cls.tmp / "outside"
        cls.allowed.mkdir()
        cls.outside.mkdir()
        (cls.allowed / "box_v1.scad").write_text("cube(1);\n", encoding="utf-8")
        (cls.allowed / "box_v2.scad").write_text("cube(2);\n", encoding="utf-8")
        (cls.allowed / "readme.txt").write_text("nope", encoding="utf-8")
        (cls.outside / "box_v1.scad").write_text("cube(9);\n", encoding="utf-8")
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

    def get(self, target: str) -> tuple[int, str, bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", target)
        response = conn.getresponse()
        body = response.read()
        conn.close()
        return response.status, response.getheader("Content-Type") or "", body

    def test_family_page_is_served(self) -> None:
        status, ctype, body = self.get(f"/family?folder={token_for(self.allowed)}&base=box")
        self.assertEqual(status, 200)
        self.assertTrue(ctype.startswith("text/html"))
        self.assertIn("box", body.decode("utf-8"))

    def test_family_page_errors(self) -> None:
        good = token_for(self.allowed)
        self.assertEqual(self.get(f"/family?folder={good}&base=nothing")[0], 404)
        self.assertEqual(self.get(f"/family?folder={good}")[0], 400)
        self.assertEqual(self.get(f"/family?folder={good}&base=a%2Fb")[0], 400)
        self.assertEqual(self.get(f"/family?folder={token_for(self.outside)}&base=box")[0], 403)
        self.assertEqual(self.get("/family?base=box")[0], 400)

    def test_scad_text_route(self) -> None:
        token = token_for(self.allowed)
        status, ctype, body = self.get(f"/scad?folder={token}&name=box_v2.scad")
        self.assertEqual((status, body), (200, b"cube(2);\n"))
        self.assertTrue(ctype.startswith("text/plain"))

    def test_scad_text_route_refuses_everything_else(self) -> None:
        token = token_for(self.allowed)
        for name in ("readme.txt", "..%2Foutside%2Fbox_v1.scad", "..", "", "nope.scad", "sub%2Fbox_v1.scad"):
            with self.subTest(name=name):
                self.assertIn(self.get(f"/scad?folder={token}&name={name}")[0], (400, 404))
        self.assertEqual(self.get(f"/scad?folder={token_for(self.outside)}&name=box_v1.scad")[0], 403)

    def test_scad_text_size_limit(self) -> None:
        big = self.allowed / "big_v1.scad"
        big.write_bytes(b"x" * 100)
        with mock.patch.object(gs, "MAX_SCAD_BYTES", 10):
            self.assertEqual(self.get(f"/scad?folder={token_for(self.allowed)}&name=big_v1.scad")[0], 413)


class DiffScriptTests(unittest.TestCase):
    """The comparison script is plain JS; check its diff against node if present."""

    def test_diff_lines_with_node(self) -> None:
        import shutil as _shutil
        import subprocess

        node = _shutil.which("node")
        if node is None:
            self.skipTest("node is not installed")
        js = family_page._JS
        start = js.index("  function diffLines")
        end = js.index("  function sourceUrl")
        script = (
            js[start:end]
            + """
const eq = (x, y) => JSON.stringify(x) === JSON.stringify(y);
const rows = diffLines(["a", "b", "c", "d"], ["a", "x", "c", "d", "e"]);
if (!eq(rows, [[" ", "a"], ["-", "b"], ["+", "x"], [" ", "c"], [" ", "d"], ["+", "e"]])) { console.log("BAD " + JSON.stringify(rows)); process.exit(1); }
if (!eq(diffLines(["same"], ["same"]), [[" ", "same"]])) { console.log("BAD same"); process.exit(1); }
const big = Array.from({length: 3000}, (_, i) => "l" + i), other = Array.from({length: 3000}, (_, i) => "m" + i);
if (diffLines(big, other) !== null) { console.log("BAD limit"); process.exit(1); }
const many = Array.from({length: 40}, (_, i) => "k" + i);
const changed = many.slice(); changed[20] = "CHANGED";
const shown = visibleRows(diffLines(many, changed));
if (shown.length !== 8 + 2 || shown[0][0] !== "~" || shown[shown.length - 1][0] !== "~") { console.log("BAD context " + JSON.stringify(shown)); process.exit(1); }
console.log("OK");
"""
        )
        # visibleRows is defined right after diffLines, inside the same slice.
        result = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.stdout.strip(), "OK", result.stdout + result.stderr)

    def test_whole_script_parses(self) -> None:
        import shutil as _shutil
        import subprocess

        node = _shutil.which("node")
        if node is None:
            self.skipTest("node is not installed")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "family.js"
            path.write_text(family_page._JS, encoding="utf-8")
            result = subprocess.run([node, "--check", str(path)], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
