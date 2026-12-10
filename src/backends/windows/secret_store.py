"""Stores the Home Assistant token in Windows Credential Manager.

The token is saved as a generic credential, encrypted by Windows for the
signed-in user. Nothing is passed on a command line.
"""

import ctypes
from ctypes import wintypes


# Texts for the Settings window.
LABEL = "Windows Credential Manager"
FILE_LABEL = "Config file (plain text, your user profile only)"
UNAVAILABLE_HINT = "Credential Manager is not available"

# The names the token was saved under before the rename. They are kept on
# purpose: changing them would make a saved token unreadable.
TARGET = "HASSCompanion/HomeAssistantToken"

USER_NAME = "hass-companion"

CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2

ERROR_NOT_FOUND = 1168


class SecretStoreError(RuntimeError):
    pass


class _Credential(ctypes.Structure):

    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


def _advapi():

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)

    advapi.CredWriteW.argtypes = [ctypes.POINTER(_Credential), wintypes.DWORD]
    advapi.CredWriteW.restype = wintypes.BOOL

    advapi.CredReadW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
        ctypes.POINTER(ctypes.POINTER(_Credential)),
    ]
    advapi.CredReadW.restype = wintypes.BOOL

    advapi.CredDeleteW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
    ]
    advapi.CredDeleteW.restype = wintypes.BOOL

    advapi.CredFree.argtypes = [ctypes.c_void_p]
    advapi.CredFree.restype = None

    return advapi


def available():
    """Credential Manager is part of Windows."""

    return True


def get_token():
    """The stored token, or an empty string when none is stored."""

    advapi = _advapi()

    pointer = ctypes.POINTER(_Credential)()

    if not advapi.CredReadW(TARGET, CRED_TYPE_GENERIC, 0, ctypes.byref(pointer)):

        error = ctypes.get_last_error()

        if error == ERROR_NOT_FOUND:
            return ""

        raise SecretStoreError(f"Credential Manager read failed (code {error})")

    try:

        credential = pointer.contents

        raw = ctypes.string_at(
            credential.CredentialBlob, credential.CredentialBlobSize
        )

        return raw.decode("utf-16-le")

    finally:

        advapi.CredFree(pointer)


def set_token(token):

    advapi = _advapi()

    blob = token.encode("utf-16-le")

    buffer = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)

    credential = _Credential()

    credential.Type = CRED_TYPE_GENERIC
    credential.TargetName = TARGET
    credential.UserName = USER_NAME
    credential.CredentialBlobSize = len(blob)
    credential.CredentialBlob = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte))
    credential.Persist = CRED_PERSIST_LOCAL_MACHINE

    if not advapi.CredWriteW(ctypes.byref(credential), 0):

        raise SecretStoreError(
            f"Credential Manager write failed (code {ctypes.get_last_error()})"
        )


def delete_token():

    advapi = _advapi()

    if not advapi.CredDeleteW(TARGET, CRED_TYPE_GENERIC, 0):

        error = ctypes.get_last_error()

        if error != ERROR_NOT_FOUND:

            raise SecretStoreError(
                f"Credential Manager delete failed (code {error})"
            )
