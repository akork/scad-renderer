"""Version families: ``holder_v1.scad``, ``holder_v2.scad`` … are one model.

Every iteration of a model is saved under a new ``_vN`` suffix.  Grouping the
files lets the recent-files list show one row per model (its highest version,
with a badge) and lets the gallery compare two versions side by side.

A family never spans folders, and names are compared case-insensitively
(Windows).  A plain ``holder.scad`` without a suffix joins the family as
version 0, so ``holder.scad`` + ``holder_v2.scad`` is one model with two
versions.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

VERSION_RE = re.compile(r"^(?P<base>.+?)_v(?P<number>\d{1,9})$", re.IGNORECASE)


def split_name(stem: str) -> tuple[str, int]:
    """``('holder', 7)`` for ``holder_v7``; ``('holder', 0)`` for ``holder``."""
    match = VERSION_RE.match(stem)
    if match is None:
        return stem, 0
    return match.group("base"), int(match.group("number"))


def family_key(stem: str) -> str:
    return split_name(stem)[0].casefold()


def family_id(path: Path | str) -> str:
    """Opaque id shared by all versions in one folder (used in index.json)."""
    path = Path(path)
    return f"{os.path.normcase(str(path.parent))}|{family_key(path.stem)}"


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


@dataclass(frozen=True)
class Member:
    path: Path
    version: int
    mtime: float

    @property
    def label(self) -> str:
        return f"v{self.version}" if self.version else "без номера"


@dataclass(frozen=True)
class Family:
    key: str
    members: tuple[Member, ...]  # newest first: highest version, then mtime

    @property
    def latest(self) -> Member:
        return self.members[0]

    @property
    def older(self) -> tuple[Member, ...]:
        return self.members[1:]

    @property
    def base(self) -> str:
        return split_name(self.latest.path.stem)[0]

    def __len__(self) -> int:
        return len(self.members)

    def badge(self) -> str:
        """``v7 · ещё 6`` for a list row; empty for a single file."""
        if len(self.members) < 2:
            return ""
        extra = f"ещё {len(self.members) - 1}"
        return f"{self.latest.label} · {extra}" if self.latest.version else extra


def _sorted_members(members: Iterable[Member]) -> tuple[Member, ...]:
    return tuple(
        sorted(
            members,
            key=lambda m: (-m.version, -m.mtime, m.path.name.casefold()),
        )
    )


def group(
    paths: Iterable[Path],
    mtime: Callable[[Path], float] = _mtime,
) -> list[Family]:
    """Group ``.scad`` paths into families, most recently updated first."""
    buckets: dict[tuple[str, str], list[Member]] = {}
    for path in paths:
        base, version = split_name(path.stem)
        key = (os.path.normcase(str(path.parent)), base.casefold())
        buckets.setdefault(key, []).append(Member(path, version, mtime(path)))
    families = [
        Family(key=key[1], members=_sorted_members(members))
        for key, members in buckets.items()
    ]
    families.sort(key=lambda f: (-f.latest.mtime, f.latest.path.name.casefold()))
    return families


def scad_files(folder: Path) -> list[Path]:
    """The ``.scad`` files that sit directly in ``folder``."""
    try:
        return [
            entry
            for entry in folder.iterdir()
            if entry.suffix.lower() == ".scad" and entry.is_file()
        ]
    except OSError:
        return []


def family_of(path: Path) -> Family | None:
    """The family a file belongs to, found among its siblings."""
    key = family_key(path.stem)
    members = [p for p in scad_files(path.parent) if family_key(p.stem) == key]
    families = group(members)
    return families[0] if families else None


def family_by_base(folder: Path, base: str) -> Family | None:
    """Look a family up by its base name (the page URL carries only that)."""
    key = base.casefold()
    members = [p for p in scad_files(folder) if family_key(p.stem) == key]
    families = group(members)
    return families[0] if families else None
