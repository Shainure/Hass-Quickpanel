"""The build identifier: a content hash plus a counter, and the label shown in the app."""

import pathlib
import shutil
import sys
import tempfile
import unittest

from helpers import SRC  # noqa: F401  (puts src/ on the path)

import version

PACKAGING = pathlib.Path(SRC).parent / "packaging"
sys.path.insert(0, str(PACKAGING))

import stamp_build  # noqa: E402


class ContentHash(unittest.TestCase):

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        (self.root / "src").mkdir()
        (self.root / "assets").mkdir()
        (self.root / "src" / "app.py").write_text("print('hi')\n")
        (self.root / "assets" / "icon.svg").write_text("<svg/>")

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_the_same_files_give_the_same_hash(self):
        self.assertEqual(stamp_build.content_hash(self.root), stamp_build.content_hash(self.root))

    def test_a_changed_file_changes_the_hash(self):
        before = stamp_build.content_hash(self.root)
        (self.root / "src" / "app.py").write_text("print('bye')\n")
        self.assertNotEqual(before, stamp_build.content_hash(self.root))

    def test_the_stamp_file_and_caches_are_not_part_of_the_hash(self):
        before = stamp_build.content_hash(self.root)
        (self.root / "src" / "build_info.py").write_text('BUILD = "x"\n')
        (self.root / "src" / "__pycache__").mkdir()
        (self.root / "src" / "__pycache__" / "app.cpython-312.pyc").write_bytes(b"x")
        self.assertEqual(before, stamp_build.content_hash(self.root))

    def test_the_generated_icon_is_not_part_of_the_hash(self):
        before = stamp_build.content_hash(self.root)
        (self.root / "assets" / "hass-quickpanel.ico").write_bytes(b"icon")
        self.assertEqual(before, stamp_build.content_hash(self.root))

    def test_the_hash_is_seven_hex_digits(self):
        value = stamp_build.content_hash(self.root)
        self.assertEqual(len(value), 7)
        int(value, 16)


class Stamping(unittest.TestCase):

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        (self.root / "src").mkdir()
        (self.root / "assets").mkdir()
        (self.root / "src" / "app.py").write_text("print('hi')\n")
        self.counter = self.root / "out" / "build-counter.txt"

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_each_stamp_bumps_the_counter(self):
        self.assertEqual(stamp_build.stamp(self.root, self.counter).split(".")[1], "b1")
        self.assertEqual(stamp_build.stamp(self.root, self.counter).split(".")[1], "b2")

    def test_the_same_code_gives_a_different_build_each_time(self):
        first = stamp_build.stamp(self.root, self.counter)
        second = stamp_build.stamp(self.root, self.counter)
        self.assertEqual(first.split(".")[0], second.split(".")[0])
        self.assertNotEqual(first, second)

    def test_the_stamp_file_is_written_where_the_app_reads_it(self):
        build = stamp_build.stamp(self.root, self.counter)
        text = (self.root / "src" / "build_info.py").read_text()
        self.assertEqual(text, f'BUILD = "{build}"\n')


class Label(unittest.TestCase):

    def test_the_label_has_the_release_and_the_build(self):
        self.assertEqual(version.label(), f"v{version.__version__} ({version.BUILD})")

    def test_a_source_checkout_shows_dev(self):
        # No build_info.py is written into the working tree.
        self.assertEqual(version.BUILD, "dev")


if __name__ == "__main__":
    unittest.main()
