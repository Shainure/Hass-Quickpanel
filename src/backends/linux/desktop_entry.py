"""Writes the .desktop file that KDE needs to deliver global shortcuts.

Lives in ~/.local/share/applications, outside the repo. The file name
is the application's menu entry (the app ID).
"""

import os
from pathlib import Path

COMPONENT_NAME = "hass_quickpanel.desktop"

# Written by earlier versions under the old name.
LEGACY_NAME = "hass_companion.desktop"


DESKTOP_DIR = (
    Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    / "applications"
)

DESKTOP_PATH = DESKTOP_DIR / COMPONENT_NAME

# A system package installs its own entry here. Then the per-user copy is
# not written, so the menu has one entry and it points at the package.
SYSTEM_PATH = Path("/usr/share") / "applications" / COMPONENT_NAME

LEGACY_PATH = DESKTOP_DIR / LEGACY_NAME


def ensure(exec_path, icon_path):

    if SYSTEM_PATH.exists():
        return

    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=HASS Quickpanel\n"
        "Comment=Home Assistant companion panel and shortcuts\n"
        f"Exec={exec_path}\n"
        f"Icon={icon_path}\n"
        "Terminal=false\n"
        "StartupNotify=false\n"
        "Categories=Network;Utility;\n"
    )

    if DESKTOP_PATH.exists() and DESKTOP_PATH.read_text() == content:
        return

    DESKTOP_DIR.mkdir(parents=True, exist_ok=True)

    DESKTOP_PATH.write_text(content)


def remove_legacy():

    LEGACY_PATH.unlink(missing_ok=True)
