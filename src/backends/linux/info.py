"""Facts and start-up hooks that differ on Linux."""

from pathlib import Path

from . import desktop_entry

NAME = "linux"

# KDE does not say where the panel is, so the taskbar edge and thickness are
# settings the user enters.
DETECTS_TASKBAR = False

# Chromium flags were measured to make no difference here.
DEFAULT_LIMIT_BROWSER_MEMORY = False

# Python's own certificate list works on Linux.
USES_TRUSTSTORE = False


def configure_app(app):
    """Called once per process, right after QApplication exists."""

    # KDE delivers global shortcuts and groups windows by this name.
    app.setDesktopFileName(desktop_entry.COMPONENT_NAME)


def on_tray_start(exec_path, icon_path):
    """Called by the tray process on start: keep the menu entry current."""

    desktop_entry.ensure(exec_path=exec_path, icon_path=icon_path)


def migrate_legacy_entries():
    """Remove the menu entry the old name wrote (see migrate.py)."""

    desktop_entry.remove_legacy()
