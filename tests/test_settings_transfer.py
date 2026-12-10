"""The Settings window applies imports to its form only, and never leaks the token."""

import json
import unittest
from unittest import mock

import helpers

helpers.qt_app()

import config  # noqa: E402
import config_transfer as ct  # noqa: E402
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from settings_dialog import SettingsDialog  # noqa: E402

TOKEN = "SECRET-TOKEN-do-not-export"


def make_dialog():

    settings = config.default_config()
    settings["ha_url"] = ""  # no URL means no entity load (no network)
    settings["token"] = TOKEN
    settings["token_storage"] = "file"
    settings["bindings"] = [
        {"entity": "light.kitchen", "action": "toggle", "keys": "Ctrl+Alt+1",
         "name": "Kitchen", "enabled": True},
        {"entity": "switch.fan", "action": "toggle", "keys": "Ctrl+Alt+2",
         "name": "Fan", "enabled": True},
    ]

    saved = []

    dialog = SettingsDialog(settings, saved.append)

    return dialog, saved


def document(sections):

    return ct.parse_import(
        json.dumps({"format": ct.FORMAT, "version": 1, "sections": sections}),
        lambda keys: None,
        lambda keys: None,
    )


class ImportIntoFormTests(unittest.TestCase):

    def setUp(self):

        self.dialog, self.saved = make_dialog()

        # Message boxes would block the test; answer "No" to redirects.
        patches = [
            mock.patch("settings_dialog.QMessageBox.warning",
                       return_value=QMessageBox.StandardButton.No),
            mock.patch("settings_dialog.QMessageBox.information",
                       return_value=QMessageBox.StandardButton.Ok),
        ]

        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_append_keeps_existing_shortcuts_and_skips_duplicates(self):

        parsed = document({"shortcuts": [
            {"entity": "light.kitchen", "action": "toggle", "keys": "Ctrl+Alt+5",
             "name": "Kitchen", "enabled": True},
            {"entity": "light.den", "action": "toggle", "keys": "Ctrl+Alt+2",
             "name": "Den", "enabled": True},
            {"entity": "light.hall", "action": "toggle", "keys": "Ctrl+Alt+6",
             "name": "Hall", "enabled": True},
        ]})

        self.dialog.apply_imported(parsed, {"shortcuts"}, override=False)

        by_entity = {b["entity"]: b["keys"] for b in self.dialog._bindings}

        self.assertEqual(by_entity["light.kitchen"], "Ctrl+Alt+1")  # duplicate: kept as it was
        self.assertEqual(by_entity["switch.fan"], "Ctrl+Alt+2")     # not in the file: kept
        self.assertNotIn("light.den", by_entity)                    # keys in use: skipped
        self.assertEqual(by_entity["light.hall"], "Ctrl+Alt+6")     # new: added
        self.assertEqual(len(self.dialog._bindings), 3)             # no duplicate rows

    def test_append_never_adds_a_second_shortcut_for_the_same_action(self):

        parsed = document({"shortcuts": [
            {"entity": "light.kitchen", "action": "toggle", "keys": "Ctrl+Alt+7",
             "name": "Kitchen", "enabled": True},
        ]})

        self.dialog.apply_imported(parsed, {"shortcuts"}, override=False)

        kitchen = [b for b in self.dialog._bindings if b["entity"] == "light.kitchen"]
        self.assertEqual([b["keys"] for b in kitchen], ["Ctrl+Alt+1"])

    def test_override_drops_shortcuts_not_in_the_file(self):

        parsed = document({"shortcuts": [
            {"entity": "light.den", "action": "toggle", "keys": "Ctrl+Alt+9",
             "name": "Den", "enabled": True},
        ]})

        self.dialog.apply_imported(parsed, {"shortcuts"}, override=True)

        self.assertEqual([b["entity"] for b in self.dialog._bindings], ["light.den"])

    def test_import_does_not_save_and_marks_the_form_changed(self):

        parsed = document({"panel_size": {"width": 1000, "height": 700}})

        self.assertFalse(self.dialog.save_button.isEnabled())

        self.dialog.apply_imported(parsed, {"panel_size"}, override=False)

        self.assertEqual(self.saved, [])
        self.assertTrue(self.dialog.save_button.isEnabled())
        self.assertEqual(self.dialog.width_spin.value(), 1000)

    def test_token_is_never_changed_by_an_import(self):

        parsed = document({"connection": {"ha_url": "https://new.example", "follow_redirects": False},
                           "shortcuts": []})

        self.dialog.apply_imported(parsed, {"connection", "shortcuts"}, override=True)

        self.assertEqual(self.dialog._state()["token"], TOKEN)
        self.assertEqual(self.dialog.url_edit.text(), "https://new.example")

    def test_behaviour_and_size_are_applied(self):

        parsed = document({
            "behaviour": {"unload_when_hidden": True, "unload_delay": 12,
                          "shortcut_screen": "mouse",
                          "close_on_outside": {"tray": False}},
            # Within the file's limits but wider than the spin box allows.
            "panel_size": {"width": 9000, "height": 500},
        })

        self.dialog.apply_imported(parsed, {"behaviour", "panel_size"}, override=False)

        self.assertTrue(self.dialog.unload_check.isChecked())
        self.assertEqual(self.dialog.unload_delay.value(), 12)
        self.assertEqual(self.dialog.shortcut_screen.currentData(), "mouse")
        self.assertFalse(self.dialog.outside_tray.isChecked())
        # Clamped to the spin box's range instead of failing.
        self.assertEqual(self.dialog.width_spin.value(), self.dialog.width_spin.maximum())

    def test_unselected_sections_are_left_alone(self):

        parsed = document({
            "shortcuts": [{"entity": "light.den", "action": "toggle",
                           "keys": "Ctrl+Alt+9", "name": "Den", "enabled": True}],
            "panel_size": {"width": 1000, "height": 700},
        })

        before = self.dialog.width_spin.value()

        self.dialog.apply_imported(parsed, {"shortcuts"}, override=True)

        self.assertEqual(self.dialog.width_spin.value(), before)

    def test_redirects_in_an_import_still_ask_first(self):

        parsed = document({"connection": {"ha_url": "http://ha.example", "follow_redirects": True}})

        self.dialog.apply_imported(parsed, {"connection"}, override=False)

        # The question was answered "No", so redirects stay off.
        self.assertFalse(self.dialog.redirect_check.isChecked())


class ExportFromFormTests(unittest.TestCase):

    def test_export_of_the_form_has_no_token(self):

        dialog, _saved = make_dialog()

        document_out = ct.build_export(dialog._state(), list(ct.SECTIONS), "linux")

        self.assertNotIn(TOKEN, json.dumps(document_out))
        self.assertIn("shortcuts", document_out["sections"])


if __name__ == "__main__":
    unittest.main()
