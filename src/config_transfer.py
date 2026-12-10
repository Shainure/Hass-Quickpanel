"""Export and import of HASS Quickpanel settings as one small JSON file.

The same file works on Linux and Windows. It holds what the user chose to
share (connection, shortcuts, behaviour, and the panel size and position).

The access token is never exported. Export builds the file from a fixed list
of keys, so a key that is not listed cannot get in. Import ignores any
token it finds, too.

Nothing here touches Qt or the operating system, so the rules can be tested
on their own. The Settings window passes in the platform's key checks.
"""

import json
from pathlib import Path

import browser_flags
import ha_client


FORMAT = "hass-quickpanel-settings"

VERSION = 1

# Refuse anything bigger before parsing it. A real file is a few kilobytes.
MAX_BYTES = 256 * 1024

MAX_NAME_LENGTH = 200

# Section names as they appear in the file, with the label shown to the user.
SECTIONS = {
    "connection": "Connection (Home Assistant address, redirects)",
    "shortcuts": "Entity shortcuts",
    "panel": "Panel shortcut and position",
    "behaviour": "Behaviour (panel unloading, outside clicks, resizing)",
    "panel_size": "Panel size",
    "this_computer": "This computer's taskbar and screen",
}

# One sentence per part, shown under its checkbox in both dialogs.
EXPLANATIONS = {
    "connection": (
        "The Home Assistant address and whether redirects are followed. "
        "The access token is never included."
    ),
    "shortcuts": (
        "Your entity shortcuts: the entity, the action and the keys. An entity "
        "that the other Home Assistant does not have stays saved, but is not registered."
    ),
    "panel": "The keys and the screen position of the panel shortcut.",
    "behaviour": (
        "How the panel behaves: unloading when hidden, closing on an outside "
        "click, resizing, the shortcut screen and the browser memory limit."
    ),
    "panel_size": "The panel's width and height.",
    "this_computer": (
        "The taskbar edge, its thickness and the pinned screen. Screen names "
        "belong to one computer, so this is off by default. "
        "Restoring a screen that is not connected here changes nothing."
    ),
}

# Checked by default in the export dialog. "this_computer" is off because a
# screen name and a taskbar edge belong to one machine.
DEFAULT_EXPORT = {
    "connection": True,
    "shortcuts": True,
    "panel": True,
    "behaviour": True,
    "panel_size": True,
    "this_computer": False,
}

# Behaviour keys that travel between systems. The rest of "behaviour"
# belongs to one machine (see THIS_COMPUTER_KEYS) or is never exported
# (start_with_system, debug_log).
BEHAVIOUR_KEYS = (
    "unload_when_hidden",
    "unload_delay",
    "close_on_outside",
    "resize_enabled",
    "shortcut_screen",
    "limit_browser_memory",
    "browser_memory_mb",
)

THIS_COMPUTER_KEYS = ("taskbar_edge", "taskbar_thickness", "target_screen")

EDGES = ("top", "bottom", "left", "right")

SHORTCUT_SCREENS = ("pinned", "mouse")

BINDING_KEYS = ("entity", "action", "keys", "name", "enabled")


class TransferError(ValueError):
    """The file cannot be used at all. The message is shown to the user."""


# ------------------------------------------------------------------
# Export
# ------------------------------------------------------------------


def _binding_out(binding):

    return {key: binding[key] for key in BINDING_KEYS if key in binding}


