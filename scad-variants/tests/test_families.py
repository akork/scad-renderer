from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from scadvariants import families


class SplitNameTests(unittest.TestCase):
    def test_versions(self) -> None:
        self.assertEqual(families.split_name("holder_v7"), ("holder", 7))
        self.assertEqual(families.split_name("Holder_V12"), ("Holder", 12))
        self.assertEqual(families.split_name("holder"), ("holder", 0))

    def test_only_a_trailing_suffix_counts(self) -> None:
        self.assertEqual(families.split_name("holder_v2_final"), ("holder_v2_final", 0))
        self.assertEqual(families.split_name("holder_v"), ("holder_v", 0))
        self.assertEqual(families.split_name("holder_v2a"), ("holder_v2a", 0))
        self.assertEqual(families.split_name("a_v1_v2"), ("a_v1", 2))

    def test_empty_base_and_huge_numbers_are_not_versions(self) -> None:
        self.assertEqual(families.split_name("_v1"), ("_v1", 0))
        self.assertEqual(families.split_name("x_v0012345678901"), ("x_v0012345678901", 0))

    def test_key_is_case_insensitive(self) -> None:
        self.assertEqual(families.family_key("Holder_v2"), families.family_key("holder"))


class GroupTests(unittest.TestCase):
    def paths(self, folder: str, *names: str) -> list[Path]:
        return [Path(folder) / name for name in names]

    def test_numeric_order_and_badge(self) -> None:
        paths = self.paths("/w", "holder_v1.scad", "holder_v2.scad", "holder_v10.scad", "Holder.scad", "other.scad")
        fams = families.group(paths, mtime=lambda p: 1.0)
        by_base = {f.base.casefold(): f for f in fams}
        holder = by_base["holder"]
        self.assertEqual([m.version for m in holder.members], [10, 2, 1, 0])
        self.assertEqual(holder.latest.path.name, "holder_v10.scad")
        self.assertEqual(holder.badge(), "v10 · ещё 3")
        self.assertEqual(len(holder), 4)
        self.assertEqual([m.version for m in holder.older], [2, 1, 0])
        self.assertEqual(by_base["other"].badge(), "")
        self.assertEqual(len(fams), 2)

    def test_folders_do_not_mix(self) -> None:
        paths = self.paths("/a", "x_v1.scad") + self.paths("/b", "x_v2.scad")
        fams = families.group(paths, mtime=lambda p: 1.0)
        self.assertEqual(len(fams), 2)
        self.assertNotEqual(families.family_id(paths[0]), families.family_id(paths[1]))
        self.assertEqual(
            families.family_id(Path("/a/x_v1.scad")), families.family_id(Path("/a/X_v9.scad"))
        )

    def test_same_number_falls_back_to_newest_file(self) -> None:
        stamps = {Path("/w/n_v2.scad"): 5.0, Path("/w/n_v02.scad"): 9.0}
        fams = families.group(list(stamps), mtime=lambda p: stamps[p])
        self.assertEqual(fams[0].latest.path.name, "n_v02.scad")

    def test_families_are_ordered_by_latest_change(self) -> None:
        stamps = {Path("/w/a_v1.scad"): 1.0, Path("/w/b_v1.scad"): 9.0, Path("/w/b_v2.scad"): 3.0}
        fams = families.group(list(stamps), mtime=lambda p: stamps[p])
        self.assertEqual([f.base for f in fams], ["b", "a"])

    def test_badge_without_number(self) -> None:
        stamps = {Path("/w/a.scad"): 1.0, Path("/w/a_v0.scad"): 2.0}
        fam = families.group(list(stamps), mtime=lambda p: stamps[p])[0]
        self.assertEqual(fam.badge(), "ещё 1")


class DiskTests(unittest.TestCase):
    def test_family_lookup_on_disk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("box_v1.scad", "box_v2.scad", "lid_v1.scad", "notes.txt", "box_v3.stl"):
                (folder / name).write_text("cube(1);", encoding="utf-8")
            (folder / "dir_v1.scad").mkdir()
            fam = families.family_of(folder / "box_v1.scad")
            assert fam is not None
            self.assertEqual([m.path.name for m in fam.members], ["box_v2.scad", "box_v1.scad"])
            again = families.family_by_base(folder, "BOX")
            assert again is not None
            self.assertEqual(len(again), 2)
            self.assertIsNone(families.family_by_base(folder, "missing"))
            self.assertIsNone(families.family_by_base(folder / "no-such-dir", "box"))
            self.assertEqual(
                sorted(p.name for p in families.scad_files(folder)),
                ["box_v1.scad", "box_v2.scad", "lid_v1.scad"],
            )


if __name__ == "__main__":
    unittest.main()
