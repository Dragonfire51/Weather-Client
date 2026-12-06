"""Filesystem layout, frozen-aware.

Running from source everything lives next to the package. Running as a
PyInstaller one-file ``.exe`` the read-only resources (icons, selectors) are
unpacked into a temporary ``sys._MEIPASS`` directory that is deleted on exit,
so writable state (settings, logs) must live in the user profile instead.
"""

from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path

APP_NAME = "WeatherChannelDesktop"


def is_frozen() -> bool:
    """True when running from a PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    """Directory holding read-only bundled resources (icons, config)."""
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        return Path(bundled)
    return Path(__file__).resolve().parent


def data_dir() -> Path:
    """Directory for writable state (settings, logs, HTML snapshots)."""
    if is_frozen():
        base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
        if base:
            return Path(base) / APP_NAME
        return Path.home() / f".{APP_NAME.lower()}"
    return Path(__file__).resolve().parent


RESOURCE_DIR = resource_dir()
DATA_DIR = data_dir()

BUNDLED_CONFIG_PATH = RESOURCE_DIR / "config" / "selectors.json"
USER_CONFIG_PATH = DATA_DIR / "config" / "selectors.json"
DEFAULT_LOG_DIR = DATA_DIR / "logs"
SETTINGS_PATH = DATA_DIR / "config" / "user_settings.json"
ICON_DIR = RESOURCE_DIR / "icons"


def resolve_config_path() -> Path:
    """Prefer the user-editable selector registry, fall back to the bundle.

    When a critical-change report tells you a selector moved, editing the copy
    under the data directory is enough: no rebuild required.
    """
    if USER_CONFIG_PATH.exists():
        return USER_CONFIG_PATH
    return BUNDLED_CONFIG_PATH


def merge_selector_configs(user: dict, bundled: dict) -> dict:
    """Upgrade ``user`` with the registry shipped in ``bundled``.

    Pages present in both copies are replaced wholesale so renamed anchors
    (``DynamicMap`` -> ``RadarDriver``) do not linger as stale entries. Pages
    that only exist in the user copy are kept.
    """
    merged = copy.deepcopy(user)
    for key, value in bundled.items():
        if key != "pages":
            merged[key] = copy.deepcopy(value)
    pages = merged.setdefault("pages", {})
    for page, page_config in bundled.get("pages", {}).items():
        pages[page] = copy.deepcopy(page_config)
    return merged


def _backup_user_config() -> Path | None:
    if not USER_CONFIG_PATH.exists():
        return None
    backup = USER_CONFIG_PATH.with_suffix(USER_CONFIG_PATH.suffix + ".bak")
    backup.write_bytes(USER_CONFIG_PATH.read_bytes())
    return backup


def sync_user_config() -> Path | None:
    """Seed the writable registry, or upgrade it when the bundle is newer.

    An older ``%APPDATA%`` copy is replaced by the bundled registry (a
    ``selectors.json.bak`` backup is kept). A registry whose ``version`` is
    equal or newer is left untouched so user repairs survive upgrades.
    """
    if not BUNDLED_CONFIG_PATH.exists():
        return None
    USER_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not USER_CONFIG_PATH.exists():
        USER_CONFIG_PATH.write_bytes(BUNDLED_CONFIG_PATH.read_bytes())
        return USER_CONFIG_PATH

    try:
        user = json.loads(USER_CONFIG_PATH.read_text(encoding="utf-8"))
        bundled = json.loads(BUNDLED_CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        _backup_user_config()
        USER_CONFIG_PATH.write_bytes(BUNDLED_CONFIG_PATH.read_bytes())
        return USER_CONFIG_PATH

    try:
        user_version = int(user.get("version", 0))
        bundled_version = int(bundled.get("version", 0))
    except (TypeError, ValueError):
        user_version, bundled_version = 0, 1

    if bundled_version <= user_version:
        return None

    _backup_user_config()
    USER_CONFIG_PATH.write_text(
        json.dumps(merge_selector_configs(user, bundled), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return USER_CONFIG_PATH


def seed_user_config() -> Path | None:
    """Backward-compatible alias for :func:`sync_user_config`."""
    return sync_user_config()


DEFAULT_CONFIG_PATH = resolve_config_path()
