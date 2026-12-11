"""Shared UI settings and the list of watched folders.

The tray (C#) and every Python process read the same JSON file,
``scad-variants/state/ui-settings.json``.  Keys used here:

``watch_roots``
    list of folders whose ``.scad``/``.stl`` files are rendered and shown in
    the recent-files list; absent or empty means ``Downloads\\Claude``.
``cleanup_keep_versions`` / ``cleanup_max_age_days`` / ``cleanup_keep_stl`` / ``cleanup_auto``
    render-cleanup policy (all off by default), see :mod:`scadvariants.cleanup`.

Other keys (``auto_open_results``, ``slots_root``, the theme options, …) belong
to other modules and are preserved untouched when this module writes.
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

from .paths import app_root

DEFAULT_ROOT = Path.home() / "Downloads" / "Claude"
SETTINGS_PATH = app_root() / "scad-variants" / "state" / "ui-settings.json"
ENV_ROOTS = "SCAD_WATCH_ROOTS"  # os.pathsep-separated; overrides the file (tests, debugging)


def read_settings() -> dict[str, Any]:
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def update_settings(**changes: Any) -> dict[str, Any]:
    """Merge ``changes`` into the settings file atomically; ``None`` deletes a key."""
    data = read_settings()
    for key, value in changes.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_PATH.with_name(f".{SETTINGS_PATH.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, SETTINGS_PATH)
    return data


def _key(path: Path) -> str:
    return os.path.normcase(str(path))


def _unique(paths: list[Path]) -> list[Path]:
    seen: set[str] = set()
    result: list[Path] = []
    for path in paths:
        key = _key(path)
        if key not in seen:
            seen.add(key)
            result.append(path)
    return result


def _resolve(text: str) -> Path | None:
    text = str(text or "").strip()
    if not text:
        return None
    try:
        return Path(text).expanduser().resolve()
    except (OSError, RuntimeError, ValueError):
        return None


def watch_roots() -> list[Path]:
    """Folders to watch, in the order the user added them (never empty)."""
    override = os.environ.get(ENV_ROOTS)
    if override:
        configured: list[Any] = [part for part in override.split(os.pathsep) if part.strip()]
    else:
        raw = read_settings().get("watch_roots")
        configured = raw if isinstance(raw, list) else []
    roots = [p for p in (_resolve(str(item)) for item in configured) if p is not None]
    roots = _unique(roots)
    return roots or [DEFAULT_ROOT.resolve()]


def _check_root(path: Path) -> None:
    if not path.is_dir():
        raise ValueError(f"не папка: {path}")
    if len(path.parts) <= 1 or _key(path) == _key(Path.home().resolve()):
        raise ValueError(f"слишком широкая папка для наблюдения: {path}")


def add_root(folder: str | Path) -> Path:
    """Start watching ``folder``; returns the normalised path."""
    path = _resolve(str(folder))
    if path is None:
        raise ValueError("пустой путь")
    _check_root(path)
    roots = watch_roots()
    if _key(path) not in {_key(r) for r in roots}:
        roots.append(path)
    update_settings(watch_roots=[str(r) for r in roots])
    return path


def remove_root(folder: str | Path) -> bool:
    """Stop watching ``folder``.  The last folder cannot be removed."""
    path = _resolve(str(folder))
    if path is None:
        return False
    roots = watch_roots()
    remaining = [r for r in roots if _key(r) != _key(path)]
    if len(remaining) == len(roots) or not remaining:
        return False
    update_settings(watch_roots=[str(r) for r in remaining])
    return True


def allowed_roots() -> list[Path]:
    """Folders the gallery server and the slicer actions may read from."""
    roots = [(Path.home() / "Downloads").resolve(), app_root().resolve()]
    return _unique(roots + watch_roots())


def is_allowed(path: Path) -> bool:
    try:
        resolved = Path(path).resolve()
    except (OSError, RuntimeError, ValueError):
        return False
    return any(resolved == root or root in resolved.parents for root in allowed_roots())


def roots_main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    action = args.pop(0).lower() if args else "list"
    if action == "list":
        for root in watch_roots():
            print(root)
        return 0
    if action in {"add", "remove"} and len(args) == 1:
        try:
            if action == "add":
                print(f"добавлена папка: {add_root(args[0])}")
                return 0
            if remove_root(args[0]):
                print(f"папка убрана: {args[0]}")
                return 0
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print("не удалось убрать папку (её нет в списке или она последняя)", file=sys.stderr)
        return 1
    print("usage: roots [list | add DIR | remove DIR]", file=sys.stderr)
    return 2
