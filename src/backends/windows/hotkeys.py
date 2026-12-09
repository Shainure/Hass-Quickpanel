"""Global shortcuts through the Windows RegisterHotKey API.

Windows delivers WM_HOTKEY to the thread that registered the key, so the
keys are registered from the Qt main thread (no window handle) and the
messages are picked out in a native event filter. They work while any
other application has focus.

RegisterHotKey fails when another program already owns the key. That is
the whole conflict check: there is nothing to clean up, because Windows
drops a program's hotkeys when it exits.
"""

import ctypes
import re
from ctypes import wintypes

from PySide6.QtCore import (
    QAbstractNativeEventFilter,
    QCoreApplication,
    QTimer,
    Qt,
)
from PySide6.QtGui import QCursor, QKeySequence


WM_HOTKEY = 0x0312

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
# Holding the key down fires once, not repeatedly.
MOD_NOREPEAT = 0x4000

ERROR_HOTKEY_ALREADY_REGISTERED = 1409

# Id used only to ask whether a key is free.
PROBE_ID = 0xBFFE

# Combinations Windows keeps for itself.
RESERVED_KEYS = re.compile(r"^(Ctrl\+Alt\+Del(ete)?|Meta\+L)$")


def reserved_reason(keys):
    """A short reason when keys must not be bound, else None."""

    if RESERVED_KEYS.match(keys):
        return f"{keys} is reserved by Windows and cannot be used."

    return None


# Keys whose Qt code is not the same as the Windows virtual-key code.
_SPECIAL_KEYS = {
    Qt.Key.Key_Backspace: 0x08,
    Qt.Key.Key_Tab: 0x09,
    Qt.Key.Key_Return: 0x0D,
    Qt.Key.Key_Enter: 0x0D,
    Qt.Key.Key_Pause: 0x13,
    Qt.Key.Key_Escape: 0x1B,
    Qt.Key.Key_Space: 0x20,
    Qt.Key.Key_PageUp: 0x21,
    Qt.Key.Key_PageDown: 0x22,
    Qt.Key.Key_End: 0x23,
    Qt.Key.Key_Home: 0x24,
    Qt.Key.Key_Left: 0x25,
    Qt.Key.Key_Up: 0x26,
    Qt.Key.Key_Right: 0x27,
    Qt.Key.Key_Down: 0x28,
    Qt.Key.Key_Print: 0x2C,
    Qt.Key.Key_Insert: 0x2D,
    Qt.Key.Key_Delete: 0x2E,
}

_QT_KEY_F1 = int(Qt.Key.Key_F1)
_QT_KEY_F24 = int(Qt.Key.Key_F24)


def _user32():

    user32 = ctypes.WinDLL("user32", use_last_error=True)

    user32.RegisterHotKey.argtypes = [
        wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT,
    ]
    user32.RegisterHotKey.restype = wintypes.BOOL

    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.UnregisterHotKey.restype = wintypes.BOOL

    user32.VkKeyScanW.argtypes = [wintypes.WCHAR]
    user32.VkKeyScanW.restype = ctypes.c_short

    return user32


def _virtual_key(key, keypad=False):
    """(virtual-key code, extra modifiers) for a Qt key, or None."""

    code = int(key)

    if keypad and 0x30 <= code <= 0x39:
        # Num-pad digits are different keys from the top row.
        return 0x60 + (code - 0x30), 0

    if 0x30 <= code <= 0x39 or 0x41 <= code <= 0x5A:
        # Digits and capital letters have the same code in both.
        return code, 0

    if _QT_KEY_F1 <= code <= _QT_KEY_F24:
        return 0x70 + (code - _QT_KEY_F1), 0

    if key in _SPECIAL_KEYS:
        return _SPECIAL_KEYS[key], 0

    if 0x20 < code < 0x10000:

        # Punctuation: ask the keyboard layout which key types it. The high
        # byte says which modifiers that key needs (1 = Shift, 2 = Ctrl,
        # 4 = Alt). Only Shift can be added; the others make no sense here.
        scanned = _user32().VkKeyScanW(chr(code))

        if scanned != -1:

            needs = (scanned >> 8) & 0xFF

            if needs & ~1:
                return None

            return scanned & 0xFF, MOD_SHIFT if needs & 1 else 0

    return None


