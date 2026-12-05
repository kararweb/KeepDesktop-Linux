"""Configuration and persistent state management for KeepDesktop (Linux)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

APP_NAME = "KeepDesktop"
APP_VERSION = "1.0.0-linux"
GITHUB_REPO = "LukeCGG/Keep-Desktop"  # upstream reference

# XDG paths
XDG_CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
XDG_DATA_HOME = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
XDG_CACHE_HOME = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))

DATA_DIR = XDG_DATA_HOME / "keepdesktop"
CONFIG_DIR = XDG_CONFIG_HOME / "keepdesktop"
CONFIG_FILE = CONFIG_DIR / "config.json"
TOKEN_FILE = CONFIG_DIR / "keep_token.dat"
POSITIONS_FILE = DATA_DIR / "positions.json"
NOTES_FILE = DATA_DIR / "notes.json"
VISIBILITY_FILE = DATA_DIR / "visibility.json"
AUTOSTART_DIR = XDG_CONFIG_HOME / "autostart"
AUTOSTART_FILE = AUTOSTART_DIR / "keepdesktop.desktop"

# Google Keep note colors (same names as gkeepapi ColorValue)
KEEP_COLORS = {
    "White": "#FFFFFF",
    "Red": "#F28B82",
    "Orange": "#FBBC04",
    "Yellow": "#FFF475",
    "Green": "#CCFF90",
    "Teal": "#A7FFEB",
    "Blue": "#CBF0F8",
    "DarkBlue": "#AECBFA",
    "Purple": "#D7AEFB",
    "Pink": "#FDCFE8",
    "Brown": "#E6C9A8",
    "Gray": "#E8EAED",
}

# Dark variants (local-only rendering)
KEEP_COLORS_DARK = {
    "White": "#3C4043",
    "Red": "#5C2B29",
    "Orange": "#614A19",
    "Yellow": "#635D19",
    "Green": "#345920",
    "Teal": "#16504B",
    "Blue": "#2D555E",
    "DarkBlue": "#1E3A5F",
    "Purple": "#42275E",
    "Pink": "#5B2245",
    "Brown": "#442F19",
    "Gray": "#3C3F43",
}

DEFAULT_WIDTH = 280
DEFAULT_HEIGHT = 320
MIN_WIDTH = 200
MIN_HEIGHT = 140
SYNC_INTERVAL_MS = 30_000


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)


def load_json(path: Path, default=None):
    if default is None:
        default = {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return default


def save_json(path: Path, data) -> None:
    ensure_dirs()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def load_config() -> dict:
    defaults = {
        "sync_enabled": False,
        "autostart": False,
        "always_on_top": False,
        "opacity": 0.96,
        "font_scale": 1.0,
        "email": "",
    }
    saved = load_json(CONFIG_FILE, {})
    if not isinstance(saved, dict):
        saved = {}
    return {**defaults, **saved}


def save_config(cfg: dict) -> None:
    save_json(CONFIG_FILE, cfg)


def load_positions() -> dict:
    data = load_json(POSITIONS_FILE, {})
    return data if isinstance(data, dict) else {}


def save_positions(positions: dict) -> None:
    save_json(POSITIONS_FILE, positions)


def get_position(note_id: str):
    return load_positions().get(note_id)


def set_position(note_id: str, x: int, y: int, w: int, h: int, pinned=None) -> None:
    positions = load_positions()
    entry = positions.get(note_id, {}) or {}
    entry.update({"x": int(x), "y": int(y), "w": int(w), "h": int(h)})
    if pinned is not None:
        entry["pinned"] = bool(pinned)
    positions[note_id] = entry
    save_positions(positions)


def remove_position(note_id: str) -> None:
    positions = load_positions()
    if note_id in positions:
        positions.pop(note_id, None)
        save_positions(positions)


def load_visibility() -> dict:
    data = load_json(VISIBILITY_FILE, {})
    return data if isinstance(data, dict) else {}


def save_visibility(data: dict) -> None:
    save_json(VISIBILITY_FILE, data)


def get_note_visible(note_id: str) -> bool:
    return bool(load_visibility().get(note_id, True))


def set_note_visible(note_id: str, visible: bool) -> None:
    vis = load_visibility()
    vis[note_id] = bool(visible)
    save_visibility(vis)


# --- Token ---

def save_token(token: str) -> None:
    ensure_dirs()
    TOKEN_FILE.write_text(token.strip(), encoding="utf-8")
    try:
        os.chmod(TOKEN_FILE, 0o600)
    except OSError:
        pass


def load_token() -> str | None:
    try:
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
        return token or None
    except (FileNotFoundError, OSError):
        return None


def clear_token() -> None:
    try:
        TOKEN_FILE.unlink()
    except FileNotFoundError:
        pass


# --- Autostart (Linux XDG) ---

def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _quote_exec_arg(value: str) -> str:
    # Desktop Entry Exec quoting uses double quotes; escape backslashes/quotes.
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _autostart_exec() -> tuple[str, str | None]:
    """Return (Exec command, working directory or None).

    Prefers an installed ``keepdesktop`` launcher, otherwise runs the
    project's venv interpreter with ``-m keepdesktop``. The project path
    may contain spaces, so arguments are double-quoted per the XDG spec.
    """
    exe = shutil_which("keepdesktop")
    if exe:
        return _quote_exec_arg(exe), None

    root = _project_root()
    venv_py = root / ".venv" / "bin" / "python"
    python = str(venv_py) if venv_py.exists() else sys.executable
    return f"{_quote_exec_arg(python)} -m keepdesktop", str(root)


def shutil_which(name: str) -> str | None:
    import shutil
    return shutil.which(name)


def is_autostart_enabled() -> bool:
    return AUTOSTART_FILE.exists()


def set_autostart(enabled: bool) -> bool:
    if not enabled:
        try:
            AUTOSTART_FILE.unlink()
        except FileNotFoundError:
            pass
        return True

    AUTOSTART_DIR.mkdir(parents=True, exist_ok=True)
    exec_cmd, workdir = _autostart_exec()
    path_line = f"Path={workdir}\n" if workdir else ""
    content = f"""[Desktop Entry]
Type=Application
Name=KeepDesktop
Comment=Google Keep sticky notes on desktop
Exec={exec_cmd}
{path_line}Icon=keepdesktop
Terminal=false
X-GNOME-Autostart-enabled=true
Categories=Utility;
"""
    try:
        AUTOSTART_FILE.write_text(content, encoding="utf-8")
    except OSError:
        return False
    return True
