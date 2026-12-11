from __future__ import annotations

import contextlib
import importlib.util
import io
import struct
import tempfile
import unittest
from pathlib import Path

PACKAGING = Path(__file__).resolve().parents[2] / "packaging" / "scad_renderer.py"


def load_dispatcher():
    spec = importlib.util.spec_from_file_location("scad_renderer_under_test", PACKAGING)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def tetra_stl(path: Path) -> None:
    o, x, y, z = (0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)
    faces = [(o, y, x), (o, x, z), (o, z, y), (x, y, z)]
    body = bytearray(b"t".ljust(80, b" ")) + struct.pack("<I", len(faces))
    for a, b, c in faces:
        body += struct.pack("<12fH", 0, 0, 0, *a, *b, *c, 0)
    path.write_bytes(bytes(body))


class DispatcherTests(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = load_dispatcher()

    def run_main(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.mod.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_no_arguments_and_unknown_mode_print_usage(self) -> None:
        for args in ((), ("no-such-mode",)):
            code, _, err = self.run_main(*args)
            self.assertEqual(code, 2)
            self.assertIn("usage: SCADRenderer.exe", err)

    def test_usage_lists_every_mode_that_is_dispatched(self) -> None:
        _, _, err = self.run_main()
        for mode in ("stl-info", "family", "roots", "cleanup"):
            self.assertIn(mode, err)

    def test_stl_info_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stl = Path(tmp) / "tetra.stl"
            tetra_stl(stl)
            code, out, _ = self.run_main("stl-info", str(stl))
        self.assertEqual(code, 0)
        self.assertIn("1 × 1 × 1 мм", out)
        self.assertIn("треугольников: 4", out)

    def test_roots_mode_lists_and_validates(self) -> None:
        code, out, _ = self.run_main("roots")
        self.assertEqual(code, 0)
        self.assertTrue(out.strip())
        code, _, err = self.run_main("roots", "add", str(Path(tempfile.gettempdir()) / "no-such-folder-xyz"))
        self.assertEqual(code, 1)
        self.assertIn("не папка", err)

    def test_stl_info_reports_unreadable_file(self) -> None:
        code, _, err = self.run_main("stl-info", str(Path(tempfile.gettempdir()) / "no-such-file.stl"))
        self.assertEqual(code, 1)
        self.assertIn("не удалось измерить", err)


if __name__ == "__main__":
    unittest.main()
