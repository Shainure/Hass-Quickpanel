"""Shared set-up for the tests: puts src/ on the path and keeps Qt headless."""

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# Tests must never read or write the real settings, cache or login data.
# The per-user folders are read at import time, so they are pointed at a
# scratch folder before any app module is imported.
_SCRATCH = tempfile.mkdtemp(prefix="hass-quickpanel-tests-")
atexit.register(shutil.rmtree, _SCRATCH, ignore_errors=True)

for _variable in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME"):
    os.environ[_variable] = str(Path(_SCRATCH) / _variable.lower())

os.environ["APPDATA"] = str(Path(_SCRATCH) / "appdata")
os.environ["LOCALAPPDATA"] = str(Path(_SCRATCH) / "localappdata")

SRC = Path(__file__).resolve().parent.parent / "src"

if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


_app = None


def qt_app():
    """One QGuiApplication for the whole run (some Qt classes need one)."""

    global _app

    # QApplication (not QGuiApplication): widgets need it, and it is a
    # QGuiApplication too, so tests that only need Qt core still work.
    from PySide6.QtWidgets import QApplication

    if _app is None:
        _app = QApplication.instance() or QApplication([])

    return _app
