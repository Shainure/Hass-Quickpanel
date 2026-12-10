"""Per-user folders on Windows.

Settings go in %APPDATA% (roaming), caches and logs in %LOCALAPPDATA%, and
browser login data in a "data" folder beside the cache. All are private to
the signed-in user by default.

The LEGACY_ names are where earlier versions (named "HASS Companion")
kept their files; the migration (src/migrate.py) moves them once.
"""

import os
from pathlib import Path


def _folder(variable, fallback):

    value = os.environ.get(variable)

    return Path(value) if value else Path.home() / fallback


_CONFIG_BASE = _folder("APPDATA", "AppData/Roaming")

_LOCAL_BASE = _folder("LOCALAPPDATA", "AppData/Local")

CONFIG_DIR = _CONFIG_BASE / "hass-quickpanel"

CACHE_DIR = _LOCAL_BASE / "hass-quickpanel"

DATA_DIR = _LOCAL_BASE / "hass-quickpanel" / "data"

LEGACY_CONFIG_DIR = _CONFIG_BASE / "hass-companion"

LEGACY_CACHE_DIR = _LOCAL_BASE / "hass-companion"

# Windows keeps QSettings in the registry, so there is no file to move.
LEGACY_SETTINGS_FILE = None

LEGACY_QT_ROOTS = [
    _CONFIG_BASE / "HASS Companion",
    _LOCAL_BASE / "HASS Companion",
]

# Qt chose the roaming or the local folder for browser data, depending on
# the version, so both are checked.
# The old name's Qt cache, if any, is in LEGACY_QT_ROOTS (browser data).
LEGACY_QT_CACHE_ROOTS = []

LEGACY_WEB_DATA_DIRS = [
    _CONFIG_BASE / "HASS Companion" / "HASS Companion" / "webengine",
    _LOCAL_BASE / "HASS Companion" / "HASS Companion" / "webengine",
]
