"""Settings export and import: the token never leaves, bad items are skipped."""

import json
import unittest

from helpers import SRC  # noqa: F401  (puts src/ on the path)

import config_transfer as ct


TOKEN = "eyJhbGciOiJIUzI1NiJ9.secret-token-value.signature"


def form_state(**overrides):
    """A Settings form state, shaped like SettingsDialog._state()."""

    state = {
        "ha_url": "https://ha.example:8123",
        "token": TOKEN,
        "token_storage": "secure",
        "follow_redirects": False,
        "window_size": [900, 650],
        "bindings": [
            {"entity": "light.kitchen", "action": "toggle",
             "keys": "Ctrl+Alt+1", "name": "Kitchen", "enabled": True},
            {"entity": "script.night", "action": "run",
             "keys": "Ctrl+Alt+2", "name": "Night", "enabled": False},
            {"entity": "panel", "action": "toggle:center",
             "keys": "Ctrl+Alt+Q", "name": "Panel", "enabled": True},
        ],
        "behaviour": {
            "taskbar_edge": "top",
            "taskbar_thickness": 56,
            "target_screen": "DP-2",
            "shortcut_screen": "mouse",
            "unload_when_hidden": True,
            "unload_delay": 3,
            "close_on_outside": {"tray": True, "shortcut": False},
            "resize_enabled": True,
            "start_with_system": True,
            "debug_log": True,
            "limit_browser_memory": False,
            "browser_memory_mb": 512,
        },
    }

    state.update(overrides)

    return state


def no_reserved(_keys):
    return None


def no_problem(_keys):
    return None


class ExportTests(unittest.TestCase):

    def test_token_never_appears_in_the_file(self):

        for sections in (list(ct.SECTIONS), ["connection"], []):

            document = ct.build_export(form_state(), sections, "linux")

            self.assertNotIn(TOKEN, json.dumps(document))
            self.assertNotIn("token", json.dumps(document))

    def test_storage_choice_and_machine_only_flags_are_not_exported(self):

        document = ct.build_export(form_state(), list(ct.SECTIONS), "linux")

        text = json.dumps(document)

        self.assertNotIn("token_storage", text)
        self.assertNotIn("start_with_system", text)
        self.assertNotIn("debug_log", text)

    def test_only_chosen_sections_are_written(self):

        document = ct.build_export(form_state(), ["shortcuts", "panel"], "windows")

        self.assertEqual(set(document["sections"]), {"shortcuts", "panel"})
        self.assertEqual(document["format"], ct.FORMAT)
        self.assertEqual(document["version"], ct.VERSION)
        self.assertEqual(document["exported_from"], "windows")

    def test_shortcuts_and_panel_are_split(self):

        document = ct.build_export(form_state(), ["shortcuts", "panel"], "linux")

        keys = [item["keys"] for item in document["sections"]["shortcuts"]]

        self.assertEqual(keys, ["Ctrl+Alt+1", "Ctrl+Alt+2"])
        self.assertEqual(document["sections"]["panel"]["action"], "toggle:center")

    def test_this_computer_settings_follow_the_choice(self):

        without = ct.build_export(form_state(), ["behaviour"], "linux")
        self.assertNotIn("target_screen", without["sections"].get("behaviour", {}))
        self.assertNotIn("this_computer", without["sections"])

        with_it = ct.build_export(form_state(), ["this_computer"], "linux")
        self.assertEqual(with_it["sections"]["this_computer"]["target_screen"], "DP-2")

    def test_default_selection_leaves_this_computer_off(self):

        self.assertFalse(ct.DEFAULT_EXPORT["this_computer"])
        self.assertTrue(ct.DEFAULT_EXPORT["shortcuts"])

    def test_export_round_trips_through_import(self):

        document = ct.build_export(form_state(), list(ct.SECTIONS), "linux")

        parsed = ct.parse_import(ct.dumps(document), no_reserved, no_problem)

        self.assertEqual(parsed.notes, [])
        self.assertEqual(parsed.sections["connection"]["ha_url"], "https://ha.example:8123")
        self.assertEqual(len(parsed.sections["shortcuts"]), 2)
        self.assertEqual(parsed.sections["panel"]["keys"], "Ctrl+Alt+Q")
        self.assertEqual(parsed.sections["panel_size"], {"width": 900, "height": 650})
        self.assertEqual(parsed.sections["behaviour"]["unload_delay"], 3)
        self.assertEqual(parsed.sections["this_computer"]["taskbar_edge"], "top")


class ImportRefusalTests(unittest.TestCase):

    def parse(self, text):
        return ct.parse_import(text, no_reserved, no_problem)

    def test_bad_json(self):

        with self.assertRaises(ct.TransferError):
            self.parse("{not json")

    def test_wrong_format(self):

        with self.assertRaises(ct.TransferError):
            self.parse(json.dumps({"format": "something-else", "version": 1, "sections": {}}))

    def test_newer_version_is_refused_with_a_clear_message(self):

        text = json.dumps({"format": ct.FORMAT, "version": ct.VERSION + 1, "sections": {}})

        with self.assertRaises(ct.TransferError) as caught:
            self.parse(text)

        self.assertIn("update", str(caught.exception))

    def test_bad_version_types(self):

        for version in ("1", None, True, 0):

            text = json.dumps({"format": ct.FORMAT, "version": version, "sections": {}})

            with self.assertRaises(ct.TransferError):
                self.parse(text)

    def test_too_large(self):

        with self.assertRaises(ct.TransferError):
            self.parse(" " * (ct.MAX_BYTES + 1))

    def test_sections_must_be_an_object(self):

        text = json.dumps({"format": ct.FORMAT, "version": 1, "sections": []})

        with self.assertRaises(ct.TransferError):
            self.parse(text)


