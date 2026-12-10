"""Backups taken before a restore: token-free, the newest kept, and per-shortcut ticks."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import helpers

helpers.qt_app()

import config  # noqa: E402
import config_transfer as ct  # noqa: E402
from test_settings_transfer import TOKEN, document, make_dialog  # noqa: E402


class WriteBackup(unittest.TestCase):

    def setUp(self):

        self._tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self._tmp.name) / "backups"
        self.state = config.default_config()
        self.state["token"] = TOKEN
        self.state["ha_url"] = "https://ha.example"
        self.state["bindings"] = [
            {"entity": "light.kitchen", "action": "toggle", "keys": "Ctrl+Alt+1",
             "name": "Kitchen", "enabled": True},
        ]

    def tearDown(self):
        self._tmp.cleanup()

    def test_the_backup_is_an_export_without_the_token(self):

        path = ct.write_backup(self.state, "Linux", self.folder, datetime(2026, 1, 1))

        text = path.read_text(encoding="utf-8")
        self.assertNotIn(TOKEN, text)
        self.assertEqual(json.loads(text)["format"], ct.FORMAT)

    def test_only_the_newest_backups_are_kept(self):

        start = datetime(2026, 1, 1, 12)

        for minute in range(12):
            ct.write_backup(self.state, "Linux", self.folder,
                            start + timedelta(minutes=minute), keep=10)

        names = sorted(p.name for p in self.folder.glob("*.json"))
        self.assertEqual(len(names), 10)
        joined = "".join(names)
        self.assertNotIn("20260101-120000", joined)  # the two oldest are gone
        self.assertNotIn("20260101-120100", joined)
        self.assertIn("20260101-120200", joined)     # the newest one is kept


class PerShortcutTicks(unittest.TestCase):

    def setUp(self):

        self.dialog, _saved = make_dialog()

    def test_ticked_shortcuts_only_are_restored(self):

        parsed = document({"shortcuts": [
            {"entity": "light.hall", "action": "toggle", "keys": "Ctrl+Alt+6",
             "name": "Hall", "enabled": True},
            {"entity": "light.den", "action": "toggle", "keys": "Ctrl+Alt+9",
             "name": "Den", "enabled": True},
        ]})

        self.dialog.apply_imported(parsed, {"shortcuts"}, override=False, picked=[1])

        entities = [b["entity"] for b in self.dialog._bindings]
        self.assertIn("light.den", entities)
        self.assertNotIn("light.hall", entities)


if __name__ == "__main__":
    unittest.main()


class RestoreKeepsTheToken(unittest.TestCase):

    def test_a_restore_does_not_change_the_token_field(self):

        dialog, _saved = make_dialog()
        before = dialog.token_edit.text()

        parsed = document({
            "connection": {"ha_url": "https://other.example", "follow_redirects": False},
            "shortcuts": [{"entity": "light.den", "action": "toggle", "keys": "Ctrl+Alt+9",
                           "name": "Den", "enabled": True}],
            "panel_size": {"width": 800, "height": 600},
        })
        dialog.apply_imported(parsed, {"connection", "shortcuts", "panel_size"}, override=True)

        self.assertEqual(dialog.token_edit.text(), before)
        self.assertEqual(before, TOKEN)
