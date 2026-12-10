"""The parts of HASS Quickpanel that differ between operating systems.

The rest of the code (the tray process, the panel process, Settings, the
Home Assistant client) is shared and only talks to the modules below. Each
of the two backends, linux/ and windows/, provides the same names:

    paths          CONFIG_DIR, CACHE_DIR
    hotkeys        Hotkeys(on_run, on_session_restart=None) with apply(bindings)
                   and unload(); reserved_reason(keys); external_owners(keys)
    tray           TrayItem(item_id, title, icon_path) with the signals
                   activated(x, y), secondary_activated(x, y) and
                   context_requested(x, y); notify(title, text) shows a
                   desktop notice
    window         configure_window(qwindow, screen, left_margin, top_margin,
                   on_demand_keyboard); PANEL_FLAGS and MENU_FLAGS;
                   allow_foreground();
                   kill_process_tree(pid)
    secret_store   available(), get_token(), set_token(token), delete_token(),
                   SecretStoreError, and the texts LABEL, FILE_LABEL and
                   UNAVAILABLE_HINT for Settings
    autostart      is_enabled(), set_enabled(enabled, exec_path, icon_path)
    info           NAME and a few flags and hooks (see the modules)

Only the backend for the running system is imported.
"""

import importlib
import sys

_SYSTEM = "windows" if sys.platform == "win32" else "linux"

_MODULES = {
    "autostart", "hotkeys", "info", "paths", "secret_store", "tray", "window",
}

NAME = _SYSTEM


def __getattr__(name):
    """Import a backend module the first time it is used.

    "from backends import window" then loads only that module, and only for
    the running system (loading the Linux window module needs the native
    bridge to be built, for example).
    """

    if name in _MODULES:

        module = importlib.import_module(f"{__name__}.{_SYSTEM}.{name}")

        globals()[name] = module

        return module

    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
