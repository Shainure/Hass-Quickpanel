"""Moving settings, browser data and the autostart entry from the old name.

Every test works in a scratch folder: nothing under the real home is read
or written.
"""

import tempfile
import unittest
from pathlib import Path

from helpers import SRC, qt_app  # noqa: F401  (sets up Qt for headless use)

import migrate
from PySide6.QtCore import QSettings


class MigrateTests(unittest.TestCase):

    def setUp(self):

        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)

        self.old = {
            "config": root / "old-config" / "hass-companion",
            "cache": root / "old-cache" / "hass-companion",
            "settings_file": root / "old-config" / "HASS Companion.conf",
            "qt_roots": [root / "old-config" / "HASS Companion"],
            "qt_cache_roots": [root / "old-cache" / "HASS Companion"],
            "web_dirs": [root / "old-data" / "HASS Companion" / "HASS Companion" / "webengine"],
        }

        self.new = {
            "config": root / "new-config" / "hass-quickpanel",
            "cache": root / "new-cache" / "hass-quickpanel",
            "data": root / "new-data" / "hass-quickpanel",
            "settings_file": root / "new-config" / "hass-quickpanel" / "state.ini",
        }

        self.log = []

    def tearDown(self):

        self._tmp.cleanup()

    def _quiet(self, text, **_kwargs):

        self.log.append(text)

    def _old_install(self):
        """Create the files an old install would have left."""

        self.old["config"].mkdir(parents=True)
        (self.old["config"] / "config.json").write_text('{"ha_url": "https://x"}')

        self.old["cache"].mkdir(parents=True)
        (self.old["cache"] / "app.log").write_text("log line\n")
        (self.old["cache"] / "kwin").mkdir()
        (self.old["cache"] / "kwin" / "main.js").write_text("// old")

        self.old["settings_file"].parent.mkdir(parents=True, exist_ok=True)
        self.old["settings_file"].write_text(
            "[window]\nwidth=986\nheight=752\n\n[settings]\nwidth=784\nheight=711\n"
        )

        web = self.old["web_dirs"][0]
        (web / "cache").mkdir(parents=True)
        (web / "Cookies").write_text("session")

    def test_moves_everything_to_the_new_folders(self):

        self._old_install()

        migrate.run(self.old, self.new, log=self._quiet)

        self.assertEqual(
            (self.new["config"] / "config.json").read_text(),
            '{"ha_url": "https://x"}',
        )
        self.assertEqual(
            (self.new["cache"] / "app.log").read_text(), "log line\n"
        )
        self.assertEqual(
            (self.new["data"] / "webengine" / "Cookies").read_text(), "session"
        )

        from PySide6.QtCore import QSettings

        state = QSettings(str(self.new["settings_file"]), QSettings.Format.IniFormat)
        self.assertEqual(state.value("window/width", type=int), 986)
        self.assertEqual(state.value("settings/height", type=int), 711)

    def test_old_folders_are_removed_once_moved(self):

        self._old_install()

        migrate.run(self.old, self.new, log=self._quiet)

        self.assertFalse(self.old["config"].exists())
        self.assertFalse(self.old["cache"].exists())
        self.assertFalse(self.old["settings_file"].exists())
        self.assertFalse(self.old["qt_roots"][0].exists())
        self.assertFalse(self.old["qt_cache_roots"][0].exists())
        self.assertFalse(self.old["web_dirs"][0].exists())

    def test_second_run_changes_nothing(self):

        self._old_install()

        migrate.run(self.old, self.new, log=self._quiet)

        self.log.clear()

        migrate.run(self.old, self.new, log=self._quiet)

        self.assertEqual(self.log, [])

    def test_existing_new_files_are_kept(self):
        """If the new folders already hold data, the old copies stay put."""

        self._old_install()

        self.new["config"].mkdir(parents=True)
        (self.new["config"] / "config.json").write_text('{"ha_url": "new"}')

        migrate.run(self.old, self.new, log=self._quiet)

        self.assertEqual(
            (self.new["config"] / "config.json").read_text(), '{"ha_url": "new"}'
        )
        self.assertTrue((self.old["config"] / "config.json").exists())

    def test_a_size_the_new_file_already_has_is_kept(self):
        """Per key: the new file's value wins, and the old keys it lacks are copied."""

        self._old_install()

        self.new["settings_file"].parent.mkdir(parents=True)
        seeded = QSettings(str(self.new["settings_file"]), QSettings.Format.IniFormat)
        seeded.setValue("window/width", 1200)
        seeded.sync()

        migrate.run(self.old, self.new, log=self._quiet)

        state = QSettings(str(self.new["settings_file"]), QSettings.Format.IniFormat)
        self.assertEqual(state.value("window/width", type=int), 1200)
        self.assertEqual(state.value("window/height", type=int), 752)
        self.assertFalse(self.old["settings_file"].exists())

    def test_refuses_while_the_old_app_runs(self):
        """A held lock means the old app is running; its files must not move."""

        from PySide6.QtCore import QLockFile

        self._old_install()

        held = QLockFile(str(self.old["config"] / "instance.lock"))
        self.assertTrue(held.tryLock(0))

        try:

            with self.assertRaises(migrate.OldInstanceRunning):
                migrate.run(self.old, self.new, log=self._quiet)

            self.assertTrue((self.old["config"] / "config.json").exists())
            self.assertFalse(self.new["config"].exists())

        finally:
            held.unlock()

    def test_nothing_to_move_is_quiet(self):

        migrate.run(self.old, self.new, log=self._quiet)

        self.assertEqual(self.log, [])
        self.assertFalse(self.new["config"].exists())


