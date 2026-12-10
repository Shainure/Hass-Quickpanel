"""Creates the Start Menu entry for HASS Quickpanel, with its icon.

Run by install.cmd with the virtual environment's Python. Everything here
is optional: if it fails, the app still works from hass-quickpanel.cmd.
"""

import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]

SVG = ROOT / "assets" / "hass-quickpanel.svg"

CACHE_DIR = Path(os.environ["LOCALAPPDATA"]) / "hass-quickpanel"

ICON = CACHE_DIR / "hass-quickpanel.ico"

START_MENU = (
    Path(os.environ["APPDATA"])
    / "Microsoft" / "Windows" / "Start Menu" / "Programs"
)

SHORTCUT = START_MENU / "HASS Quickpanel.lnk"

# The entry the old name created; removed when the new one is made.
LEGACY_SHORTCUT = START_MENU / "HASS Companion.lnk"

# Values are passed in the environment, so no path needs quoting.
POWERSHELL = """
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($env:HC_LINK)
$link.TargetPath = $env:HC_TARGET
$link.Arguments = '"' + $env:HC_SCRIPT + '"'
$link.WorkingDirectory = $env:HC_FOLDER
$link.IconLocation = $env:HC_ICON
$link.Description = 'Home Assistant companion panel and shortcuts'
$link.Save()
"""


def make_icon(target=None):
    """Render the bundled SVG to an .ico. Returns True when it worked.

    The installer passes its own target; by default the icon goes to the
    cache folder, where the Start Menu entry from install.cmd reads it.
    """

    target = Path(target) if target else ICON

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    renderer = QSvgRenderer(str(SVG))

    if not renderer.isValid():
        return False

    image = QImage(256, 256, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)

    painter = QPainter(image)
    renderer.render(painter)
    painter.end()

    target.parent.mkdir(parents=True, exist_ok=True)

    return image.save(str(target))


def make_shortcut(with_icon):

    pythonw = ROOT / ".venv" / "Scripts" / "pythonw.exe"

    environment = dict(
        os.environ,
        HC_LINK=str(SHORTCUT),
        HC_TARGET=str(pythonw),
        HC_SCRIPT=str(ROOT / "src" / "main.py"),
        HC_FOLDER=str(ROOT),
        HC_ICON=str(ICON if with_icon else pythonw),
    )

    SHORTCUT.parent.mkdir(parents=True, exist_ok=True)

    LEGACY_SHORTCUT.unlink(missing_ok=True)

    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
         "-Command", POWERSHELL],
        env=environment,
        check=True,
        timeout=60,
    )


def main():

    try:
        with_icon = make_icon()
    except Exception as exc:
        print(f"Icon skipped: {exc}")
        with_icon = False

    try:
        make_shortcut(with_icon)
    except Exception as exc:
        print(f"Start Menu entry skipped: {exc}")
        return 1

    print(f"Start Menu entry created: {SHORTCUT.stem}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
