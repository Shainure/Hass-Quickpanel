"""Bindings whose entity Home Assistant does not have are kept, and marked."""

import unittest

import helpers

helpers.qt_app()

from test_settings_transfer import make_dialog  # noqa: E402
from settings_dialog import MISSING_TIP  # noqa: E402


class MissingEntityRows(unittest.TestCase):

    def setUp(self):

        self.dialog, _saved = make_dialog()
        self.reported = []
        self.dialog._on_entities = self.reported.append

    def _names(self):

        return [
            self.dialog.table.item(row, 0).text()
            for row in range(self.dialog.table.rowCount())
        ]

    def test_rows_are_not_marked_before_any_load(self):

        self.assertFalse(any("⚠" in name for name in self._names()))

    def test_an_entity_home_assistant_lacks_is_marked_and_kept(self):

        self.dialog._on_loaded([
            {"entity_id": "light.kitchen", "name": "Kitchen", "domain": "light"},
        ])

        names = self._names()
        self.assertEqual(len(names), 2)

        kitchen, fan = names
        self.assertNotIn("⚠", kitchen)
        self.assertIn("⚠", fan)
        self.assertIn("switch.fan", fan)
        self.assertEqual(self.dialog.table.item(1, 0).toolTip(), MISSING_TIP)

        # The binding stays in the form, so Save keeps it.
        self.assertEqual(len(self.dialog._bindings), 2)

    def test_the_status_line_counts_the_missing_shortcuts(self):

        self.dialog._on_loaded([
            {"entity_id": "light.kitchen", "name": "Kitchen", "domain": "light"},
        ])

        self.assertIn("1 shortcut(s)", self.dialog.status.text())

    def test_home_assistant_is_told_which_entities_exist(self):

        self.dialog._on_loaded([
            {"entity_id": "light.kitchen", "name": "Kitchen", "domain": "light"},
        ])

        self.assertEqual(self.reported, [{"light.kitchen"}])


if __name__ == "__main__":
    unittest.main()