def build_export(state, sections, platform_name):
    """The export document for the chosen sections.

    state is the Settings form's state (see SettingsDialog._state). Only the
    keys named below are copied, so the token and the storage choice cannot
    be included, whatever else state holds.
    """

    chosen = [name for name in sections if name in SECTIONS]

    bindings = state.get("bindings", [])

    entity_bindings = [
        _binding_out(item) for item in bindings
        if item.get("entity") != ha_client.PANEL_DOMAIN
    ]

    panel = next(
        (
            _binding_out(item) for item in bindings
            if item.get("entity") == ha_client.PANEL_DOMAIN
        ),
        None,
    )

    behaviour = state.get("behaviour", {})

    out = {}

    if "connection" in chosen:
        out["connection"] = {
            "ha_url": state.get("ha_url", ""),
            "follow_redirects": bool(state.get("follow_redirects", False)),
        }

    if "shortcuts" in chosen:
        out["shortcuts"] = entity_bindings

    if "panel" in chosen and panel is not None:
        out["panel"] = panel

    if "behaviour" in chosen:
        out["behaviour"] = {
            key: behaviour[key] for key in BEHAVIOUR_KEYS if key in behaviour
        }

    if "panel_size" in chosen and "window_size" in state:
        width, height = state["window_size"]
        out["panel_size"] = {"width": int(width), "height": int(height)}

    if "this_computer" in chosen:
        out["this_computer"] = {
            key: behaviour[key] for key in THIS_COMPUTER_KEYS if key in behaviour
        }

    document = {
        "format": FORMAT,
        "version": VERSION,
        "exported_from": platform_name,
        "sections": out,
    }

    # Belt and braces: a token must never reach the file.
    text = json.dumps(document, indent=2, ensure_ascii=False)

    token = state.get("token", "")

    if token and token in text:
        raise TransferError("internal error: the token would have been exported")

    return document


def dumps(document):

    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def default_file_name(when):
    """The suggested export name, for example hass-quickpanel-settings-20261210-143005.json."""

    return f"hass-quickpanel-settings-{when.strftime('%Y%m%d-%H%M%S')}.json"


BACKUP_PREFIX = "settings-before-restore-"
BACKUP_KEEP = 10


def write_backup(state, platform_name, folder, when, keep=BACKUP_KEEP):
    """Write the saved settings as an export file before a restore, and
    keep only the newest `keep` backups. Returns the new file's path."""

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)

    stamp = when.strftime("%Y%m%d-%H%M%S-%f")
    path = folder / f"{BACKUP_PREFIX}{stamp}.json"

    document = build_export(state, list(SECTIONS), platform_name)
    path.write_text(dumps(document), encoding="utf-8")

    # Timestamps in the name sort oldest first.
    old = sorted(folder.glob(f"{BACKUP_PREFIX}*.json"))

    for item in old[:-keep]:
        item.unlink()

    return path


# ------------------------------------------------------------------
# Import
# ------------------------------------------------------------------


class Parsed:
    """What a file offers: validated sections, and notes on what was left out."""

    def __init__(self, sections, notes, exported_from):

        self.sections = sections
        self.notes = notes
        self.exported_from = exported_from


def decode_file(raw):
    """The text of a settings file, from its bytes. Raises TransferError."""

    if len(raw) > MAX_BYTES:
        raise TransferError("The file is too large to be a settings file.")

    try:
        # utf-8-sig also accepts the byte-order mark that some editors add.
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise TransferError("The file is not a text file saved as UTF-8.")


def parse_import(text, reserved_reason, key_problem):
    """Validate a settings file.

    reserved_reason(keys) -> str or None: keys the running system refuses.
    key_problem(keys) -> str or None: keys that cannot be a shortcut at all.

    Raises TransferError when the file is not a usable settings file.
    Problems with single items are not errors: they are skipped and listed
    in Parsed.notes.
    """

    if len(text.encode("utf-8")) > MAX_BYTES:
        raise TransferError("The file is too large to be a settings file.")

    text = text.lstrip("\ufeff")

    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        raise TransferError(
            f"The file is not valid JSON (line {exc.lineno}, column {exc.colno}: "
            f"{exc.msg}). Fix that spot and import again."
        )
    except RecursionError:
        # Deeply nested input, which the parser cannot handle.
        raise TransferError("The file is not valid JSON (it is nested too deeply).")
    except ValueError:
        raise TransferError("The file is not valid JSON.")

    if not isinstance(document, dict) or document.get("format") != FORMAT:
        raise TransferError("This is not a HASS Quickpanel settings file.")

    version = document.get("version")

    if not isinstance(version, int) or isinstance(version, bool):
        raise TransferError("The file has no valid version number.")

    if version > VERSION:
        raise TransferError(
            f"The file uses format version {version}. This version of "
            "HASS Quickpanel reads up to version "
            f"{VERSION}; update the app to import it."
        )

    if version < 1:
        raise TransferError("The file has an unknown version number.")

    raw = document.get("sections")

    if not isinstance(raw, dict):
        raise TransferError("The file has no settings sections.")

    notes = []
    sections = {}

    exported_from = document.get("exported_from")

    if not isinstance(exported_from, str):
        exported_from = "unknown"

    for name, value in raw.items():

        if name not in SECTIONS:
            notes.append(f"Unknown section \"{name}\" was ignored.")
            continue

        try:
            parsed = _section(name, value, reserved_reason, key_problem, notes)
        except (TypeError, ValueError, KeyError, AttributeError, IndexError):
            # Safety net: a part that is still unexpected is skipped, not fatal.
            notes.append(f"{SECTIONS[name]} could not be read and was skipped.")
            continue

        if parsed is not None:
            sections[name] = parsed

    return Parsed(sections, notes, exported_from)