class ImportItemTests(unittest.TestCase):
    """Single bad items are skipped and explained, the rest still imports."""

    def document(self, sections):

        return json.dumps({"format": ct.FORMAT, "version": 1, "sections": sections})

    def test_unknown_section_is_ignored_with_a_note(self):

        parsed = ct.parse_import(
            self.document({"surprise": {}, "panel_size": {"width": 800, "height": 600}}),
            no_reserved, no_problem,
        )

        self.assertNotIn("surprise", parsed.sections)
        self.assertIn("panel_size", parsed.sections)
        self.assertTrue(any("surprise" in note for note in parsed.notes))

    def test_unsupported_domain_and_action_are_skipped(self):

        bindings = [
            {"entity": "lock.front", "action": "lock", "keys": "Ctrl+Alt+1"},
            {"entity": "light.hall", "action": "explode", "keys": "Ctrl+Alt+2"},
            {"entity": "light.den", "action": "toggle", "keys": "Ctrl+Alt+3"},
        ]

        parsed = ct.parse_import(
            self.document({"shortcuts": bindings}), no_reserved, no_problem
        )

        self.assertEqual([b["entity"] for b in parsed.sections["shortcuts"]], ["light.den"])
        self.assertEqual(len(parsed.notes), 2)

    def test_reserved_keys_are_refused_by_the_running_system(self):

        bindings = [
            {"entity": "light.den", "action": "toggle", "keys": "Ctrl+Alt+F3"},
            {"entity": "light.hall", "action": "toggle", "keys": "Ctrl+Alt+4"},
        ]

        def linux_reserved(keys):
            return "reserved" if keys.startswith("Ctrl+Alt+F") else None

        parsed = ct.parse_import(
            self.document({"shortcuts": bindings}), linux_reserved, no_problem
        )

        self.assertEqual([b["keys"] for b in parsed.sections["shortcuts"]], ["Ctrl+Alt+4"])
        self.assertTrue(any("reserved" in note for note in parsed.notes))

    def test_keys_the_platform_cannot_bind_are_refused(self):

        bindings = [{"entity": "light.den", "action": "toggle", "keys": "Nonsense+X"}]

        parsed = ct.parse_import(
            self.document({"shortcuts": bindings}),
            no_reserved,
            lambda keys: "not a key combination." if "Nonsense" in keys else None,
        )

        self.assertEqual(parsed.sections["shortcuts"], [])

    def test_duplicate_keys_in_the_file_keep_the_first(self):

        bindings = [
            {"entity": "light.a", "action": "toggle", "keys": "Ctrl+Alt+1"},
            {"entity": "light.b", "action": "toggle", "keys": "Ctrl+Alt+1"},
        ]

        parsed = ct.parse_import(self.document({"shortcuts": bindings}), no_reserved, no_problem)

        self.assertEqual([b["entity"] for b in parsed.sections["shortcuts"]], ["light.a"])

    def test_panel_position_must_be_known(self):

        parsed = ct.parse_import(
            self.document({"panel": {"entity": "panel", "action": "toggle:nowhere", "keys": "Ctrl+Alt+Q"}}),
            no_reserved, no_problem,
        )

        self.assertNotIn("panel", parsed.sections)

    def test_behaviour_values_are_range_checked(self):

        parsed = ct.parse_import(
            self.document({"behaviour": {
                "unload_delay": 99999,
                "shortcut_screen": "everywhere",
                "resize_enabled": "yes",
                "browser_memory_mb": 512,
                "unload_when_hidden": True,
            }}),
            no_reserved, no_problem,
        )

        behaviour = parsed.sections["behaviour"]

        self.assertEqual(behaviour, {"browser_memory_mb": 512, "unload_when_hidden": True})
        self.assertEqual(len(parsed.notes), 3)

    def test_bool_is_not_accepted_as_a_number(self):

        parsed = ct.parse_import(
            self.document({"behaviour": {"unload_delay": True}}), no_reserved, no_problem
        )

        self.assertNotIn("unload_delay", parsed.sections["behaviour"])

    def test_token_in_the_file_is_ignored(self):

        document = json.dumps({
            "format": ct.FORMAT,
            "version": 1,
            "sections": {"connection": {"ha_url": "https://x", "token": TOKEN}},
        })

        parsed = ct.parse_import(document, no_reserved, no_problem)

        self.assertNotIn("token", parsed.sections["connection"])
        self.assertNotIn(TOKEN, json.dumps(parsed.sections))

    def test_an_address_that_is_not_http_or_https_is_skipped(self):

        for url in ("file:///etc/passwd", "javascript:alert(1)", "ha.example"):

            parsed = ct.parse_import(
                self.document({"connection": {"ha_url": url}}),
                no_reserved, no_problem,
            )

            self.assertIsNone(parsed.sections["connection"]["ha_url"], url)
            self.assertTrue(any("http" in note for note in parsed.notes), url)

    def test_redirects_must_be_a_boolean(self):

        parsed = ct.parse_import(
            self.document({"connection": {"ha_url": "https://x", "follow_redirects": "always"}}),
            no_reserved, no_problem,
        )

        self.assertFalse(parsed.sections["connection"]["follow_redirects"])


if __name__ == "__main__":
    unittest.main()
