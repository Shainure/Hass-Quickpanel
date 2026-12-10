"""Stores the Home Assistant token in KWallet (the KDE secret store).

KWallet's `open` method takes a 64-bit window id, which PySide6 cannot
send as such, so that one call goes through `busctl`. The other calls
use QtDBus. The token is never passed on a command line in `busctl`.
"""

import subprocess

from PySide6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage


SERVICE = "org.kde.kwalletd6"
OBJECT_PATH = "/modules/kwalletd6"
INTERFACE = "org.kde.KWallet"

# Texts for the Settings window.
LABEL = "KWallet"
FILE_LABEL = "Config file (permissions 600)"
UNAVAILABLE_HINT = "KWallet is not running"

# The KWallet entry the token was saved under before the rename. They are
# kept on purpose: changing them would make a saved token unreadable.
APP_ID = "hass-companion"
FOLDER = "HASS Companion"
KEY = "ha_token"


class SecretStoreError(RuntimeError):
    pass


def _interface():

    return QDBusInterface(
        SERVICE,
        OBJECT_PATH,
        INTERFACE,
        QDBusConnection.sessionBus(),
    )


def _call(interface, method, *args):

    message = QDBusMessage.createMethodCall(
        SERVICE, OBJECT_PATH, INTERFACE, method
    )
    message.setArguments(list(args))

    reply = QDBusConnection.sessionBus().call(message)

    if reply.type() == QDBusMessage.MessageType.ErrorMessage:

        raise SecretStoreError(reply.errorMessage())

    return reply.arguments()[0] if reply.arguments() else None


def available():
    """True when KWallet is running and enabled."""

    try:

        return bool(_call(_interface(), "isEnabled"))

    except SecretStoreError:

        return False


def _open_handle():

    interface = _interface()

    wallet = _call(interface, "networkWallet")

    # busctl sends the 64-bit window id (x) that QtDBus cannot.
    result = subprocess.run(
        [
            "busctl", "--user", "call",
            SERVICE, OBJECT_PATH, INTERFACE,
            "open", "sxs", wallet, "0", APP_ID,
        ],
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:

        raise SecretStoreError(result.stderr.strip() or "KWallet open failed")

    handle = int(result.stdout.split()[-1])

    if handle < 0:

        raise SecretStoreError(
            "KWallet is locked or access was not allowed"
        )

    if not _call(interface, "hasFolder", handle, FOLDER, APP_ID):

        _call(interface, "createFolder", handle, FOLDER, APP_ID)

    return interface, handle


def get_token():
    """The stored token, or an empty string when none is stored."""

    interface, handle = _open_handle()

    return _call(interface, "readPassword", handle, FOLDER, KEY, APP_ID) or ""


def set_token(token):

    interface, handle = _open_handle()

    status = _call(
        interface, "writePassword", handle, FOLDER, KEY, token, APP_ID
    )

    if status != 0:

        raise SecretStoreError(f"KWallet write failed (code {status})")


def delete_token():

    interface, handle = _open_handle()

    _call(interface, "removeEntry", handle, FOLDER, KEY, APP_ID)
