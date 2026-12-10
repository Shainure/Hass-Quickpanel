"""Start HASS Quickpanel when the user logs in (XDG autostart).

Writes or removes ~/.config/autostart/hass_quickpanel.desktop. Lives
outside the repo; the Settings checkbox is the only switch.
"""

import os
from pathlib import Path


AUTOSTART_DIR = (
    Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    / "autostart"
)

AUTOSTART_PATH = AUTOSTART_DIR / "hass_quickpanel.desktop"

# The entry the old name wrote (see migrate_legacy).
LEGACY_PATH = AUTOSTART_DIR / "hass_companion.desktop"


def is_enabled():

    return AUTOSTART_PATH.exists()


def set_enabled(enabled, exec_path, icon_path):

    if not enabled:

        AUTOSTART_PATH.unlink(missing_ok=True)
        return

    AUTOSTART_PATH.parent.mkdir(parents=True, exist_ok=True)

    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=HASS Quickpanel\n"
        "Comment=Home Assistant companion panel and shortcuts\n"
        f"Exec={exec_path}\n"
        f"Icon={icon_path}\n"
        "Terminal=false\n"
        "NoDisplay=true\n"
        "X-KDE-autostart-after=panel\n"
    )

    if not AUTOSTART_PATH.exists() or AUTOSTART_PATH.read_text() != content:
        AUTOSTART_PATH.write_text(content)


def migrate_legacy(exec_path, icon_path):
    """Move an autostart entry the old name wrote to the new name.

    Keeps it enabled if it was, with the current launcher path.
    """

    if not LEGACY_PATH.exists():
        return

    set_enabled(True, exec_path, icon_path)

    LEGACY_PATH.unlink(missing_ok=True)
