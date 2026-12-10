"""Import must survive bad files: broken parts are skipped and reported, and
the rest still imports. Export names carry the date and time."""

import datetime
import json
import pathlib
import unittest

from helpers import SRC  # noqa: F401  (puts src/ on the path)

import config_transfer as ct


def document(sections, **extra):
    body = {"format": ct.FORMAT, "version": 1, "exported_from": "linux",
            "sections": sections}
    body.update(extra)
    return json.dumps(body)


class MalformedParts(unittest.TestCase):

    def parse(self, text):
        return ct.parse_import(text, None, None)

    def test_unhashable_action_does_not_crash(self):
        for action in (["toggle"], {"x": 1}, 3):
            parsed = self.parse(document({"shortcuts": [
                {"entity": "light.a", "action": action, "keys": "Ctrl+Alt+1"},
            ]}))
            self.assertEqual(parsed.sections["shortcuts"], [])
            self.assertTrue(any("unknown action" in note for note in parsed.notes))

    def test_a_broken_part_is_skipped_and_the_others_import(self):
        parsed = self.parse(document({
            "connection": {"ha_url": "https://ha.example", "follow_redirects": False},
            "behaviour": ["not", "a", "dict"],
            "panel_size": {"width": 900, "height": 650},
        }))
        self.assertIn("connection", parsed.sections)
        self.assertIn("panel_size", parsed.sections)
        self.assertNotIn("behaviour", parsed.sections)
        self.assertTrue(parsed.notes)

    def test_a_part_that_still_fails_is_skipped_not_fatal(self):
        original = ct._section

        def broken(name, *args):
            if name == "panel_size":
                raise TypeError("simulated bug")
            return original(name, *args)

        ct._section = broken
        try:
            parsed = self.parse(document({
                "connection": {"ha_url": "https://ha.example"},
                "panel_size": {"width": 900, "height": 650},
            }))
        finally:
            ct._section = original

        self.assertIn("connection", parsed.sections)
        self.assertNotIn("panel_size", parsed.sections)
        self.assertTrue(any("could not be read" in note for note in parsed.notes))

    def test_unknown_keys_are_ignored_and_listed(self):
        parsed = self.parse(document({
            "behaviour": {"unload_delay": 30, "made_up_setting": True},
        }))
        self.assertEqual(parsed.sections["behaviour"], {"unload_delay": 30})
        self.assertTrue(any("made_up_setting" in note for note in parsed.notes))

    def test_a_token_in_the_file_is_ignored_and_reported(self):
        secret = "secret-token-value-123"
        parsed = self.parse(document({
            "connection": {"ha_url": "https://ha.example", "token": secret},
        }))
        self.assertNotIn(secret, json.dumps(parsed.sections))
        self.assertTrue(any("token in the file was ignored" in note for note in parsed.notes))

    def test_bad_value_types_are_skipped_with_notes(self):
        parsed = self.parse(document({
            "panel_size": {"width": "900", "height": None},
            "this_computer": {"taskbar_edge": ["top"], "target_screen": ["x"]},
            "behaviour": {"shortcut_screen": ["pinned"], "unload_delay": True},
        }))
        self.assertNotIn("panel_size", parsed.sections)
        self.assertEqual(parsed.sections["this_computer"], {})
        self.assertEqual(parsed.sections["behaviour"], {})
        self.assertGreaterEqual(len(parsed.notes), 5)


class FileReading(unittest.TestCase):

    def test_a_byte_order_mark_is_accepted(self):
        raw = ("﻿" + document({"panel_size": {"width": 800, "height": 600}})).encode("utf-8")
        parsed = self.parse_raw(raw)
        self.assertEqual(parsed.sections["panel_size"], {"width": 800, "height": 600})

    def test_a_json_error_names_the_line_and_column(self):
        text = '{\n  "format": "hass-quickpanel-settings",\n  "version": 1,,\n}'
        with self.assertRaises(ct.TransferError) as caught:
            ct.parse_import(text, None, None)
        self.assertIn("line 3", str(caught.exception))

    def test_a_file_that_is_not_utf8_is_refused_clearly(self):
        with self.assertRaises(ct.TransferError) as caught:
            ct.decode_file(b"\xff\xfe\x00bad")
        self.assertIn("UTF-8", str(caught.exception))

    def test_an_oversized_file_is_refused(self):
        with self.assertRaises(ct.TransferError):
            ct.decode_file(b" " * (ct.MAX_BYTES + 1))

    def parse_raw(self, raw):
        return ct.parse_import(ct.decode_file(raw), None, None)


class ExportNames(unittest.TestCase):

    def test_the_default_name_has_the_date_and_time(self):
        when = datetime.datetime(2026, 12, 10, 14, 30, 5)
        self.assertEqual(
            ct.default_file_name(when),
            "hass-quickpanel-settings-20261210-143005.json",
        )


class GenericText(unittest.TestCase):

    def test_user_text_does_not_name_one_setup(self):
        texts = " ".join(ct.EXPLANATIONS.values()) + " ".join(ct.SECTIONS.values())
        for personal in ("DP-2", "DISPLAY1", "nure"):
            self.assertNotIn(personal, texts)


if __name__ == "__main__":
    unittest.main()
