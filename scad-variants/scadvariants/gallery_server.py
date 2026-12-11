"""Local gallery server for in-tab 3D previews.

One hidden loopback server serves any gallery folder under a token URL:

    http://127.0.0.1:<port>/r/<token>/index.html

The gallery and the Three.js viewer share the same origin, so the viewer can
fetch its STL without CORS problems.  The server is started lazily when a
gallery is opened and keeps running for the current session.
"""

from __future__ import annotations

import base64
import json
import logging
import mimetypes
import os
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .browser import open_in_isolated
from .paths import app_root, resource_root
from .family_page import render_page as render_family_page
from . import settings
from .slots import SLICER_LABELS, allowed_path, load_all_slots, slots_page_path

PROJECT_DIR = app_root() / "scad-variants"
STATE_DIR = PROJECT_DIR / "state"
STATE_PATH = STATE_DIR / "gallery-server.json"
LOG_PATH = STATE_DIR / "gallery-server.log"
VIEWER_DIR = resource_root() / "viewer"
if not VIEWER_DIR.is_dir():
    VIEWER_DIR = PROJECT_DIR / "viewer"
VIEWER_HTML = VIEWER_DIR / "viewer.html"
VENDOR_DIR = VIEWER_DIR / "vendor"
IDLE_SECONDS = 2 * 60 * 60
VENDOR_TYPES = {
    "three.min.js": "application/javascript",
    "STLLoader.js": "application/javascript",
    "OrbitControls.js": "application/javascript",
}
DEFAULT_PORT = 8765
PING_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)

LOG = logging.getLogger("scad-gallery-server")


def setup_logging() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    LOG.setLevel(logging.INFO)
    handler = RotatingFileHandler(LOG_PATH, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-7s  %(message)s"))
    LOG.addHandler(handler)
    LOG.propagate = False


def allowed_roots() -> list[Path]:
    """Downloads, the app folder and every folder the user chose to watch."""
    return settings.allowed_roots()


def is_under(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def encode_folder(folder: Path) -> str:
    return base64.urlsafe_b64encode(str(folder.resolve()).encode("utf-8")).decode("ascii").rstrip("=")


def decode_folder(token: str) -> Path:
    """Inverse of :func:`encode_folder`; raises ValueError for anything else.

    ``urlsafe_b64decode`` silently drops characters outside the alphabet, so a
    garbage token used to decode to "" and resolve to the server's own working
    directory.  Validate strictly instead.
    """
    padded = token + "=" * (-len(token) % 4)
    standard = padded.replace("-", "+").replace("_", "/")
    text = base64.b64decode(standard.encode("ascii"), validate=True).decode("utf-8")
    if not text:
        raise ValueError("empty folder token")
    return Path(text).resolve()


def _read_utf8(path: Path) -> str:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    return raw.decode("utf-8")


def read_state() -> dict:
    try:
        data = json.loads(_read_utf8(STATE_PATH))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _health(port: int, timeout: float = 0.4) -> bool:
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/health", timeout=timeout
        ) as response:
            data = json.loads(response.read().decode("utf-8"))
        return data.get("app") == "scad-gallery"
    except Exception:
        return False


def ensure_server(port: int = DEFAULT_PORT) -> tuple[str, int]:
    state = read_state()
    if int(state.get("port") or 0) == port and _health(port):
        return f"http://127.0.0.1:{port}", port

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        STATE_PATH.unlink(missing_ok=True)
    except OSError:
        pass
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    executable = pythonw if pythonw.is_file() else Path(sys.executable)
    if getattr(sys, "frozen", False):
        command = [str(executable), "serve", "--port", str(port)]
    else:
        command = [
            str(executable),
            "-m",
            "scadvariants.gallery_server",
            "--serve",
            "--port",
            str(port),
        ]
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(
        command,
        cwd=str(app_root()),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        state = read_state()
        if int(state.get("port") or 0) == port and _health(port):
            return f"http://127.0.0.1:{port}", port
        time.sleep(0.2)
    raise RuntimeError("gallery server did not start")


def gallery_url(index_path: Path) -> str:
    index_path = index_path.resolve()
    base, _ = ensure_server()
    return f"{base}/r/{encode_folder(index_path.parent)}/index.html"


def viewer_url(folder: Path, model: str) -> str:
    folder = folder.resolve()
    base, _ = ensure_server()
    model_name = urllib.parse.quote(Path(model).name)
    source_name = ""
    try:
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        source = manifest.get("source") or {}
        raw_source = source.get("rel") or source.get("abs") or ""
        source_name = Path(str(raw_source)).name
    except (OSError, ValueError, TypeError):
        pass
    query = f"name={model_name}"
    if source_name:
        query += "&source=" + urllib.parse.quote(source_name)
    return f"{base}/r/{encode_folder(folder)}/viewer.html?{query}"


def family_url(folder: Path, base: str) -> str:
    """URL of the live "versions of one model" page for ``base`` in ``folder``."""
    server, _ = ensure_server()
    return (
        f"{server}/family?folder={encode_folder(folder)}"
        f"&base={urllib.parse.quote(base, safe='')}"
    )


def open_gallery_page(index_path: Path) -> bool:
    url = gallery_url(index_path)
    return open_in_isolated(
        url,
        profile_name="browser-profile",
        app_mode=False,
    )


_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".png": "image/png",
    ".stl": "model/stl",
    ".js": "application/javascript",
    ".css": "text/css",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
}
_CHUNK = 256 * 1024
MAX_SCAD_BYTES = 4 * 1024 * 1024
_DISCONNECTS = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)


