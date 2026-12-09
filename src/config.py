"""User settings and shortcut bindings, stored outside the repo.

The file holds the Home Assistant token, so it is written with
a per-user folder and never lives in the project directory.

Shape:
    {
      "ha_url": "https://...",
      "token": "long-lived access token",
      "bindings": [
        {"entity": "light.kitchen", "action": "toggle",
         "keys": "Meta+Alt+F9", "name": "Kitchen"}
      ]
    }
"""

import json
import os
from pathlib import Path

import ha_client
from backends import info, paths, secret_store


CONFIG_DIR = paths.CONFIG_DIR

CONFIG_PATH = CONFIG_DIR / "config.json"

# Values of "token_storage": the system's secret store (KWallet on Linux,
# Credential Manager on Windows) or the config file.
SECURE = "secure"
FILE = "file"


def default_config():

    return {
        "ha_url": "",  # set on first run; see url_dialog.py
        "token": "",
        "token_storage": FILE,
        # Off: a redirect from Home Assistant is refused, because the access
        # token would be sent to wherever it points.
        "follow_redirects": False,
        "bindings": [],
        "behaviour": {
            "unload_when_hidden": False,
            "unload_delay": 5,
            "close_on_outside": {"tray": False, "shortcut": False},
            # Where the taskbar is, for systems that cannot tell (see
            # backends.info.DETECTS_TASKBAR).
            "taskbar_edge": "top",
            "taskbar_thickness": 56,
            # Screen name (e.g. "DP-2") the panel and tray menu use. Empty
            # means Qt's primary screen, which can change after sleep or
            # when a monitor is switched off (see main.target_screen).
            "target_screen": "",
            # Where a panel opened by a shortcut goes: "pinned" (the screen
            # above) or "mouse" (the screen the pointer is on). Panels opened
            # from the tray icon always open on the icon's screen.
            "shortcut_screen": "pinned",
            "resize_enabled": True,
            # Caps the web page's memory (see browser_flags.py).
            "limit_browser_memory": info.DEFAULT_LIMIT_BROWSER_MEMORY,
            "browser_memory_mb": 512,
            "start_with_system": False,
            "debug_log": False,
        },
    }


def _migrate(data):
    """Convert the older {"shortcuts": {entity: {keys, name}}} format."""

    if "shortcuts" not in data:
        return data

    bindings = data.get("bindings", [])

    for entity_id, info in data.pop("shortcuts").items():

        if not info.get("keys"):
            continue

        domain = entity_id.split(".", 1)[0]

        if domain not in ha_client.ACTIONS:
            continue

        bindings.append({
            "entity": entity_id,
            "action": ha_client.default_action(domain),
            "keys": info["keys"],
            "name": info.get("name", entity_id),
        })

    data["bindings"] = bindings

    return data


def load():

    if not CONFIG_PATH.exists():

        config = default_config()

        # A brand-new setup keeps the token in the secret store.
        if secret_store.available():
            config["token_storage"] = SECURE

        return config

    data = _migrate(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))

    config = default_config()
    config.update(data)

    # Older files name the store ("kwallet", "credential_manager"), and a
    # file copied from another system may name one this system lacks.
    if config["token_storage"] != FILE:
        config["token_storage"] = SECURE

    if config["token_storage"] == SECURE:

        try:

            config["token"] = secret_store.get_token()

        except secret_store.SecretStoreError as exc:

            print(
                f"Token could not be read from {secret_store.LABEL}: {exc}",
                flush=True,
            )
            config["token"] = ""

    # Merge nested behaviour settings so newer keys get their defaults.
    defaults = default_config()["behaviour"]
    saved = data.get("behaviour", {})

    behaviour = dict(defaults)
    behaviour.update({k: v for k, v in saved.items() if k != "close_on_outside"})
    behaviour["close_on_outside"] = {
        **defaults["close_on_outside"],
        **saved.get("close_on_outside", {}),
    }

    config["behaviour"] = behaviour

    return config


def save(config):
    """Write settings. The token goes to the secret store when that is selected.

    Raises secret_store.SecretStoreError if the token cannot be saved there,
    so the caller can show the error instead of losing it.
    """

    data = dict(config)

    if config.get("token_storage") == SECURE:

        secret_store.set_token(config.get("token", ""))

        data["token"] = ""

    elif secret_store.available():

        # Switched back to the file: remove the wallet copy.
        try:
            secret_store.delete_token()
        except secret_store.SecretStoreError:
            pass

    CONFIG_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    # Owner-only where the system supports modes. On Windows the folder
    # (%APPDATA%) is private to the user, and the mode has no effect.
    fd = os.open(
        CONFIG_PATH,
        os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
        0o600,
    )

    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)

    # os.open keeps the mode only for new files.
    os.chmod(CONFIG_PATH, 0o600)
