"""STL measurements: bounding box, volume, surface area and a plastic mass estimate.

Pure Python (``struct`` only), so it also works inside the frozen EXE without
numpy.  Units are whatever the model uses; OpenSCAD models are millimetres, and
every text helper below says "мм".

The mass figures are an *estimate*:

* ``mass_g`` — the model as a solid block of material (100 % infill);
* ``print_mass_g`` — a first-order guess for a typical print: outer walls of
  ``wall_mm`` thickness over the whole surface plus ``infill`` of the rest.

A mesh that is not watertight has no meaningful volume; ``StlInfo.closed`` is
``False`` for such files (``None`` when the check was skipped because the mesh
is too large) and callers should say so instead of showing exact numbers.
"""

from __future__ import annotations

import math
import os
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

DENSITY_PLA = 1.24  # g/cm³
DEFAULT_INFILL = 0.20
DEFAULT_WALL_MM = 1.2
MAX_BYTES = 120 * 1024 * 1024  # larger meshes are skipped: pure Python is slow
CLOSED_CHECK_LIMIT = 300_000  # triangles; the edge check needs a dict of edges
_RECORD = struct.Struct("<12fH")
_CHUNK_TRIANGLES = 20_000

Vertex = tuple[float, float, float]
Triangle = tuple[Vertex, Vertex, Vertex]


@dataclass(frozen=True)
class StlInfo:
    triangles: int
    minimum: Vertex
    maximum: Vertex
    volume: float  # always >= 0
    area: float
    closed: bool | None
    ascii: bool

    @property
    def dims(self) -> Vertex:
        return (
            self.maximum[0] - self.minimum[0],
            self.maximum[1] - self.minimum[1],
            self.maximum[2] - self.minimum[2],
        )


# -- reading ---------------------------------------------------------------


def _binary_triangles(handle, count: int) -> Iterator[Triangle]:
    remaining = count
    while remaining > 0:
        take = min(remaining, _CHUNK_TRIANGLES)
        chunk = handle.read(take * _RECORD.size)
        if len(chunk) != take * _RECORD.size:
            raise ValueError("truncated binary STL")
        for rec in _RECORD.iter_unpack(chunk):
            yield (rec[3:6], rec[6:9], rec[9:12])
        remaining -= take


def _ascii_triangles(path: Path) -> Iterator[Triangle]:
    pending: list[Vertex] = []
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            parts = line.split()
            if len(parts) == 4 and parts[0].lower() == "vertex":
                try:
                    pending.append((float(parts[1]), float(parts[2]), float(parts[3])))
                except ValueError as exc:
                    raise ValueError("bad vertex in ASCII STL") from exc
                if len(pending) == 3:
                    yield (pending[0], pending[1], pending[2])
                    pending = []
    if pending:
        raise ValueError("truncated ASCII STL")


def _is_binary(path: Path, size: int) -> tuple[bool, int]:
    """Return (is_binary, triangle_count) using the exact size formula."""
    with path.open("rb") as handle:
        head = handle.read(84)
    if len(head) >= 84:
        count = struct.unpack("<I", head[80:84])[0]
        if size == 84 + 50 * count:
            return True, count
        # Some exporters pad the file; trust the count if it fits and the
        # header does not look like ASCII STL.
        if size > 84 + 50 * count and not head.lstrip().lower().startswith(b"solid"):
            return True, count
    return False, 0


# -- measuring -------------------------------------------------------------


def _measure(triangles: Iterator[Triangle], check_closed: bool) -> tuple[int, Vertex, Vertex, float, float, bool | None]:
    count = 0
    lo = [math.inf, math.inf, math.inf]
    hi = [-math.inf, -math.inf, -math.inf]
    volume6 = 0.0
    area2 = 0.0
    edges: dict[tuple[Vertex, Vertex], int] | None = {} if check_closed else None
    for a, b, c in triangles:
        count += 1
        for v in (a, b, c):
            if v[0] < lo[0]:
                lo[0] = v[0]
            if v[1] < lo[1]:
                lo[1] = v[1]
            if v[2] < lo[2]:
                lo[2] = v[2]
            if v[0] > hi[0]:
                hi[0] = v[0]
            if v[1] > hi[1]:
                hi[1] = v[1]
            if v[2] > hi[2]:
                hi[2] = v[2]
        # Signed volume of the tetrahedron (origin, a, b, c) times six.
        volume6 += (
            a[0] * (b[1] * c[2] - b[2] * c[1])
            - a[1] * (b[0] * c[2] - b[2] * c[0])
            + a[2] * (b[0] * c[1] - b[1] * c[0])
        )
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        cx = uy * vz - uz * vy
        cy = uz * vx - ux * vz
        cz = ux * vy - uy * vx
        area2 += math.sqrt(cx * cx + cy * cy + cz * cz)
        if edges is not None:
            keys = [tuple(round(x, 5) for x in v) for v in (a, b, c)]
            for p, q in ((0, 1), (1, 2), (2, 0)):
                edge = (keys[p], keys[q]) if keys[p] <= keys[q] else (keys[q], keys[p])
                edges[edge] = edges.get(edge, 0) + 1
    closed: bool | None = None
    if edges is not None:
        closed = all(n == 2 for n in edges.values())
    return count, (lo[0], lo[1], lo[2]), (hi[0], hi[1], hi[2]), abs(volume6) / 6.0, area2 / 2.0, closed


