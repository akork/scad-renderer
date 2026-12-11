"""Free the disk space taken by renders of superseded model versions.

A model that goes through twenty ``holder_vN.scad`` iterations leaves twenty
``holder_vN_renders`` folders full of PNG and STL files.  This module deletes the
renders of *old* versions by a policy chosen in the tray menu, and is built to
be boring and safe:

* only files inside ``<name>_renders`` folders are ever removed - never a
  ``.scad`` source, never anything else in the watched folder;
* the newest version of every model is never cleaned, whatever its age;
* anything modified or rendered in the last 24 hours is left alone;
* a render folder is touched only if it holds a ``manifest.json`` written by
  this program, is a real folder (no symlinks or junctions) and its files are
  regular files of a known kind (``.png``, ``.stl``, ``.html``);
* ``manifest.json`` stays, so the versions page still shows sizes and volume;
* a ``cleaned.json`` marker (holding the digest of the source) tells the library
  watcher that the missing preview is intentional, so the file is not rendered
  again until it really changes.

Policy keys of the shared settings file (all off by default):

``cleanup_keep_versions``  keep this many newest versions of a model (0 = all)
``cleanup_max_age_days``   also clean older versions not edited for this long
``cleanup_keep_stl``       true = remove previews only, keep the STL files
``cleanup_auto``           true = the watcher applies the policy by itself

Command line (``scad_renderer.py cleanup``): a dry run unless ``--apply``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import stat
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from . import notify, settings
from .families import group, scad_files
from .paths import app_root
from .stlinfo import format_number

LOG = logging.getLogger("scad-library")

MARKER = "cleaned.json"
MANIFEST = "manifest.json"
USAGE_PATH = app_root() / "scad-variants" / "state" / "library" / "usage.json"

GRACE_SECONDS = 24 * 3600  # nothing edited or rendered within a day is cleaned
ORPHAN_GRACE_SECONDS = 7 * 24 * 3600  # a render folder whose source is gone
MAINTAIN_INTERVAL = 600.0  # how often the watcher refreshes usage.json
REMOVABLE = frozenset({".png", ".stl", ".html"})
MAX_VERSIONS = 1000
MAX_DAYS = 36500

REASONS = {
    "versions": "лишняя версия",
    "age": "давно не менялась",
    "orphan": "исходник удалён",
}


# -- text --------------------------------------------------------------------


def format_bytes(count: int | float) -> str:
    """``1,2 ГБ`` / ``640 МБ`` / ``12 КБ``: decimal comma, binary units."""
    value = float(max(0, count))
    units = ("Б", "КБ", "МБ", "ГБ", "ТБ")
    unit = 0
    while value >= 1024 and unit < len(units) - 1:
        value /= 1024
        unit += 1
    digits = 0 if unit == 0 or value >= 100 else 1
    return f"{format_number(value, digits)} {units[unit]}"


def _plural(n: int, one: str, few: str, many: str) -> str:
    if 11 <= n % 100 <= 14:
        word = many
    elif n % 10 == 1:
        word = one
    elif 2 <= n % 10 <= 4:
        word = few
    else:
        word = many
    return f"{n} {word}"


# -- policy ------------------------------------------------------------------


@dataclass(frozen=True)
class Policy:
    keep_versions: int = 0
    max_age_days: int = 0
    keep_stl: bool = False
    auto: bool = False

    @property
    def active(self) -> bool:
        return self.keep_versions > 0 or self.max_age_days > 0

    def describe(self) -> str:
        if not self.active:
            return "очистка выключена"
        parts = []
        if self.keep_versions:
            parts.append(f"хранить последних версий: {self.keep_versions}")
        if self.max_age_days:
            parts.append(f"версии не старше {_plural(self.max_age_days, 'день', 'дня', 'дней')}")
        parts.append("STL остаются" if self.keep_stl else "STL удаляются вместе с превью")
        return "; ".join(parts)

    def as_dict(self) -> dict[str, Any]:
        return {
            "keep_versions": self.keep_versions,
            "max_age_days": self.max_age_days,
            "keep_stl": self.keep_stl,
            "auto": self.auto,
        }


def _count(value: Any, limit: int) -> int:
    if isinstance(value, bool):
        return 0
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return 0
    return max(0, min(limit, number))


def load_policy(**override: Any) -> Policy:
    """Policy from the settings file; ``override`` (``None`` = not given) wins."""
    data = settings.read_settings()

    def pick(name: str) -> Any:
        given = override.get(name)
        return given if given is not None else data.get(f"cleanup_{name}")

    return Policy(
        keep_versions=_count(pick("keep_versions"), MAX_VERSIONS),
        max_age_days=_count(pick("max_age_days"), MAX_DAYS),
        keep_stl=pick("keep_stl") is True,
        auto=pick("auto") is True,
    )


# -- file system helpers -----------------------------------------------------


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                h.update(chunk)
    except OSError:
        return ""
    return h.hexdigest()


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _atomic_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _is_real_dir(path: Path) -> bool:
    """A directory that is not a symlink or a junction."""
    try:
        info = os.lstat(path)
    except OSError:
        return False
    reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    return stat.S_ISDIR(info.st_mode) and not reparse


def _render_dirs(root: Path) -> list[Path]:
    try:
        with os.scandir(root) as entries:
            names = sorted(
                (e.name for e in entries if e.name.casefold().endswith("_renders")),
                key=str.casefold,
            )
    except OSError:
        return []
    return [root / name for name in names if _is_real_dir(root / name)]


def dir_bytes(path: Path, depth: int = 3) -> int:
    """Total size of the regular files below ``path`` (links are not followed)."""
    total = 0
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                try:
                    if entry.is_symlink():
                        continue
                    if entry.is_file(follow_symlinks=False):
                        total += entry.stat(follow_symlinks=False).st_size
                    elif depth > 1 and entry.is_dir(follow_symlinks=False):
                        total += dir_bytes(Path(entry.path), depth - 1)
                except OSError:
                    continue
    except OSError:
        return 0
    return total


def _ours(render_dir: Path) -> bool:
    """True if ``manifest.json`` was written by this program."""
    manifest = _read_json(render_dir / MANIFEST)
    return bool(manifest) and "schema" in manifest and isinstance(manifest.get("source"), dict)


# -- the "already cleaned" marker -------------------------------------------


def is_cleaned(render_dir: Path, scad: Path) -> bool:
    """The previews of ``scad`` were removed on purpose and the source is unchanged."""
    marker = _read_json(render_dir / MARKER)
    expected = marker.get("source_sha256") if marker else None
    return isinstance(expected, str) and bool(expected) and expected == sha256_file(scad)


def cleaned_on(render_dir: Path) -> str:
    """``09.12.2026`` - when the marker was written, empty if unknown."""
    marker = _read_json(render_dir / MARKER) or {}
    try:
        return datetime.fromisoformat(str(marker.get("cleaned_at"))).strftime("%d.%m.%Y")
    except ValueError:
        return ""


def forget(render_dir: Path) -> None:
    """Drop the marker: the source is being rendered again."""
    try:
        (render_dir / MARKER).unlink(missing_ok=True)
    except OSError:
        pass


# -- plan --------------------------------------------------------------------


@dataclass(frozen=True)
class Item:
    """One render folder to clean."""

    render_dir: Path
    scad: Path | None  # None: the source file is gone (orphan folder)
    reason: str  # "versions" | "age" | "orphan"
    files: tuple[Path, ...]
    size: int

    @property
    def name(self) -> str:
        return self.render_dir.name[: -len("_renders")]


@dataclass
class Plan:
    policy: Policy
    items: list[Item] = field(default_factory=list)

    @property
    def size(self) -> int:
        return sum(item.size for item in self.items)


@dataclass
class Result:
    folders: int = 0
    files: int = 0
    freed: int = 0
    failed: int = 0


def _inspect(render_dir: Path, keep_stl: bool, orphan: bool) -> tuple[list[tuple[Path, int]], float] | None:
    """Removable files (path, size) of a render folder and the time of its last change."""
    try:
        with os.scandir(render_dir) as entries:
            found = list(entries)
        newest = os.lstat(render_dir).st_mtime
    except OSError:
        return None
    removable: list[tuple[Path, int]] = []
    for entry in sorted(found, key=lambda e: e.name.casefold()):
        try:
            info = entry.stat(follow_symlinks=False)
        except OSError:
            continue
        newest = max(newest, info.st_mtime)
        if not stat.S_ISREG(info.st_mode):  # sub-folders, links, anything odd stays
            continue
        suffix = os.path.splitext(entry.name)[1].lower()
        wanted = suffix in REMOVABLE and not (keep_stl and suffix == ".stl")
        if orphan and entry.name in (MANIFEST, MARKER):
            wanted = True
        if wanted:
            removable.append((Path(entry.path), info.st_size))
    return removable, newest


def _item(render_dir: Path, scad: Path | None, reason: str, policy: Policy, now: float) -> Item | None:
    if not _is_real_dir(render_dir) or not _ours(render_dir):
        return None
    inspected = _inspect(render_dir, policy.keep_stl, orphan=scad is None)
    if inspected is None or not inspected[0]:
        return None  # nothing left to remove: already clean
    removable, newest = inspected
    grace = ORPHAN_GRACE_SECONDS if scad is None else GRACE_SECONDS
    if now - newest < grace:
        return None
    return Item(render_dir, scad, reason, tuple(p for p, _ in removable), sum(s for _, s in removable))


def _plan_root(root: Path, policy: Policy, now: float) -> list[Item]:
    items: list[Item] = []
    sources = scad_files(root)
    for family in group(sources):
        if len(family) < 2:
            continue
        doomed: dict[Path, str] = {}
        if policy.keep_versions:
            for member in family.members[policy.keep_versions :]:
                doomed[member.path] = "versions"
        if policy.max_age_days:
            cutoff = now - policy.max_age_days * 86400.0
            for member in family.older:  # the newest version is never touched
                if member.mtime < cutoff:
                    doomed.setdefault(member.path, "age")
        for member in reversed(family.members):  # oldest first
            reason = doomed.get(member.path)
            if reason is None or now - member.mtime < GRACE_SECONDS:
                continue
            render_dir = root / f"{member.path.stem}_renders"
            item = _item(render_dir, member.path, reason, policy, now)
            if item is not None:
                items.append(item)
    stems = {p.stem.casefold() for p in sources}
    for render_dir in _render_dirs(root):
        stem = render_dir.name[: -len("_renders")]
        if stem and stem.casefold() not in stems:
            item = _item(render_dir, None, "orphan", policy, now)
            if item is not None:
                items.append(item)
    return items


def build_plan(roots: Iterable[Path], policy: Policy, now: float | None = None) -> Plan:
    """What the policy would remove.  Touches nothing."""
    plan = Plan(policy)
    if not policy.active:
        return plan
    now = time.time() if now is None else now
    seen: set[str] = set()
    for root in roots:
        key = os.path.normcase(str(root))
        if key not in seen:
            seen.add(key)
            plan.items += _plan_root(Path(root), policy, now)
    return plan


# -- apply -------------------------------------------------------------------


def _write_marker(item: Item, digest: str, now: float) -> None:
    _atomic_json(
        item.render_dir / MARKER,
        {
            "schema": 1,
            "source_sha256": digest,
            "reason": item.reason,
            "cleaned_at": datetime.fromtimestamp(now).astimezone().isoformat(timespec="seconds"),
            "freed_bytes": item.size,
        },
    )


def _delete_order(files: Iterable[Path]) -> list[Path]:
    # The contact sheet goes first: without it the library no longer treats
    # the folder as rendered (and the marker keeps it from being rendered again).
    return sorted(files, key=lambda p: (p.name != "contact.png", p.name.casefold()))


def _apply_item(item: Item, result: Result, now: float) -> None:
    if not _is_real_dir(item.render_dir):
        return
    if item.scad is not None:
        digest = sha256_file(item.scad)
        if not digest:
            return  # the source vanished: leave everything as it is
        try:
            _write_marker(item, digest, now)
        except OSError as exc:
            LOG.warning("cleanup: cannot write the marker in %s: %s", item.render_dir, exc)
            result.failed += 1
            return
    for path in _delete_order(item.files):
        try:
            info = os.lstat(path)
            if not stat.S_ISREG(info.st_mode):
                continue
            os.unlink(path)
        except FileNotFoundError:
            continue
        except OSError as exc:
            LOG.warning("cleanup: cannot delete %s: %s", path, exc)
            result.failed += 1
            continue
        result.files += 1
        result.freed += info.st_size
    if item.scad is None:
        try:
            os.rmdir(item.render_dir)  # only if nothing foreign is left in it
        except OSError:
            pass
    result.folders += 1


def apply_plan(plan: Plan, now: float | None = None) -> Result:
    now = time.time() if now is None else now
    result = Result()
    for item in plan.items:
        _apply_item(item, result, now)
    if result.folders:
        LOG.info(
            "cleanup: %d folder(s), %d file(s), %s freed, %d failure(s)",
            result.folders, result.files, format_bytes(result.freed), result.failed,
        )
    return result


# -- usage snapshot (read by the tray) ---------------------------------------


def usage(roots: Iterable[Path]) -> dict[str, Any]:
    per_root = []
    for root in roots:
        folders = _render_dirs(Path(root))
        per_root.append(
            {
                "root": str(root),
                "bytes": sum(dir_bytes(folder) for folder in folders),
                "folders": len(folders),
            }
        )
    return {
        "schema": 1,
        "updated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "total_bytes": sum(r["bytes"] for r in per_root),
        "folders": sum(r["folders"] for r in per_root),
        "roots": per_root,
    }


def refresh_usage(roots: Iterable[Path], policy: Policy, now: float | None = None) -> dict[str, Any]:
    """Recompute ``usage.json``: space taken, and what the policy could free."""
    roots = list(roots)
    plan = build_plan(roots, policy, now)
    snapshot = usage(roots)
    snapshot["reclaimable_bytes"] = plan.size
    snapshot["reclaimable_folders"] = len(plan.items)
    snapshot["policy"] = policy.as_dict()
    try:
        _atomic_json(USAGE_PATH, snapshot)
    except OSError:
        LOG.debug("cannot write %s", USAGE_PATH, exc_info=True)
    return snapshot


def maintain(
    roots: Iterable[Path] | None = None,
    *,
    policy: Policy | None = None,
    now: float | None = None,
    announce: bool = True,
) -> dict[str, Any]:
    """One housekeeping pass of the watcher: apply the policy if it says so, refresh usage."""
    folders = [Path(r) for r in (roots if roots is not None else settings.watch_roots())]
    policy = policy or load_policy()
    now = time.time() if now is None else now
    if policy.active and policy.auto:
        plan = build_plan(folders, policy, now)
        if plan.items:
            result = apply_plan(plan, now)
            if announce and result.freed:
                notify.queue_balloon(
                    "SCAD: очистка рендеров",
                    f"Освобождено {format_bytes(result.freed)}: "
                    + _plural(result.folders, "версия", "версии", "версий"),
                )
    return refresh_usage(folders, policy, now)


# -- command line ------------------------------------------------------------


def _print_plan(plan: Plan, snapshot: dict[str, Any], applied: Result | None) -> None:
    print(f"Политика: {plan.policy.describe()}")
    print(f"Рендеры сейчас занимают {format_bytes(snapshot['total_bytes'])} в {_plural(snapshot['folders'], 'папке', 'папках', 'папках')}.")
    if not plan.policy.active:
        print("Чтобы очистка заработала, задайте --keep-versions и/или --max-age-days (или меню в трее).")
        return
    if not plan.items:
        print("Удалять нечего.")
        return
    for item in plan.items:
        print(f"  {item.name:<36} {format_bytes(item.size):>9}   {_plural(len(item.files), 'файл', 'файла', 'файлов')}  ({REASONS[item.reason]})")
    if applied is None:
        print(
            f"Можно освободить {format_bytes(plan.size)}: "
            f"{_plural(len(plan.items), 'версия', 'версии', 'версий')}.  Это пробный запуск, ничего не удалено; добавьте --apply."
        )
        return
    print(
        f"Освобождено {format_bytes(applied.freed)}: {_plural(applied.folders, 'версия', 'версии', 'версий')}, "
        f"файлов {applied.files}."
    )
    if applied.failed:
        print(f"Не удалось удалить файлов: {applied.failed} (возможно, они открыты в другой программе).")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="cleanup",
        description="Очистка рендеров старых версий моделей. Исходники .scad не затрагиваются; без --apply ничего не удаляется.",
    )
    parser.add_argument("--root", action="append", default=[], metavar="DIR", help="папка (можно несколько); по умолчанию — наблюдаемые папки")
    parser.add_argument("--keep-versions", type=int, metavar="N", help="хранить N последних версий каждой модели (0 — все)")
    parser.add_argument("--max-age-days", type=int, metavar="D", help="убирать рендеры версий, не менявшихся D дней (0 — не по возрасту)")
    parser.add_argument("--keep-stl", action=argparse.BooleanOptionalAction, default=None, help="не удалять STL, только превью")
    parser.add_argument("--auto", action=argparse.BooleanOptionalAction, default=None, help="с --save: применять политику автоматически в фоне")
    parser.add_argument("--save", action="store_true", help="запомнить переданную политику в настройках")
    parser.add_argument("--apply", action="store_true", help="выполнить очистку (по умолчанию — пробный запуск)")
    parser.add_argument("--usage", action="store_true", help="только показать занятое место")
    parser.add_argument("--json", action="store_true", help="машиночитаемый вывод")
    args = parser.parse_args(argv)

    explicit_roots = [Path(item).expanduser().resolve() for item in args.root]
    roots = explicit_roots or settings.watch_roots()
    given = {
        "keep_versions": args.keep_versions,
        "max_age_days": args.max_age_days,
        "keep_stl": args.keep_stl,
        "auto": args.auto,
    }
    policy = load_policy(**given)
    if args.save:
        settings.update_settings(**{f"cleanup_{name}": getattr(policy, name) for name, value in given.items() if value is not None})

    plan = build_plan(roots, policy)
    snapshot = usage(roots)
    snapshot["reclaimable_bytes"] = plan.size
    snapshot["reclaimable_folders"] = len(plan.items)
    snapshot["policy"] = policy.as_dict()

    result: Result | None = None
    if args.apply and not args.usage:
        if not policy.active:
            print("Политика очистки не задана: укажите --keep-versions и/или --max-age-days.", file=sys.stderr)
            return 2
        result = apply_plan(plan)
    if not explicit_roots:
        refresh_usage(roots, policy)  # keep the tray menu numbers fresh

    if args.json:
        payload: dict[str, Any] = dict(snapshot)
        payload["items"] = [
            {
                "name": item.name,
                "folder": str(item.render_dir),
                "reason": item.reason,
                "files": len(item.files),
                "bytes": item.size,
            }
            for item in plan.items
        ]
        if result is not None:
            payload["applied"] = {"folders": result.folders, "files": result.files, "freed_bytes": result.freed, "failed": result.failed}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif args.usage:
        for entry in snapshot["roots"]:
            print(f"{entry['root']}: {format_bytes(entry['bytes'])} ({entry['folders']})")
        print(f"Всего: {format_bytes(snapshot['total_bytes'])}.  По текущей политике можно освободить: {format_bytes(plan.size)}.")
    else:
        _print_plan(plan, snapshot, result)
    return 1 if result is not None and result.failed else 0

