"""Start HASS Quickpanel when the user signs in (HKCU Run key).

Writes or removes one value under
HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Run.
The Settings checkbox is the only switch.
"""

import sys
from pathlib import Path


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

VALUE_NAME = "HASS Quickpanel"

# Written by earlier versions under the old name (see migrate_legacy).
LEGACY_VALUE_NAME = "HASS Companion"

# src/main.py: this file is src/backends/windows/autostart.py.
MAIN_SCRIPT = Path(__file__).resolve().parents[2] / "main.py"


def _command():
    """pythonw.exe runs the app without a console window."""

    interpreter = Path(sys.executable).with_name("pythonw.exe")

    if not interpreter.exists():
        interpreter = Path(sys.executable)

    return f'"{interpreter}" "{MAIN_SCRIPT}"'


def is_enabled():

    import winreg

    try:

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, VALUE_NAME)

        return True

    except FileNotFoundError:
        return False


def set_enabled(enabled, exec_path=None, icon_path=None):

    import winreg

    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
    ) as key:

        if enabled:

            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, _command())

        else:

            try:
                winreg.DeleteValue(key, VALUE_NAME)
            except FileNotFoundError:
                pass


def migrate_legacy(exec_path=None, icon_path=None):
    """Move a Run entry the old name wrote to the new name, keeping it on."""

    import winreg

    try:

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:

            try:
                winreg.QueryValueEx(key, LEGACY_VALUE_NAME)
            except FileNotFoundError:
                return

            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, _command())
            winreg.DeleteValue(key, LEGACY_VALUE_NAME)

    except FileNotFoundError:
        return