class StartupOrderTests(unittest.TestCase):
    """main.py must migrate before it reads the config.

    Reading the config first made the first start see an empty config: the
    autostart setting it applied then removed the entry the migration had
    just written, and no shortcuts were registered.
    """

    def test_migration_runs_before_the_config_is_read(self):

        text = (SRC / "main.py").read_text(encoding="utf-8")

        self.assertLess(text.index("migrate.run("), text.index("app_config = config.load()"))


class AutostartMigrationTests(unittest.TestCase):
    """The Linux autostart entry is renamed and keeps its enabled state."""

    def setUp(self):

        self._tmp = tempfile.TemporaryDirectory()

        from backends.linux import autostart

        self.autostart = autostart
        self._saved = (autostart.AUTOSTART_DIR, autostart.AUTOSTART_PATH, autostart.LEGACY_PATH)

        base = Path(self._tmp.name)
        autostart.AUTOSTART_DIR = base
        autostart.AUTOSTART_PATH = base / "hass_quickpanel.desktop"
        autostart.LEGACY_PATH = base / "hass_companion.desktop"

    def tearDown(self):

        (
            self.autostart.AUTOSTART_DIR,
            self.autostart.AUTOSTART_PATH,
            self.autostart.LEGACY_PATH,
        ) = self._saved

        self._tmp.cleanup()

    def test_enabled_entry_moves_to_the_new_name(self):

        legacy = self.autostart.LEGACY_PATH
        legacy.write_text("[Desktop Entry]\nName=HASS Companion\nExec=/old/hass-companion\n")

        self.autostart.migrate_legacy("/new/hass-quickpanel", "/icon.svg")

        self.assertFalse(legacy.exists())
        self.assertTrue(self.autostart.is_enabled())
        self.assertIn("Exec=/new/hass-quickpanel", self.autostart.AUTOSTART_PATH.read_text())

    def test_no_legacy_entry_means_nothing_happens(self):

        self.autostart.migrate_legacy("/new/hass-quickpanel", "/icon.svg")

        self.assertFalse(self.autostart.is_enabled())


if __name__ == "__main__":
    unittest.main()
