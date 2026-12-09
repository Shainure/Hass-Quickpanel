import unittest

import helpers

helpers.qt_app()

from backends.windows import hotkeys as windows_hotkeys

try:
    # Needs QtDBus, which Qt on Windows does not have.
    from backends.linux import hotkeys as linux_hotkeys
except ImportError:
    linux_hotkeys = None


class WindowsKeys(unittest.TestCase):
    """Key parsing, with a stand-in for the keyboard layout lookup."""

    def setUp(self):

        class User32:

            @staticmethod
            def VkKeyScanW(char):
                return {"+": 0x01BB, ",": 0x00BC, "@": 0x0132}.get(char, -1)

        self.saved = windows_hotkeys._user32
        windows_hotkeys._user32 = lambda: User32()
        self.addCleanup(lambda: setattr(windows_hotkeys, "_user32", self.saved))

    def parse(self, keys):
        return windows_hotkeys.parse_keys(keys)

    def test_letters_digits_and_function_keys(self):
        self.assertEqual(self.parse("Ctrl+Alt+1"), (0x3, 0x31))
        self.assertEqual(self.parse("Ctrl+Alt+A"), (0x3, 0x41))
        self.assertEqual(self.parse("Ctrl+Shift+F5"), (0x6, 0x74))
        self.assertEqual(self.parse("Meta+Space"), (0x8, 0x20))
        self.assertEqual(self.parse("Alt+Left"), (0x1, 0x25))

    def test_keypad_digits_are_not_the_top_row(self):
        self.assertEqual(windows_hotkeys._virtual_key(
            windows_hotkeys.Qt.Key.Key_5, keypad=True), (0x65, 0))
        self.assertEqual(windows_hotkeys._virtual_key(
            windows_hotkeys.Qt.Key.Key_5), (0x35, 0))

    def test_punctuation_that_needs_shift_adds_it(self):
        self.assertEqual(self.parse("Ctrl+Alt+,"), (0x3, 0xBC))
        _modifiers, _key = self.parse("Ctrl+Alt++")
        self.assertTrue(_modifiers & windows_hotkeys.MOD_SHIFT)

    def test_reserved_keys(self):
        self.assertIsNotNone(windows_hotkeys.reserved_reason("Ctrl+Alt+Delete"))
        self.assertIsNotNone(windows_hotkeys.reserved_reason("Meta+L"))
        self.assertIsNone(windows_hotkeys.reserved_reason("Ctrl+Alt+F1"))

    def test_more_than_one_key_is_rejected(self):
        with self.assertRaises(ValueError):
            self.parse("Ctrl+A, Ctrl+B")


@unittest.skipIf(linux_hotkeys is None, "QtDBus is not available")
class LinuxScript(unittest.TestCase):

    def test_names_are_stable_and_follow_the_keys(self):
        first = linux_hotkeys.shortcut_name("light.x__toggle", "Ctrl+Alt+1")
        self.assertEqual(first, linux_hotkeys.shortcut_name("light.x__toggle", "Ctrl+Alt+1"))
        self.assertNotEqual(first, linux_hotkeys.shortcut_name("light.x__toggle", "Ctrl+Alt+2"))
        self.assertTrue(first.startswith("hcbind_"))

    def test_the_script_registers_every_binding(self):
        script = linux_hotkeys.build_script([
            ("light.x__toggle", "Light: Toggle", "Ctrl+Alt+1"),
            ("panel__toggle:center", "Panel", "Ctrl+Alt+2"),
        ])
        self.assertEqual(script.count("registerShortcut("), 2)
        self.assertIn('"RunAction"', script)
        self.assertIn('"light.x__toggle"', script)

    def test_the_script_sends_the_pointer_position(self):
        script = linux_hotkeys.build_script([
            ("panel__toggle:center", "Panel", "Ctrl+Alt+2"),
        ])
        self.assertIn("workspace.cursorPos", script)
        self.assertIn('"RunAction", "panel__toggle:center"', script)

    def test_parse_point(self):
        self.assertEqual(linux_hotkeys.parse_point("12", "-3"), (12, -3))
        self.assertIsNone(linux_hotkeys.parse_point("x", "3"))
        self.assertIsNone(linux_hotkeys.parse_point("", ""))

    def test_reserved_keys(self):
        self.assertIsNotNone(linux_hotkeys.reserved_reason("Ctrl+Alt+F1"))
        self.assertIsNotNone(linux_hotkeys.reserved_reason("Ctrl+Alt+Backspace"))
        self.assertIsNone(linux_hotkeys.reserved_reason("Ctrl+Alt+Delete"))


if __name__ == "__main__":
    unittest.main()
