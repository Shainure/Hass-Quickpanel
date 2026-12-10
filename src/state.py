"""Window sizes and other small state, in one INI file in the settings folder.

Both the tray process and the panel process write here. Using an explicit
file (not the Qt organisation and application names) keeps the location
the same on Linux and Windows and under one folder name.
"""

from pathlib import Path

from PySide6.QtCore import QSettings

from backends import paths


STATE_FILE = paths.CONFIG_DIR / "state.ini"


def open_settings(path=None):
    """The state file. Only this function opens it; migrate.py passes the path it moves to."""

    target = Path(path) if path is not None else STATE_FILE

    target.parent.mkdir(parents=True, exist_ok=True)

    return QSettings(str(target), QSettings.Format.IniFormat)
