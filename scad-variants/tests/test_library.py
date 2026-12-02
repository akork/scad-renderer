from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scadvariants import library


class LibraryScanTests(unittest.TestCase):
    def test_root_stl_only_and_parent_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "part.scad").write_text("cube(1);", encoding="utf-8")
            (root / "part.stl").write_text("", encoding="utf-8")
            (root / "loose.stl").write_text("", encoding="utf-8")
            (root / "part_renders").mkdir()
            (root / "part_renders" / "variant.stl").write_text("", encoding="utf-8")

            old_index = library.INDEX_PATH
            old_preview = library.stl_preview
            try:
                library.INDEX_PATH = root / "index.json"
                library.stl_preview = lambda path: None
                data = library.scan(root)
            finally:
                library.INDEX_PATH = old_index
                library.stl_preview = old_preview

            self.assertEqual([item["name"] for item in data["scad"]], ["part.scad"])
            self.assertEqual([item["name"] for item in data["stl"]], ["loose.stl"])
            self.assertEqual(data["stl"][0]["status"], "pending")


if __name__ == "__main__":
    unittest.main()