def measure(path: str | Path) -> StlInfo | None:
    """Measure one STL file; ``None`` if it is unreadable, empty or too large."""
    path = Path(path)
    try:
        size = path.stat().st_size
        if size < 84 or size > MAX_BYTES:
            return None
        is_binary, count = _is_binary(path, size)
        if is_binary:
            if count == 0:
                return None
            with path.open("rb") as handle:
                handle.seek(84)
                result = _measure(_binary_triangles(handle, count), count <= CLOSED_CHECK_LIMIT)
        else:
            # ASCII STL has no triangle count up front; bound the check by size.
            result = _measure(_ascii_triangles(path), size <= 40 * 1024 * 1024)
        total, lo, hi, volume, area, closed = result
        if total == 0:
            return None
        return StlInfo(total, lo, hi, volume, area, closed, not is_binary)
    except (OSError, ValueError, struct.error):
        return None


def signature(path: str | Path) -> str:
    """Cheap cache key that changes whenever the file does."""
    stat = os.stat(path)
    return f"{stat.st_size}:{stat.st_mtime_ns}"


# -- mass ------------------------------------------------------------------


def mass_g(volume_mm3: float, density: float = DENSITY_PLA) -> float:
    """Mass of a solid block of the given volume, grams."""
    return max(0.0, volume_mm3) / 1000.0 * density


def print_mass_g(
    volume_mm3: float,
    area_mm2: float,
    density: float = DENSITY_PLA,
    infill: float = DEFAULT_INFILL,
    wall_mm: float = DEFAULT_WALL_MM,
) -> float:
    """First-order mass of a printed part: solid walls plus partial infill."""
    volume = max(0.0, volume_mm3)
    shell = min(volume, max(0.0, area_mm2) * wall_mm)
    infill = min(1.0, max(0.0, infill))
    return (shell + infill * (volume - shell)) / 1000.0 * density


# -- text ------------------------------------------------------------------


def format_number(value: float, digits: int = 1) -> str:
    text = f"{value:.{digits}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


def format_dims(dims: Vertex | list[float]) -> str:
    return " × ".join(format_number(float(d), 1) for d in dims) + " мм"


def format_volume(volume_mm3: float) -> str:
    if volume_mm3 < 1000:
        return f"{format_number(volume_mm3, 0)} мм³"
    return f"{format_number(volume_mm3 / 1000.0, 1 if volume_mm3 < 100_000 else 0)} см³"


def format_mass(grams: float) -> str:
    if grams >= 1000:
        return f"{format_number(grams / 1000.0, 2)} кг"
    if grams >= 100:
        return f"{format_number(grams, 0)} г"
    return f"{format_number(grams, 1)} г"


def to_manifest(info: StlInfo) -> dict[str, object]:
    """Fields stored on a manifest variant entry."""
    return {
        "dims_mm": [round(d, 3) for d in info.dims],
        "volume_mm3": round(info.volume, 3),
        "area_mm2": round(info.area, 3),
        "closed": info.closed,
    }


def chips(entry: dict) -> list[str]:
    """Human-readable lines for a manifest entry (empty if it has no sizes)."""
    dims = entry.get("dims_mm")
    volume = entry.get("volume_mm3")
    if not (isinstance(dims, (list, tuple)) and len(dims) == 3):
        return []
    try:
        result = [format_dims([float(d) for d in dims])]
        if isinstance(volume, (int, float)) and volume > 0:
            area = entry.get("area_mm2")
            if entry.get("closed") is False:
                result.append("сетка не замкнута — объём приблизительный")
            result.append("объём " + format_volume(float(volume)))
            result.append("PLA сплошной ≈ " + format_mass(mass_g(float(volume))))
            if isinstance(area, (int, float)) and area > 0:
                result.append(
                    f"≈ {format_mass(print_mass_g(float(volume), float(area)))} "
                    f"при {int(DEFAULT_INFILL * 100)} % заполнения"
                )
        return result
    except (TypeError, ValueError):
        return []


def main(argv: list[str] | None = None) -> int:
    import sys

    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print("usage: stl-info FILE.stl [FILE.stl ...]", file=sys.stderr)
        return 2
    status = 0
    for name in args:
        info = measure(name)
        if info is None:
            print(f"{name}: не удалось измерить", file=sys.stderr)
            status = 1
            continue
        print(name)
        for line in chips(to_manifest(info)):
            print("  " + line)
        print(f"  треугольников: {info.triangles}")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
