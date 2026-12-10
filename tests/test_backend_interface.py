"""Both backends must offer the same names (see backends/__init__.py).

The files are read, not imported, so this runs on any system and needs
neither the native bridge nor the Windows libraries.
"""

import ast
import unittest
from pathlib import Path

import helpers

BACKENDS = helpers.SRC / "backends"

REQUIRED = {
    "paths": {"CONFIG_DIR", "CACHE_DIR"},
    "hotkeys": {"Hotkeys", "reserved_reason", "external_owners"},
    "tray": {"TrayItem", "notify"},
    "window": {
        "configure_window", "PANEL_FLAGS", "MENU_FLAGS", "allow_foreground",
        "kill_process_tree",
    },
    "secret_store": {
        "available", "get_token", "set_token", "delete_token",
        "SecretStoreError", "LABEL", "FILE_LABEL", "UNAVAILABLE_HINT",
    },
    "autostart": {"is_enabled", "set_enabled"},
    "info": {
        "NAME", "DETECTS_TASKBAR", "DEFAULT_LIMIT_BROWSER_MEMORY",
        "USES_TRUSTSTORE", "configure_app", "on_tray_start",
    },
}


def top_level_names(path):

    names = set()

    for node in ast.parse(Path(path).read_text()).body:

        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)

        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)

        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                names.add(alias.asname or alias.name.split(".")[0])

    return names


class Interface(unittest.TestCase):

    def test_each_backend_provides_every_name(self):

        for system in ("linux", "windows"):
            for module, required in REQUIRED.items():

                with self.subTest(system=system, module=module):
                    missing = required - top_level_names(
                        BACKENDS / system / f"{module}.py"
                    )
                    self.assertFalse(missing, f"{system}/{module}.py lacks {missing}")


if __name__ == "__main__":
    unittest.main()
