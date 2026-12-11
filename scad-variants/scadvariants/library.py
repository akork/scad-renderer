#!/usr/bin/env python3
"""Background library for the SCAD recent-files popup.

Watches the Claude import folder, renders new .scad files, produces
contact sheets and cached STL previews, and publishes a small JSON index
for the C# RecentFiles helper.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import time
import uuid
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Iterable

from . import cleanup, settings
from .browser import open_in_isolated
from .families import family_id, split_name
from .gallery_server import viewer_url
from .paths import app_root
from .render import find_openscad, supports_manifold

STATE_DIR = app_root() / "scad-variants" / "state" / "library"
INDEX_PATH = STATE_DIR / "index.json"
LOG_PATH = STATE_DIR / "library.log"
LOCK_PATH = STATE_DIR / "watcher.lock"
PREVIEW_DIR = STATE_DIR / "stl-previews"
VIEWER_DIR = STATE_DIR / "stl-viewers"
RENDER_STATE = STATE_DIR / "render-state"
LOG = logging.getLogger("scad-library")


def setup_logging() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    LOG.setLevel(logging.INFO)
    if not LOG.handlers:
        handler = RotatingFileHandler(
            LOG_PATH, maxBytes=2_000_000, backupCount=2, encoding="utf-8"
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s  %(levelname)-7s  %(message)s")
        )
        LOG.addHandler(handler)
        LOG.propagate = False


def _atomic_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _render_dir(root: Path, scad: Path) -> Path:
    return root / f"{scad.stem}_renders"


def _manifest(render_dir: Path) -> dict[str, Any]:
    try:
        data = json.loads((render_dir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _needs_render(scad: Path, render_dir: Path, manifest: dict[str, Any]) -> bool:
    if not (render_dir / "contact.png").is_file():
        return True
    source = (manifest.get("source") or {}).get("sha256") or manifest.get(
        "source_sha256"
    )
    if not source:
        return True
    return str(source) != cleanup.sha256_file(scad)


def _core_command(args: list[str]) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "render-core", *args]
    script = app_root() / "scad-variants" / "scad_variants.py"
    return [sys.executable, "-u", str(script), *args]


def render_scad(root: Path, scad: Path) -> None:
    RENDER_STATE.mkdir(parents=True, exist_ok=True)
    command = _core_command(
        [
            "--once",
            "--root",
            str(root),
            "--state",
            str(RENDER_STATE),
            "--only",
            scad.name,
            "--force",
            "--no-auto-open",
        ]
    )
    LOG.info("render %s", scad)
    result = subprocess.run(
        command,
        cwd=str(root),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        timeout=1800,
    )
    if result.returncode != 0:
        raise RuntimeError(f"renderer exited with code {result.returncode}")


def _valid_png(path: Path) -> bool:
    try:
        from PIL import Image

        with Image.open(path) as image:
            image.verify()
        return True
    except Exception:
        return False


def stl_preview(stl: Path) -> Path | None:
    try:
        stat = stl.stat()
    except OSError:
        return None
    key = hashlib.sha256(
        f"{stl.resolve()}|{stat.st_mtime_ns}|{stat.st_size}".encode("utf-8")
    ).hexdigest()[:20]
    output = PREVIEW_DIR / f"{key}.png"
    if output.is_file() and _valid_png(output):
        return output

    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    tmp_dir = STATE_DIR / "preview-tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    wrapper = tmp_dir / f"{key}.scad"
    escaped = str(stl.resolve()).replace("\\", "/").replace('"', '\\"')
    wrapper.write_text(f'import("{escaped}");\n', encoding="utf-8")
    temp_png = tmp_dir / f"{key}.png"
    try:
        executable = find_openscad()
        cmd = [
            executable,
            "-o",
            str(temp_png),
            "--imgsize=1000,750",
            "--viewall",
            "--autocenter",
            "--camera=0,0,0,55,0,25,0",
            "--colorscheme=Tomorrow",
            "--projection=p",
        ]
        if supports_manifold(executable):
            cmd.insert(1, "--backend=manifold")
        cmd.append(str(wrapper))
        subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=180,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:
        LOG.warning("STL preview failed for %s: %s", stl, exc)
    finally:
        try:
            wrapper.unlink()
        except OSError:
            pass
    if temp_png.is_file() and _valid_png(temp_png):
        os.replace(temp_png, output)
        return output
    try:
        temp_png.unlink()
    except OSError:
        pass
    return None


def _as_roots(root: Path | str | Iterable[Path | str]) -> list[Path]:
    """One folder or several, resolved, without duplicates (order kept)."""
    items = [root] if isinstance(root, (str, Path)) else list(root)
    roots: list[Path] = []
    seen: set[str] = set()
    for item in items:
        resolved = Path(item).expanduser().resolve()
        key = os.path.normcase(str(resolved))
        if key not in seen:
            seen.add(key)
            roots.append(resolved)
    return roots


def _scan_root(root: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    scad: list[dict[str, Any]] = []
    stl: list[dict[str, Any]] = []
    if not root.is_dir():
        return scad, stl
    for path in root.glob("*.scad"):
        if not path.is_file():
            continue
        render_dir = _render_dir(root, path)
        manifest = _manifest(render_dir)
        contact = render_dir / "contact.png"
        ready = contact.is_file() and not _needs_render(path, render_dir, manifest)
        variants = manifest.get("variants") or []
        if ready:
            status = "ready"
        elif cleanup.is_cleaned(render_dir, path):
            status = "cleaned"  # previews removed on purpose; render again only if the source changes
        else:
            status = "pending"
        scad.append(
            {
                "path": str(path),
                "name": path.name,
                "root": str(root),
                "mtime": path.stat().st_mtime,
                "render_dir": str(render_dir),
                "gallery": str(render_dir / "index.html"),
                "contact": str(contact) if contact.is_file() else "",
                "variants": len(variants),
                "status": status,
                "error": manifest.get("error") or "",
                "family": family_id(path),
                "version": split_name(path.stem)[1],
            }
        )
    for path in root.glob("*.stl"):
        if not path.is_file():
            continue
        if (root / f"{path.stem}.scad").is_file():
            continue
        preview = stl_preview(path)
        stl.append(
            {
                "path": str(path),
                "name": path.name,
                "root": str(root),
                "mtime": path.stat().st_mtime,
                "size": path.stat().st_size,
                "preview": str(preview) if preview else "",
                "status": "ready" if preview else "pending",
            }
        )
    return scad, stl


def scan(root: Path | str | Iterable[Path | str]) -> dict[str, Any]:
    """Scan one or several folders and publish the merged index."""
    roots = _as_roots(root)
    scad: list[dict[str, Any]] = []
    stl: list[dict[str, Any]] = []
    for folder in roots:
        folder_scad, folder_stl = _scan_root(folder)
        scad += folder_scad
        stl += folder_stl
    scad.sort(key=lambda item: item["mtime"])
    stl.sort(key=lambda item: item["mtime"])
    data = {
        "version": 1,
        "root": str(roots[0]) if roots else "",
        "roots": [str(folder) for folder in roots],
        "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "scad": scad,
        "stl": stl,
    }
    try:
        previous = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = {}
    if (
        previous.get("roots") == data["roots"]
        and previous.get("scad") == data["scad"]
        and previous.get("stl") == data["stl"]
    ):
        data["updated"] = previous.get("updated", data["updated"])
        return data
    _atomic_json(INDEX_PATH, data)
    return data


def _lock() -> Any:
    import msvcrt  # Windows-only; imported here so the module loads elsewhere

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    handle = LOCK_PATH.open("a+")
    try:
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        return handle
    except OSError:
        handle.close()
        return None


def watch(root: Path | str | Iterable[Path | str] | None = None, once: bool = False) -> int:
    """Render new files and keep the index fresh.

    Without ``root`` the folders come from the shared settings and are re-read
    on every pass, so adding a folder in the tray needs no restart.
    """
    setup_logging()
    lock = _lock()
    if lock is None:
        return 0
    fixed = None if root is None else _as_roots(root)
    logged: list[Path] | None = None
    failed: dict[str, tuple[tuple[int, int], int, float]] = {}
    next_housekeeping = time.monotonic() + 30.0  # let the first renders finish first
    try:
        while True:
            roots = fixed if fixed is not None else _as_roots(settings.watch_roots())
            if roots != logged:
                LOG.info("library watcher folders: %s", ", ".join(str(r) for r in roots))
                logged = roots
            data = scan(roots)
            for entry in data["scad"]:
                scad_path = Path(entry["path"])
                if entry["status"] != "pending":  # "ready" or deliberately "cleaned"
                    failed.pop(str(scad_path), None)
                    continue
                try:
                    stat = scad_path.stat()
                except OSError:
                    continue
                signature = (stat.st_mtime_ns, stat.st_size)
                previous = failed.get(str(scad_path))
                if previous and previous[0] == signature and time.monotonic() < previous[2]:
                    continue
                attempts = previous[1] + 1 if previous and previous[0] == signature else 1
                try:
                    render_scad(Path(entry["root"]), scad_path)
                    refreshed = scan(roots)
                    current = next(
                        (item for item in refreshed["scad"] if item["path"] == str(scad_path)),
                        None,
                    )
                    if current is None or current["status"] != "ready":
                        raise RuntimeError("render produced no contact sheet")
                except Exception as exc:
                    delay = min(3600, 300 * (2 ** (attempts - 1)))
                    failed[str(scad_path)] = (signature, attempts, time.monotonic() + delay)
                    LOG.warning(
                        "render failed for %s (attempt %s): %s; retry in %ss",
                        scad_path, attempts, exc, delay,
                    )
                else:
                    failed.pop(str(scad_path), None)
            if once:
                return 0
            if time.monotonic() >= next_housekeeping:
                next_housekeeping = time.monotonic() + cleanup.MAINTAIN_INTERVAL
                try:
                    cleanup.maintain(roots)
                except Exception:
                    LOG.exception("housekeeping failed")
            time.sleep(1.5)
    finally:
        try:
            import msvcrt

            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        lock.close()
        LOG.info("library watcher stopped")


def view_stl(path: Path) -> int:
    path = path.expanduser().resolve()
    if not path.is_file() or path.suffix.lower() != ".stl":
        return 2
    stat = path.stat()
    key = hashlib.sha256(
        f"{path}|{stat.st_mtime_ns}|{stat.st_size}".encode("utf-8")
    ).hexdigest()[:24]
    folder = VIEWER_DIR / key
    folder.mkdir(parents=True, exist_ok=True)
    model = folder / "model.stl"
    if not model.is_file() or model.stat().st_size != stat.st_size:
        try:
            if model.exists():
                model.unlink()
            os.link(path, model)
        except OSError:
            shutil.copy2(path, model)
    _atomic_json(
        folder / "manifest.json",
        {
            "version": 1,
            "source": {"abs": str(path), "rel": path.name},
            "status": "ok",
        },
    )
    url = viewer_url(folder, "model.stl")
    open_in_isolated(url, profile_name="browser-profile", app_mode=False)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    roots: list[Path] = []
    for index, value in enumerate(args[:-1]):
        if value == "--root":
            roots.append(Path(args[index + 1]))
    return watch(roots or None, once="--once" in args)


if __name__ == "__main__":
    raise SystemExit(main())
