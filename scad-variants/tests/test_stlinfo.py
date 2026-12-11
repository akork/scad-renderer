from __future__ import annotations

import math
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scadvariants import stlinfo, watch
from scadvariants.gallery import write_source_page


def cube_triangles(sx: float, sy: float, sz: float, ox: float = 0.0, oy: float = 0.0, oz: float = 0.0):
    """Twelve outward-facing triangles of an axis-aligned box."""
    x0, x1, y0, y1, z0, z1 = ox, ox + sx, oy, oy + sy, oz, oz + sz
    p = {
        "000": (x0, y0, z0), "100": (x1, y0, z0), "110": (x1, y1, z0), "010": (x0, y1, z0),
        "001": (x0, y0, z1), "101": (x1, y0, z1), "111": (x1, y1, z1), "011": (x0, y1, z1),
    }
    quads = [
        ("000", "010", "110", "100"),  # bottom
        ("001", "101", "111", "011"),  # top
        ("000", "100", "101", "001"),  # front
        ("010", "011", "111", "110"),  # back
        ("000", "001", "011", "010"),  # left
        ("100", "110", "111", "101"),  # right
    ]
    triangles = []
    for a, b, c, d in quads:
        triangles.append((p[a], p[b], p[c]))
        triangles.append((p[a], p[c], p[d]))
    return triangles


def write_binary(path: Path, triangles, pad: int = 0) -> None:
    body = bytearray(b"binary stl".ljust(80, b" "))
    body += struct.pack("<I", len(triangles))
    for a, b, c in triangles:
        body += struct.pack("<12fH", 0, 0, 0, *a, *b, *c, 0)
    body += b"\0" * pad
    path.write_bytes(bytes(body))


def write_ascii(path: Path, triangles) -> None:
    lines = ["solid test"]
    for a, b, c in triangles:
        lines.append("facet normal 0 0 0")
        lines.append(" outer loop")
        for v in (a, b, c):
            lines.append("  vertex %r %r %r" % v)
        lines.append(" endloop")
        lines.append("endfacet")
    lines.append("endsolid test")
    path.write_text("\n".join(lines) + "\n", encoding="ascii")


class MeasureTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_binary_box(self) -> None:
        path = self.dir / "box.stl"
        write_binary(path, cube_triangles(10, 20, 30))
        info = stlinfo.measure(path)
        assert info is not None
        self.assertEqual(info.triangles, 12)
        self.assertEqual(info.dims, (10.0, 20.0, 30.0))
        self.assertAlmostEqual(info.volume, 6000.0, places=6)
        self.assertAlmostEqual(info.area, 2 * (200 + 300 + 600), places=6)
        self.assertIs(info.closed, True)
        self.assertFalse(info.ascii)

    def test_ascii_matches_binary(self) -> None:
        triangles = cube_triangles(10, 20, 30, 5, -7, 2)
        write_binary(self.dir / "b.stl", triangles)
        write_ascii(self.dir / "a.stl", triangles)
        binary = stlinfo.measure(self.dir / "b.stl")
        text = stlinfo.measure(self.dir / "a.stl")
        assert binary is not None and text is not None
        self.assertTrue(text.ascii)
        self.assertEqual(binary.dims, text.dims)
        self.assertAlmostEqual(binary.volume, text.volume, places=6)
        self.assertAlmostEqual(binary.volume, 6000.0, places=6)  # translation does not matter
        self.assertEqual(binary.minimum, (5.0, -7.0, 2.0))

    def test_winding_order_does_not_change_volume(self) -> None:
        flipped = [(a, c, b) for a, b, c in cube_triangles(2, 3, 4)]
        write_binary(self.dir / "flip.stl", flipped)
        info = stlinfo.measure(self.dir / "flip.stl")
        assert info is not None
        self.assertAlmostEqual(info.volume, 24.0, places=6)
        self.assertIs(info.closed, True)

    def test_tetrahedron(self) -> None:
        o, x, y, z = (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
        write_binary(self.dir / "t.stl", [(o, y, x), (o, x, z), (o, z, y), (x, y, z)])
        info = stlinfo.measure(self.dir / "t.stl")
        assert info is not None
        self.assertAlmostEqual(info.volume, 1 / 6, places=6)
        self.assertAlmostEqual(info.area, 1.5 + math.sqrt(3) / 2, places=6)

    def test_open_mesh_is_reported(self) -> None:
        triangles = cube_triangles(5, 5, 5)[2:]  # bottom face removed
        write_binary(self.dir / "open.stl", triangles)
        info = stlinfo.measure(self.dir / "open.stl")
        assert info is not None
        self.assertIs(info.closed, False)
        self.assertIn("не замкнута", " ".join(stlinfo.chips(stlinfo.to_manifest(info))))

    def test_padded_binary_file_is_accepted(self) -> None:
        write_binary(self.dir / "pad.stl", cube_triangles(1, 1, 1), pad=7)
        info = stlinfo.measure(self.dir / "pad.stl")
        assert info is not None
        self.assertAlmostEqual(info.volume, 1.0, places=6)

    def test_unreadable_inputs_return_none(self) -> None:
        self.assertIsNone(stlinfo.measure(self.dir / "missing.stl"))
        (self.dir / "garbage.stl").write_bytes(b"not an stl at all" * 20)
        self.assertIsNone(stlinfo.measure(self.dir / "garbage.stl"))
        (self.dir / "empty.stl").write_bytes(b"")
        self.assertIsNone(stlinfo.measure(self.dir / "empty.stl"))
        write_binary(self.dir / "zero.stl", [])
        self.assertIsNone(stlinfo.measure(self.dir / "zero.stl"))
        truncated = self.dir / "trunc.stl"
        write_binary(truncated, cube_triangles(1, 1, 1))
        truncated.write_bytes(truncated.read_bytes()[:-30])
        self.assertIsNone(stlinfo.measure(truncated))

    def test_size_limit(self) -> None:
        write_binary(self.dir / "big.stl", cube_triangles(1, 1, 1))
        old = stlinfo.MAX_BYTES
        try:
            stlinfo.MAX_BYTES = 100
            self.assertIsNone(stlinfo.measure(self.dir / "big.stl"))
        finally:
            stlinfo.MAX_BYTES = old

    def test_signature_changes_with_content(self) -> None:
        path = self.dir / "s.stl"
        write_binary(path, cube_triangles(1, 1, 1))
        first = stlinfo.signature(path)
        write_binary(path, cube_triangles(2, 2, 2))
        # Force a distinct mtime: the signature is size+mtime based and some
        # filesystems coalesce two writes made in the same clock tick.
        stat = path.stat()
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
        self.assertNotEqual(first, stlinfo.signature(path))


class MassAndTextTests(unittest.TestCase):
    def test_solid_mass_uses_density(self) -> None:
        self.assertAlmostEqual(stlinfo.mass_g(8000), 9.92, places=6)
        self.assertEqual(stlinfo.mass_g(-5), 0.0)

    def test_small_part_is_all_shell(self) -> None:
        # 5 mm cube: a 1.2 mm shell over 150 mm² (180 mm³) exceeds the 125 mm³
        # volume, so the estimate is the solid mass and never more than it.
        self.assertAlmostEqual(stlinfo.print_mass_g(125, 150), stlinfo.mass_g(125), places=6)

    def test_medium_part_is_between_shell_and_solid(self) -> None:
        # 20 mm cube: 2880 mm³ of shell plus 20 % of the remaining 5120.
        expected = (2880 + 0.2 * 5120) / 1000 * 1.24
        self.assertAlmostEqual(stlinfo.print_mass_g(8000, 2400), expected, places=6)

    def test_large_part_uses_infill(self) -> None:
        # 60 mm cube: 25 920 mm³ of shell plus 20 % of the remaining 190 080.
        expected = (25920 + 0.2 * 190080) / 1000 * 1.24
        self.assertAlmostEqual(stlinfo.print_mass_g(216000, 21600), expected, places=6)
        self.assertLess(stlinfo.print_mass_g(216000, 21600), stlinfo.mass_g(216000))

    def test_formatting(self) -> None:
        self.assertEqual(stlinfo.format_dims((20, 30.25, 5)), "20 × 30,2 × 5 мм")
        self.assertEqual(stlinfo.format_volume(850), "850 мм³")
        self.assertEqual(stlinfo.format_volume(1234), "1,2 см³")
        self.assertEqual(stlinfo.format_volume(250000), "250 см³")
        self.assertEqual(stlinfo.format_mass(9.92), "9,9 г")
        self.assertEqual(stlinfo.format_mass(150), "150 г")
        self.assertEqual(stlinfo.format_mass(1500), "1,5 кг")

    def test_chips_need_dimensions(self) -> None:
        self.assertEqual(stlinfo.chips({}), [])
        self.assertEqual(stlinfo.chips({"dims_mm": [1, 2]}), [])
        text = " | ".join(
            stlinfo.chips({"dims_mm": [20, 30, 5], "volume_mm3": 3000.0, "area_mm2": 1700.0, "closed": True})
        )
        self.assertIn("20 × 30 × 5 мм", text)
        self.assertIn("объём 3 см³", text)
        self.assertIn("PLA сплошной", text)
        self.assertIn("20 % заполнения", text)


class PipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_measurements_are_cached_by_file_signature(self) -> None:
        stl = self.dir / "model.stl"
        write_binary(stl, cube_triangles(10, 20, 30))
        entry: dict = {}
        watch._record_measurements(entry, stl)
        self.assertEqual(entry["dims_mm"], [10.0, 20.0, 30.0])
        self.assertAlmostEqual(entry["volume_mm3"], 6000.0, places=3)
        self.assertIs(entry["closed"], True)

        with mock.patch.object(stlinfo, "measure", side_effect=AssertionError("measured twice")):
            watch._record_measurements(entry, stl)  # unchanged file: no new work

        write_binary(stl, cube_triangles(1, 2, 3))
        watch._record_measurements(entry, stl)
        self.assertEqual(entry["dims_mm"], [1.0, 2.0, 3.0])

    def test_unmeasurable_file_drops_stale_numbers(self) -> None:
        stl = self.dir / "model.stl"
        write_binary(stl, cube_triangles(1, 1, 1))
        entry = {"dims_mm": [9, 9, 9], "volume_mm3": 729.0, "area_mm2": 486.0, "closed": True, "stl_sig": "old"}
        with mock.patch.object(stlinfo, "MAX_BYTES", 100):
            watch._record_measurements(entry, stl)
        self.assertNotIn("dims_mm", entry)
        self.assertNotIn("volume_mm3", entry)
        self.assertEqual(entry["stl_sig"], stlinfo.signature(stl))

    def test_gallery_card_shows_sizes(self) -> None:
        for name in ("part.png", "part.stl"):
            (self.dir / name).write_bytes(b"x")
        manifest = {
            "source": {"abs": str(self.dir / "part.scad"), "rel": "part.scad"},
            "switches": [],
            "status": "ok",
            "updated_at": "2026-01-01T00:00:00+00:00",
            "variants": [
                {
                    "id": "default",
                    "label": "default",
                    "values": {},
                    "image": "part.png",
                    "stl": "part.stl",
                    "status": "ok",
                    "dims_mm": [20, 30, 5],
                    "volume_mm3": 3000.0,
                    "area_mm2": 1700.0,
                    "closed": True,
                }
            ],
        }
        with mock.patch.dict(os.environ, {"SCAD_SLOTS_ROOT": str(self.dir / "slots")}):
            write_source_page(self.dir, manifest)
        html = (self.dir / "index.html").read_text(encoding="utf-8")
        self.assertIn("20 × 30 × 5 мм", html)
        self.assertIn("объём 3 см³", html)
        self.assertIn("PLA сплошной", html)


if __name__ == "__main__":
    unittest.main()
