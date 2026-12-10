"""Per-user folders on Linux (XDG).

One folder per kind: settings, cache and login data. The LEGACY_ names
are where earlier versions (named "HASS Companion") kept their files; the
migration (src/migrate.py) moves them to the new folders once.
"""

import os
from pathlib import Path


_HOME = Path.home()

_CONFIG_BASE = Path(os.environ.get("XDG_CONFIG_HOME", _HOME / ".config"))
_CACHE_BASE = Path(os.environ.get("XDG_CACHE_HOME", _HOME / ".cache"))
_DATA_BASE = Path(os.environ.get("XDG_DATA_HOME", _HOME / ".local" / "share"))

CONFIG_DIR = _CONFIG_BASE / "hass-quickpanel"

CACHE_DIR = _CACHE_BASE / "hass-quickpanel"

DATA_DIR = _DATA_BASE / "hass-quickpanel"

LEGACY_CONFIG_DIR = _CONFIG_BASE / "hass-companion"

LEGACY_CACHE_DIR = _CACHE_BASE / "hass-companion"

# Qt's own folders from the old name: QSettings file and browser data.
LEGACY_SETTINGS_FILE = _CONFIG_BASE / "HASS Companion" / "HASS Companion.conf"

LEGACY_QT_ROOTS = [
    _CONFIG_BASE / "HASS Companion",
    _CACHE_BASE / "HASS Companion",
    _DATA_BASE / "HASS Companion",
]

# Qt's HTTP cache from the old name. Disposable.
LEGACY_QT_CACHE_ROOTS = [_CACHE_BASE / "HASS Companion"]

LEGACY_WEB_DATA_DIRS = [
    _DATA_BASE / "HASS Companion" / "HASS Companion" / "webengine",
]