# The keys each part understands. Anything else in a part is ignored and listed.
KNOWN_KEYS = {
    "connection": ("ha_url", "follow_redirects"),
    "shortcuts": BINDING_KEYS,
    "panel": BINDING_KEYS,
    "behaviour": BEHAVIOUR_KEYS,
    "panel_size": ("width", "height"),
    "this_computer": THIS_COMPUTER_KEYS,
}


def _section(name, value, reserved_reason, key_problem, notes):

    if name == "connection":
        parsed = _connection(value, notes)
    elif name == "shortcuts":
        parsed = _bindings(value, reserved_reason, key_problem, notes)
    elif name == "panel":
        parsed = _panel(value, reserved_reason, key_problem, notes)
    elif name == "behaviour":
        parsed = _behaviour(value, notes)
    elif name == "panel_size":
        parsed = _panel_size(value, notes)
    else:
        parsed = _this_computer(value, notes)

    _unknown_keys(name, value, notes)

    return parsed


def _unknown_keys(name, value, notes):
    """Note the keys a part does not use. They are ignored, never imported."""

    items = value if isinstance(value, list) else [value]

    unknown = set()

    for item in items:
        if isinstance(item, dict):
            unknown.update(key for key in item if key not in KNOWN_KEYS[name])

    if name == "connection" and isinstance(value, dict) and "token" in value:
        notes.append("A token in the file was ignored. Tokens are never imported.")
        unknown.discard("token")

    if unknown:
        listed = ", ".join(sorted(str(key) for key in unknown))
        notes.append(f"{SECTIONS[name]}: unknown setting(s) ignored: {listed}.")


def _connection(value, notes):

    if not isinstance(value, dict):
        notes.append("Connection settings were not in the expected form.")
        return None

    url = value.get("ha_url", "")

    if not isinstance(url, str) or len(url) > 2000:
        notes.append("The Home Assistant address was not valid and was skipped.")
        url = None

    elif url.strip() and not ha_client.is_web_address(url.strip()):
        notes.append(
            "The Home Assistant address does not start with http:// or "
            "https:// and was skipped."
        )
        url = None

    redirects = value.get("follow_redirects", False)

    if not isinstance(redirects, bool):
        redirects = False

    return {"ha_url": url.strip() if url is not None else None,
            "follow_redirects": redirects}


def _valid_binding(item, reserved_reason, key_problem, notes):
    """The item as a binding, or None (with a note saying why)."""

    if not isinstance(item, dict):
        notes.append("A shortcut was not in the expected form and was skipped.")
        return None

    entity = item.get("entity")
    action = item.get("action")
    keys = item.get("keys")
    name = item.get("name", entity)

    label = name if isinstance(name, str) and name else str(entity)

    if not isinstance(entity, str) or "." not in entity:
        notes.append(f"{label}: unknown entity, skipped.")
        return None

    domain = entity.split(".", 1)[0]

    if domain not in ha_client.ACTIONS:
        notes.append(f"{label}: {domain} entities are not supported, skipped.")
        return None

    if not isinstance(action, str) or action not in ha_client.ACTIONS[domain]:
        notes.append(f"{label}: unknown action \"{action}\", skipped.")
        return None

    return _finish_binding(entity, action, keys, name, item, label,
                           reserved_reason, key_problem, notes)


