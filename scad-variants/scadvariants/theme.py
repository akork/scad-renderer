from __future__ import annotations

import json
from pathlib import Path

from .paths import app_root

_THEME = app_root() / "scad-drop" / "theme.json"


def _load() -> dict[str, str]:
    try:
        data = json.loads(_THEME.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


_DATA = _load()
ACCENT = str(_DATA.get("accent") or "#0E8F93")
ACCENT_DARK = str(_DATA.get("accent_dark") or "#0A6E71")
ACCENT_SOFT = str(_DATA.get("accent_soft") or "#D7F4F4")
