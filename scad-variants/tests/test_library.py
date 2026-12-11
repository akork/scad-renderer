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

    def test_versions_of_one_model_share_a_family_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("holder_v1.scad", "holder_v2.scad", "Holder.scad", "other.scad"):
                (root / name).write_text("cube(1);", encoding="utf-8")
            old_index = library.INDEX_PATH
            old_preview = library.stl_preview
            try:
                library.INDEX_PATH = root / "index.json"
                library.stl_preview = lambda path: None
                data = library.scan(root)
            finally:
                library.INDEX_PATH = old_index
                library.stl_preview = old_preview

            by_name = {item["name"]: item for item in data["scad"]}
            self.assertEqual(by_name["holder_v1.scad"]["family"], by_name["holder_v2.scad"]["family"])
            self.assertEqual(by_name["holder_v1.scad"]["family"], by_name["Holder.scad"]["family"])
            self.assertNotEqual(by_name["holder_v1.scad"]["family"], by_name["other.scad"]["family"])
            self.assertEqual(
                [by_name[n]["version"] for n in ("holder_v1.scad", "holder_v2.scad", "Holder.scad", "other.scad")],
                [1, 2, 0, 0],
            )


if __name__ == "__main__":
    unittest.main()