def _finish_binding(entity, action, keys, name, item, label,
                    reserved_reason, key_problem, notes):

    if not isinstance(keys, str) or not keys.strip():
        notes.append(f"{label}: no key combination, skipped.")
        return None

    keys = keys.strip()

    problem = key_problem(keys) if key_problem else None

    if problem is None and reserved_reason:
        problem = reserved_reason(keys)

    if problem:
        notes.append(f"{label}: {problem} Skipped.")
        return None

    if not isinstance(name, str) or not name.strip():
        name = str(entity)

    enabled = item.get("enabled", True)

    if not isinstance(enabled, bool):
        enabled = True

    return {
        "entity": entity,
        "action": action,
        "keys": keys,
        "name": name.strip()[:MAX_NAME_LENGTH],
        "enabled": enabled,
    }


def _bindings(value, reserved_reason, key_problem, notes):

    if not isinstance(value, list):
        notes.append("The shortcut list was not in the expected form.")
        return None

    result = []
    used = set()

    for item in value:

        binding = _valid_binding(item, reserved_reason, key_problem, notes)

        if binding is None:
            continue

        if binding["keys"] in used:
            notes.append(f"{binding['name']}: the keys {binding['keys']} are used twice in the file; the second one was skipped.")
            continue

        used.add(binding["keys"])
        result.append(binding)

    return result


def _panel(value, reserved_reason, key_problem, notes):

    if value is None:
        return None

    if not isinstance(value, dict) or value.get("entity") != ha_client.PANEL_DOMAIN:
        notes.append("The panel shortcut was not in the expected form and was skipped.")
        return None

    action = value.get("action")

    position = action.split(":", 1)[1] if isinstance(action, str) and action.startswith("toggle:") else None

    if position not in ha_client.POSITION_CODES:
        notes.append("The panel position was not valid; the panel shortcut was skipped.")
        return None

    return _finish_binding(
        ha_client.PANEL_DOMAIN, action, value.get("keys"), "Panel", value,
        "Panel", reserved_reason, key_problem, notes,
    )


def _behaviour(value, notes):

    if not isinstance(value, dict):
        notes.append("Behaviour settings were not in the expected form.")
        return None

    result = {}

    for key in BEHAVIOUR_KEYS:

        if key not in value:
            continue

        item = value[key]

        if key in ("unload_when_hidden", "resize_enabled", "limit_browser_memory"):
            ok = isinstance(item, bool)
        elif key == "unload_delay":
            ok = _is_int(item, 0, 3600)
        elif key == "browser_memory_mb":
            ok = _is_int(item, browser_flags.MIN_MEMORY_MB, browser_flags.MAX_MEMORY_MB)
        elif key == "shortcut_screen":
            ok = item in SHORTCUT_SCREENS
        else:  # close_on_outside
            ok = (
                isinstance(item, dict)
                and all(isinstance(item.get(k, False), bool) for k in ("tray", "shortcut"))
            )

        if ok:
            result[key] = item
        else:
            notes.append(f"Behaviour setting \"{key}\" was not valid and was skipped.")

    return result


def _panel_size(value, notes):

    if not isinstance(value, dict):
        notes.append("The panel size was not in the expected form.")
        return None

    width = value.get("width")
    height = value.get("height")

    if not (_is_int(width, 1, 10000) and _is_int(height, 1, 10000)):
        notes.append("The panel size was not valid and was skipped.")
        return None

    return {"width": width, "height": height}


def _this_computer(value, notes):

    if not isinstance(value, dict):
        notes.append("This computer's settings were not in the expected form.")
        return None

    result = {}

    if "taskbar_edge" in value:
        if value["taskbar_edge"] in EDGES:
            result["taskbar_edge"] = value["taskbar_edge"]
        else:
            notes.append("The taskbar edge was not valid and was skipped.")

    if "taskbar_thickness" in value:
        if _is_int(value["taskbar_thickness"], 0, 300):
            result["taskbar_thickness"] = value["taskbar_thickness"]
        else:
            notes.append("The taskbar thickness was not valid and was skipped.")

    if "target_screen" in value:
        screen = value["target_screen"]
        if isinstance(screen, str) and len(screen) <= 200:
            result["target_screen"] = screen
        else:
            notes.append("The screen name was not valid and was skipped.")

    return result


def _is_int(value, low, high):

    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high
