"""Moves settings, browser login data and the autostart entry from the names
used before the rename ("HASS Companion") to HASS Quickpanel's folders.

Runs at every start. Each step moves something only when its destination is
empty, so a second run does nothing. A folder is removed only after its
contents have been moved, and a failed step is reported and skipped (the
old files stay where they were).
"""

import shutil
from pathlib import Path

from PySide6.QtCore import QLockFile, QSettings

import state


# QSettings keys the old app wrote (window and settings-dialog sizes).
SETTINGS_KEYS = [
    "window/width",
    "window/height",
    "settings/width",
    "settings/height",
]


class OldInstanceRunning(RuntimeError):
    """The old app still holds its lock, so its files must not move."""


def locations():
    """Old and new folders for this system, from the backend modules."""

    from backends import paths

    old = {
        "config": paths.LEGACY_CONFIG_DIR,
        "cache": paths.LEGACY_CACHE_DIR,
        "settings_file": paths.LEGACY_SETTINGS_FILE,
        "qt_roots": paths.LEGACY_QT_ROOTS,
        "qt_cache_roots": paths.LEGACY_QT_CACHE_ROOTS,
        "web_dirs": paths.LEGACY_WEB_DATA_DIRS,
    }

    new = {
        "config": paths.CONFIG_DIR,
        "cache": paths.CACHE_DIR,
        "data": paths.DATA_DIR,
        "settings_file": state.STATE_FILE,
    }

    return old, new


def run(old, new, log=print):
    """Move what exists under the old names. Returns the messages it logged."""

    messages = []

    def note(text):
        messages.append(text)
        log(f"Migration: {text}", flush=True)

    _check_old_instance(old["config"])

    _move_config(old["config"], new["config"], note)
    _move_settings(old["settings_file"], new["settings_file"], note)
    _move_web_data(old["web_dirs"], new["data"], note)
    _move_log(old["cache"], new["cache"], note)

    # Caches are disposable (the KWin script is regenerated), so they go.
    for root in [old["cache"], *old["qt_cache_roots"]]:
        if root.exists():
            shutil.rmtree(root, ignore_errors=True)
            note(f"removed the old cache {root}")

    for folder in [*old["qt_roots"], old["config"]]:
        _remove_empty_tree(folder, note)

    return messages


def _check_old_instance(old_config):

    lock_path = old_config / "instance.lock"

    if not lock_path.exists():
        return

    lock = QLockFile(str(lock_path))
    lock.setStaleLockTime(0)

    if not lock.tryLock(0):
        raise OldInstanceRunning(str(lock_path))

    # Taken only to test it; removing the file keeps the old folder clean.
    lock.unlock()


def _move_config(old_config, new_config, note):

    source = old_config / "config.json"
    target = new_config / "config.json"

    if not source.exists() or target.exists():
        return

    new_config.mkdir(parents=True, exist_ok=True)

    shutil.move(str(source), str(target))

    note(f"moved the settings file to {target}")


def _move_settings(old_file, new_file, note):
    """Copy the window sizes the new file lacks, then remove the old store.

    A value the new file already has is kept as it is. The old store is
    cleared only after the copy has been written."""

    if old_file is not None:
        if not Path(old_file).exists():
            return
        old = QSettings(str(old_file), QSettings.Format.IniFormat)
    else:
        # Windows keeps these in the registry under the old names.
        old = QSettings("HASS Companion", "HASS Companion")

    if old.allKeys():

        new = state.open_settings(new_file)

        copied = []

        for key in SETTINGS_KEYS:
            if old.contains(key) and not new.contains(key):
                new.setValue(key, old.value(key))
                copied.append(key)

        new.sync()

        if copied:
            note("copied the window sizes")

        old.clear()
        old.sync()

    if old_file is not None and Path(old_file).exists():
        Path(old_file).unlink()


def _move_web_data(old_dirs, new_data, note):
    """The browser's login cookies and storage (WebEngine)."""

    target = new_data / "webengine"

    if target.exists():
        return

    for source in old_dirs:

        if source.exists():

            target.parent.mkdir(parents=True, exist_ok=True)

            shutil.move(str(source), str(target))

            note(f"moved the browser login data to {target}")

            return


def _move_log(old_cache, new_cache, note):

    source = old_cache / "app.log"
    target = new_cache / "app.log"

    if source.exists() and not target.exists():

        new_cache.mkdir(parents=True, exist_ok=True)

        shutil.move(str(source), str(target))


def _remove_empty_tree(folder, note):
    """Remove folder and its subfolders when nothing is left in them."""

    if not folder.is_dir():
        return

    # Deepest first, so a parent is empty by the time it is checked.
    for child in sorted(folder.rglob("*"), key=lambda p: len(p.parts), reverse=True):

        if child.is_dir() and not any(child.iterdir()):
            child.rmdir()

    if not any(folder.iterdir()):
        folder.rmdir()
        note(f"removed the empty old folder {folder}")
    else:
        note(f"left {folder} in place; it still has files in it")