def _allowed_hosts(port: int) -> frozenset[str]:
    """``Host`` header values that really address this loopback server."""
    return frozenset({f"127.0.0.1:{port}", f"localhost:{port}"})


def _manifest_source(folder: Path) -> dict:
    """The ``source`` block of ``folder/manifest.json`` ({} if unreadable)."""
    try:
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        source = manifest.get("source") or {}
    except Exception:
        return {}
    return source if isinstance(source, dict) else {}


def _source_name(source: dict) -> str:
    return Path(str(source.get("rel") or source.get("abs") or "")).name


class Handler(BaseHTTPRequestHandler):
    server_version = "ScadGallery/1.0"

    def log_message(self, fmt: str, *args) -> None:
        LOG.info("%s - %s", self.client_address[0], fmt % args)

    # -- responses ---------------------------------------------------------

    def _send(
        self,
        status: int,
        content_type: str,
        payload: bytes,
        cache: str = "no-store",
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(payload)

    def _json_error(self, status: int, message: str) -> None:
        payload = json.dumps({"error": message}, separators=(",", ":")).encode("utf-8")
        self._send(status, "application/json", payload)

    def _text_error(self, status: int, message: str) -> None:
        self._send(status, "text/plain; charset=utf-8", message.encode("utf-8"))

    def _plain_error(self, status: int, message: str) -> None:
        self._send(status, "text/plain", message.encode("utf-8"))

    def _file(self, path: Path, cache: str = "no-store") -> None:
        """Stream a file in chunks (STL models can be hundreds of MB)."""
        content_type = (
            _CONTENT_TYPES.get(path.suffix.lower())
            or mimetypes.guess_type(str(path))[0]
            or "application/octet-stream"
        )
        try:
            handle = path.open("rb")
        except OSError:
            self._plain_error(404, "not found")
            return
        with handle:
            remaining = os.fstat(handle.fileno()).st_size
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(remaining))
            self.send_header("Cache-Control", cache)
            self.end_headers()
            while remaining > 0:
                chunk = handle.read(min(_CHUNK, remaining))
                if not chunk:  # the file shrank while it was being sent
                    self.close_connection = True
                    return
                self.wfile.write(chunk)
                remaining -= len(chunk)

    # -- access checks -----------------------------------------------------

    def _host_ok(self) -> bool:
        """Refuse requests that were not addressed to 127.0.0.1/localhost.

        A DNS-rebinding page is served from the attacker's own host name, so
        even though its requests reach this socket the ``Host`` header still
        names the attacker's domain.
        """
        host = (self.headers.get("Host") or "").strip().lower()
        return host in _allowed_hosts(self.server.server_port)

    def _folder(self, token: str, fail) -> Path | None:
        """Decode a folder token; reply through ``fail`` and return None if bad."""
        try:
            folder = decode_folder(token)
        except Exception:
            fail(400, "bad token")
            return None
        if not folder.is_dir() or not any(is_under(folder, root) for root in allowed_roots()):
            fail(403, "forbidden")
            return None
        return folder

    def _query_folder(self, query: dict, fail) -> Path | None:
        tokens = query.get("folder") or []
        if not tokens:
            fail(400, "folder missing")
            return None
        return self._folder(tokens[0], fail)

    # -- routes ------------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802
        try:
            self._dispatch()
        except _DISCONNECTS:
            self.close_connection = True  # the browser left mid-transfer

    def _dispatch(self) -> None:
        if not self._host_ok():
            self._plain_error(403, "bad host")
            return
        self.server.last_request = time.monotonic()
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if path == "/health":
            payload = json.dumps(
                {"app": "scad-gallery", "pid": os.getpid(), "port": self.server.server_port}
            ).encode("utf-8")
            self._send(200, "application/json", payload)
        elif path == "/ping.png":
            self._send(200, "image/png", PING_PNG)
        elif path == "/viewer-data":
            self._viewer_data(query)
        elif path == "/source-meta":
            self._source_meta(query)
        elif path == "/source":
            self._source(query)
        elif path == "/family":
            self._family(query)
        elif path == "/scad":
            self._scad_text(query)
        elif path in ("/slots", "/slots/"):
            page = slots_page_path()
            if page.is_file():
                self._file(page)
            else:
                self._plain_error(404, "slots page not found")
        elif path.startswith("/vendor/"):
            name = path[len("/vendor/"):]
            if name in VENDOR_TYPES:
                self._file(VENDOR_DIR / name, cache="public, max-age=86400")
            else:
                self._plain_error(404, "not found")
        elif path.startswith("/r/"):
            self._gallery_file(path[len("/r/"):], query)
        else:
            self._plain_error(404, "not found")

    def _viewer_data(self, query: dict) -> None:
        folder = self._query_folder(query, self._json_error)
        if folder is None:
            return
        source = _manifest_source(folder)
        source_name = _source_name(source)
        source_path = None
        raw = str(source.get("abs") or "")
        if raw:
            try:
                candidate = Path(raw).resolve()
                if candidate.suffix.lower() == ".stl" and candidate.is_file() and allowed_path(candidate):
                    source_path = candidate
            except Exception:
                pass
        if source_path is None:
            candidate = (folder / "model.stl").resolve()
            if candidate.is_file():
                source_path = candidate
        data = load_all_slots()
        slots_by_slicer = {
            slicer: sorted(bucket.keys(), key=str.casefold)
            for slicer, bucket in data.items()
            if bucket
        }
        default_slicer = next(
            (slicer for slicer in SLICER_LABELS if slots_by_slicer.get(slicer)),
            next(iter(slots_by_slicer), "orca"),
        )
        default_slot = (slots_by_slicer.get(default_slicer) or [""])[0]
        payload = {
            "stl": str(source_path) if source_path is not None else "",
            "source": source_name,
            "slots": slots_by_slicer,
            "labels": SLICER_LABELS,
            "default_slicer": default_slicer,
            "default_slot": default_slot,
        }
        self._send(
            200,
            "application/json; charset=utf-8",
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        )

    def _source_meta(self, query: dict) -> None:
        folder = self._query_folder(query, self._json_error)
        if folder is None:
            return
        payload = json.dumps({"source": _source_name(_manifest_source(folder))})
        self._send(200, "application/json; charset=utf-8", payload.encode("utf-8"))

    def _source(self, query: dict) -> None:
        folder = self._query_folder(query, self._text_error)
        if folder is None:
            return
        source = _manifest_source(folder)
        raw = str(source.get("abs") or "")
        try:
            source_path = (
                Path(raw).resolve()
                if raw
                else (folder / str(source.get("rel") or "")).resolve()
            )
        except Exception:
            self._text_error(404, "source not found")
            return
        if not source_path.is_file() or not any(
            is_under(source_path, root) for root in allowed_roots()
        ):
            self._text_error(404, "source not found")
            return
        try:
            text = source_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            self._text_error(500, "source unreadable")
            return
        self._send(200, "text/plain; charset=utf-8", text.encode("utf-8"))

    def _family(self, query: dict) -> None:
        folder = self._query_folder(query, self._plain_error)
        if folder is None:
            return
        base = (query.get("base") or [""])[0].strip()
        if not base or len(base) > 200 or any(ch in base for ch in "/\\\0"):
            self._plain_error(400, "bad model name")
            return
        page = render_family_page(folder, base, encode_folder)
        if page is None:
            self._plain_error(404, "model not found")
            return
        self._send(200, "text/html; charset=utf-8", page.encode("utf-8"))

    def _scad_text(self, query: dict) -> None:
        """Source text of one ``.scad`` file that sits directly in ``folder``."""
        folder = self._query_folder(query, self._text_error)
        if folder is None:
            return
        name = (query.get("name") or [""])[0]
        if not name or Path(name).name != name or not name.lower().endswith(".scad"):
            self._text_error(400, "bad file name")
            return
        target = (folder / name).resolve()
        if not is_under(target, folder) or not target.is_file():
            self._text_error(404, "source not found")
            return
        try:
            if target.stat().st_size > MAX_SCAD_BYTES:
                self._text_error(413, "source too large")
                return
            text = target.read_text(encoding="utf-8", errors="replace")
        except OSError:
            self._text_error(500, "source unreadable")
            return
        self._send(200, "text/plain; charset=utf-8", text.encode("utf-8"))

    def _gallery_file(self, rest: str, query: dict) -> None:
        token, _, rel = rest.partition("/")
        if not token:
            self._plain_error(404, "not found")
            return
        folder = self._folder(token, self._plain_error)
        if folder is None:
            return
        rel = urllib.parse.unquote(rel) or "index.html"
        if rel == "viewer.html":
            self._file(VIEWER_HTML)
            return
        if rel == "model.stl":
            names = query.get("name") or []
            if not names:
                self._plain_error(400, "model name missing")
                return
            model = (folder / Path(names[0]).name).resolve()
            if model.suffix.lower() != ".stl" or not model.is_file() or not is_under(model, folder):
                self._plain_error(404, "model not found")
                return
            self._file(model)
            return
        try:
            target = (folder / rel).resolve()
        except (OSError, ValueError):
            self._plain_error(404, "not found")
            return
        if not is_under(target, folder) or not target.is_file():
            self._plain_error(404, "not found")
            return
        self._file(target)


def serve(port: int = 0) -> int:
    setup_logging()
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        if port and _health(port):
            return 0
        raise
    server.daemon_threads = True
    server.last_request = time.monotonic()
    port = server.server_port
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "app": "scad-gallery",
        "pid": os.getpid(),
        "port": port,
        "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    tmp = STATE_PATH.with_name(f".{STATE_PATH.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, STATE_PATH)

    def watchdog() -> None:
        while True:
            time.sleep(30)
            if time.monotonic() - server.last_request > IDLE_SECONDS:
                LOG.info("gallery server idle; stopping")
                server.shutdown()
                return

    threading.Thread(target=watchdog, daemon=True).start()
    LOG.info("gallery server on 127.0.0.1:%s", port)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        try:
            current = read_state()
            if int(current.get("pid") or 0) == os.getpid():
                STATE_PATH.unlink(missing_ok=True)
        except OSError:
            pass
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--serve" in args:
        port = 0
        if "--port" in args:
            try:
                port = int(args[args.index("--port") + 1])
            except (IndexError, ValueError):
                port = 0
        return serve(port)
    if len(args) == 1:
        return 0 if open_gallery_page(Path(args[0])) else 1
    print("usage: gallery_server.py --serve [--port N] | <index.html>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
