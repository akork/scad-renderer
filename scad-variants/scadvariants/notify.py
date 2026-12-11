from __future__ import annotations

import json
import logging
import os
import uuid
from pathlib import Path
from typing import Any

from .paths import app_root

LOG = logging.getLogger("scadvariants")


def _stl_count(out_dir: Path, manifest: dict[str, Any]) -> int:
    seen: set[str] = set()
    for variant in manifest.get("variants") or []:
        stl = variant.get("stl")
        if stl and (out_dir / str(stl)).is_file():
            seen.add(str(stl))
    return len(seen)


def _notify_dir() -> Path:
    return app_root() / "scad-variants" / "state" / "notifications"


def _queue(title: str, body: str, *, error: bool = False) -> bool:
    """Queue one native C# tray balloon.  The tray reads this folder."""
    try:
        folder = _notify_dir()
        folder.mkdir(parents=True, exist_ok=True)
        payload = {
            "title": title,
            "body": body,
            "icon": "error" if error else "info",
        }
        name = uuid.uuid4().hex
        tmp = folder / (name + ".tmp")
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(tmp, folder / (name + ".json"))
        return True
    except Exception:
        LOG.debug("could not queue notification", exc_info=True)
        return False


def queue_balloon(title: str, body: str, *, error: bool = False) -> bool:
    """Queue a tray balloon from any module (the C# tray shows it)."""
    return _queue(title, body, error=error)


def notify_render(
    source: Path,
    out_dir: Path,
    manifest: dict[str, Any],
    stats: Any,
    elapsed: float,
    enabled: bool = True,
) -> None:
    """Show the same tray balloon style as ShotTool for one render."""
    if not enabled or os.name != "nt":
        return
    rendered = int(getattr(stats, "rendered", 0))
    failed = int(getattr(stats, "failed", 0))
    errors = int(getattr(stats, "errors", 0))
    if rendered == 0 and failed == 0 and errors == 0:
        return

    variants = len(manifest.get("variants") or [])
    stl_count = _stl_count(out_dir, manifest)
    parts = [f"PNG: {rendered}"]
    if stl_count:
        parts.append(f"STL: {stl_count}")
    parts.append(f"вариантов: {variants}")
    problems = failed + errors
    if problems:
        parts.append(f"ошибок: {problems}")
    parts.append(f"{elapsed:.1f} с")

    title = f"SCAD: {source.stem}"
    body = f"{source.name}\n" + " · ".join(parts)
    if _queue(title, body, error=problems > 0):
        LOG.info("notification queued: %s", source.name)
    else:
        LOG.warning("notification queue failed: %s", source.name)
