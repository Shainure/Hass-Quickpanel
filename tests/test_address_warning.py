"""A restore to another address warns first, and can clear the token."""

import json
import unittest

import helpers

helpers.qt_app()

import config_transfer as ct  # noqa: E402
from transfer_dialog import ImportDialog  # noqa: E402
from test_settings_transfer import TOKEN, make_dialog  # noqa: E402

SAVED_URL = "https://ha.example"


def parsed_with_url(url):

    document = {"format": ct.FORMAT, "version": 1, "sections": {
        "connection": {"ha_url": url, "follow_redirects": False},
        "shortcuts": [],
    }}

    return ct.parse_import(json.dumps(document), lambda keys: None, lambda keys: None)


class AddressWarning(unittest.TestCase):

    def test_a_different_address_with_a_token_warns_and_waits(self):

        dialog = ImportDialog(parsed_with_url("https://other.example"),
                              current_url=SAVED_URL, current_token=TOKEN)

        self.assertFalse(dialog.address_warning.isHidden())
        self.assertFalse(dialog.clear_box.isHidden())
        self.assertFalse(dialog.restore_button.isEnabled())

        for _ in range(3):
            dialog._tick()

        self.assertTrue(dialog.restore_button.isEnabled())
        self.assertEqual(dialog.restore_button.text(), "Restore")

    def test_the_same_address_does_not_warn(self):

        dialog = ImportDialog(parsed_with_url(SAVED_URL + "/"),
                              current_url=SAVED_URL, current_token=TOKEN)

        self.assertTrue(dialog.address_warning.isHidden())
        self.assertTrue(dialog.restore_button.isEnabled())

    def test_no_token_means_nothing_to_send_so_no_warning(self):

        dialog = ImportDialog(parsed_with_url("https://other.example"),
                              current_url=SAVED_URL, current_token="")

        self.assertTrue(dialog.address_warning.isHidden())
        self.assertTrue(dialog.restore_button.isEnabled())

    def test_unticking_the_connection_part_removes_the_warning(self):

        dialog = ImportDialog(parsed_with_url("https://other.example"),
                              current_url=SAVED_URL, current_token=TOKEN)

        dialog._boxes["connection"].setChecked(False)

        self.assertTrue(dialog.address_warning.isHidden())
        self.assertTrue(dialog.restore_button.isEnabled())

    def test_clear_token_empties_the_form_field(self):

        settings, _saved = make_dialog()
        parsed = parsed_with_url("https://other.example")

        settings.apply_imported(parsed, {"connection"}, override=False, clear_token=True)

        self.assertEqual(settings.token_edit.text(), "")

    def test_without_clear_the_token_stays(self):

        settings, _saved = make_dialog()
        parsed = parsed_with_url("https://other.example")

        settings.apply_imported(parsed, {"connection"}, override=False, clear_token=False)

        self.assertEqual(settings.token_edit.text(), TOKEN)


if __name__ == "__main__":
    unittest.main()