def parse_keys(keys):
    """(modifiers, virtual key) for a combination like "Ctrl+Alt+1".

    Raises ValueError when the combination cannot be a hotkey.
    """

    sequence = QKeySequence(keys)

    if sequence.count() != 1:
        raise ValueError(f"{keys!r} is not a single key combination")

    combination = sequence[0]

    modifiers = 0
    held = combination.keyboardModifiers()

    if held & Qt.KeyboardModifier.ControlModifier:
        modifiers |= MOD_CONTROL

    if held & Qt.KeyboardModifier.AltModifier:
        modifiers |= MOD_ALT

    if held & Qt.KeyboardModifier.ShiftModifier:
        modifiers |= MOD_SHIFT

    if held & Qt.KeyboardModifier.MetaModifier:
        modifiers |= MOD_WIN

    found = _virtual_key(
        combination.key(),
        bool(held & Qt.KeyboardModifier.KeypadModifier),
    )

    if found is None:
        raise ValueError(f"{keys!r} has a key Windows cannot register")

    virtual_key, extra = found

    return modifiers | extra, virtual_key


# Keys this app has registered now, so the free-key check ignores them.
_registered_keys = set()


def external_owners(keys):
    """Names of other programs already using these keys.

    Windows does not say who owns a hotkey, so the answer is either
    nothing or a generic entry.
    """

    if keys in _registered_keys:
        return []

    try:
        modifiers, virtual_key = parse_keys(keys)
    except ValueError:
        return []

    user32 = _user32()

    if user32.RegisterHotKey(None, PROBE_ID, modifiers, virtual_key):

        user32.UnregisterHotKey(None, PROBE_ID)

        return []

    if ctypes.get_last_error() == ERROR_HOTKEY_ALREADY_REGISTERED:
        return ["Windows or another program: this key is already in use"]

    return []


class _HotkeyFilter(QAbstractNativeEventFilter):

    def __init__(self, on_hotkey):

        super().__init__()

        self._on_hotkey = on_hotkey

    def nativeEventFilter(self, event_type, message):

        if bytes(event_type) == b"windows_generic_MSG":

            msg = wintypes.MSG.from_address(int(message))

            if msg.message == WM_HOTKEY:

                hotkey_id = int(msg.wParam)

                # Leave the filter first; the action may show windows.
                QTimer.singleShot(0, lambda: self._on_hotkey(hotkey_id))

                return True, 0

        return False, 0


class WinHotkeys:
    """Global shortcuts: apply(bindings), unload()."""

    def __init__(self, on_run, on_session_restart=None):
        """on_session_restart is not used: Windows keeps hotkeys across a
        shell restart, and drops them when this process exits."""

        self._on_run = on_run

        self._user32 = _user32()

        # Registered hotkey id -> action id.
        self._actions = {}

        self._next_id = 1

        self._filter = _HotkeyFilter(self._fired)

        QCoreApplication.instance().installNativeEventFilter(self._filter)

    def _fired(self, hotkey_id):

        action_id = self._actions.get(hotkey_id)

        if action_id is None:
            return

        print(f"Shortcut pressed: {action_id}", flush=True)

        # Qt's logical coordinates, which match the screens' geometry even
        # when Windows scales the display.
        point = QCursor.pos()

        self._on_run(action_id, (point.x(), point.y()))

    def unload(self):
        """Release every key."""

        for hotkey_id in self._actions:
            self._user32.UnregisterHotKey(None, hotkey_id)

        self._actions.clear()

        # Ids only need to be unique among live hotkeys.
        self._next_id = 1

        _registered_keys.clear()

    def apply(self, bindings):
        """Replace all shortcuts with bindings: list of (id, title, keys)."""

        self.unload()

        failures = []

        for action_id, _title, keys in bindings:

            try:
                modifiers, virtual_key = parse_keys(keys)
            except ValueError as exc:
                failures.append(str(exc))
                continue

            hotkey_id = self._next_id
            self._next_id += 1

            if self._user32.RegisterHotKey(
                None, hotkey_id, modifiers | MOD_NOREPEAT, virtual_key
            ):

                self._actions[hotkey_id] = action_id
                _registered_keys.add(keys)

            elif ctypes.get_last_error() == ERROR_HOTKEY_ALREADY_REGISTERED:

                failures.append(f"{keys} is already used by another program")

            else:

                failures.append(
                    f"{keys} could not be registered "
                    f"(Windows error {ctypes.get_last_error()})"
                )

        if failures:
            raise RuntimeError("; ".join(failures))



# The name the rest of the code uses.
Hotkeys = WinHotkeys
