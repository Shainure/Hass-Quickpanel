"""HASS Quickpanel, tray process.

Owns the tray icon, the tray menu, Settings, the global shortcuts and the
config. The Home Assistant panel runs in a separate process (panel.py),
started on demand, so this process stays small while the panel is not
needed.
"""

import sys
from pathlib import Path

import app_log

app_log.install()

from backends import info

# On Windows, check HTTPS certificates with the system's own trust store.
# Python's built-in loader only sees the roots stored locally, and Windows
# fetches others on demand (a fresh install lacks the Let's Encrypt root
# until something asks Windows for it), so certificates the browser accepts
# would be refused here.
if info.USES_TRUSTSTORE:

    try:
        import truststore

        truststore.inject_into_ssl()

    except ImportError:
        print("truststore is not installed; using Python's certificate list", flush=True)

from PySide6.QtCore import (
    QLockFile,
    QEvent,
    QObject,
    QProcess,
    QProcessEnvironment,
    QTimer,
    QPoint,
    Qt,
    Signal,
    Slot,
)

from PySide6.QtGui import (
    QGuiApplication,
    QIcon,
)

from PySide6.QtWidgets import (
    QApplication,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import copy
import json
import time
from concurrent.futures import ThreadPoolExecutor

import config
import ha_client
import ha_icon
from constants import (
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    MENU_WIDTH,
    TARGET_SCREEN,
)
from constants import APP_NAME
import version
from backends import autostart
from backends import hotkeys as hotkey_backend
from backends import tray as tray_backend
from backends import window as window_backend
import browser_flags
import migrate
import placement
import state
from settings_dialog import SettingsDialog
from url_dialog import UrlDialog


PANEL_SCRIPT = Path(__file__).resolve().parent / "panel.py"

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"

FALLBACK_ICON = ASSETS_DIR / "hass-quickpanel.svg"

# What starts the app (used for the menu entry and for starting with the system).
LAUNCHER = Path(__file__).resolve().parent.parent / "hass-quickpanel"

# ============================================================
# Move from the old name
# ============================================================

# Settings, browser login data and the autostart entry move from the old
# "HASS Companion" folders once. A running old instance stops this start,
# so its files are not moved underneath it (see migrate.py).
try:

    old_locations, new_locations = migrate.locations()

    migrate.run(old_locations, new_locations)

    info.migrate_legacy_entries()

    autostart.migrate_legacy(
        exec_path=str(LAUNCHER),
        icon_path=str(FALLBACK_ICON),
    )

except migrate.OldInstanceRunning:

    print(
        "HASS Companion (the old name) is still running. Quit it from its "
        "tray menu, then start HASS Quickpanel again.",
        flush=True,
    )

    sys.exit(1)

except Exception as exc:

    # Nothing is deleted unless it was moved, so the old files are still there.
    print(f"Moving from the old name failed: {exc}", flush=True)


# Settings from config.json. The token stays in this process.
app_config = config.load()

app_log.set_enabled(app_config["behaviour"].get("debug_log", False))


def current_icon_path():
    """The HA favicon for the configured instance, else the bundled icon."""

    return ha_icon.get(app_config["ha_url"]) or FALLBACK_ICON



# ============================================================
# Application
# ============================================================

app = QApplication(sys.argv)

app.setApplicationName(APP_NAME)
app.setApplicationDisplayName(APP_NAME)
info.configure_app(app)
app.setQuitOnLastWindowClosed(False)
app.setWindowIcon(QIcon(str(current_icon_path())))


# One tray process per user. The lock is released when the process exits,
# also after a crash.
instance_lock = QLockFile(str(config.CONFIG_DIR / "instance.lock"))

config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)

# 0 = never treat a lock as stale because of its age (Qt does not refresh
# it); a lock left by a dead process is still detected.
instance_lock.setStaleLockTime(0)

if not instance_lock.tryLock(0):

    print("HASS Quickpanel is already running", flush=True)

    sys.exit(0)


# ============================================================
# Persistent settings
# ============================================================

settings = state.open_settings()


# ============================================================
# Persistent WebEngine profile
# ============================================================

def find_screen(name):
    """The current QScreen called name, or the primary screen.

    Qt deletes a QScreen when its monitor is unplugged or switched off, so
    no QScreen is kept between calls. Each use looks it up again by name.
    """

    for screen in app.screens():

        if screen.name() == name:
            return screen

    return app.primaryScreen()


def target_screen():
    """The screen named in the config, else TARGET_SCREEN, else the primary.

    Qt's primary screen is not stable on Wayland: after sleep or a monitor
    switching off, it can move to another output.
    """

    name = app_config["behaviour"].get("target_screen") or TARGET_SCREEN

    return find_screen(name)


# ============================================================
# Home Assistant page
# ============================================================

last_click = None


url_dialog = None


def ask_url_then(callback):
    """First run: ask for the Home Assistant address, then continue.

    Non-blocking: exec() would block the tray's event loop while open.
    """

    global url_dialog

    url_dialog = UrlDialog(app_config["ha_url"])

    def accepted():

        new_config = copy.deepcopy(app_config)
        new_config["ha_url"] = url_dialog.url()

        save_app_config(new_config)

        callback()

    url_dialog.accepted.connect(accepted)

    url_dialog.show()
    url_dialog.raise_()
    url_dialog.activateWindow()


# Where the panel was last opened from: "tray" or "shortcut".


# ============================================================
# Panel process (started on demand, see panel.py)
# ============================================================

class PanelProcess(QObject):

    outside_hidden = Signal()
    size_changed = Signal(int, int)

    def __init__(self, parent):

        super().__init__(parent)

        self.visible = False

        self._process = None
        self._buffer = ""

        self._unload_timer = QTimer(self)
        self._unload_timer.setSingleShot(True)
        self._unload_timer.timeout.connect(self.stop)

    def running(self):

        return (
            self._process is not None
            and self._process.state() != QProcess.ProcessState.NotRunning
        )

    def _start(self):

        if self.running():
            return

        self._buffer = ""

        self._process = QProcess(self)

        # Chromium reads its flags once, at start.
        environment = QProcessEnvironment.systemEnvironment()

        flags = browser_flags.build(
            app_config["behaviour"],
            environment.value("QTWEBENGINE_CHROMIUM_FLAGS", ""),
        )

        if flags:
            environment.insert("QTWEBENGINE_CHROMIUM_FLAGS", flags)

        self._process.setProcessEnvironment(environment)

        self._process.setProgram(sys.executable)
        self._process.setArguments([str(PANEL_SCRIPT)])
        self._process.setProcessChannelMode(
            QProcess.ProcessChannelMode.ForwardedErrorChannel
        )
        self._process.readyReadStandardOutput.connect(self._read)
        self._process.finished.connect(self._finished)
        self._process.start()

        self.push_config()

    def _write(self, line):

        if self.running():
            self._process.write((line + "\n").encode())

    def push_config(self):
        """Send the settings the panel needs. The token is never sent."""

        if not self.running():
            return

        payload = {
            "ha_url": app_config["ha_url"],
            "behaviour": app_config["behaviour"],
        }

        self._write("config " + json.dumps(payload))

    def show_click(self, x, y):

        self._unload_timer.stop()

        self._start()

        window_backend.allow_foreground()

        self.visible = True

        self._write(f"show click {x} {y}")

    def show_position(self, position, screen=None):
        """Show at a position. screen (a name) overrides the pinned screen."""

        self._unload_timer.stop()

        self._start()

        window_backend.allow_foreground()

        self.visible = True

        line = f"show position {position}"

        if screen:
            line += f" {screen}"

        self._write(line)

    def hide(self):

        self.visible = False

        self._write("hide")

        self.schedule_unload()

    def resize(self, width, height):
        """Set the panel's size now, and remember it for the next start."""

        if self.running():

            self._write(f"resize {width} {height}")

        settings = state.open_settings()
        settings.setValue("window/width", width)
        settings.setValue("window/height", height)
        settings.sync()

    def restore_size(self):

        if self.running():

            self._write("restore")

            return

        settings = state.open_settings()
        settings.setValue("window/width", DEFAULT_WIDTH)
        settings.setValue("window/height", DEFAULT_HEIGHT)
        settings.sync()

    def schedule_unload(self):
        """Stop the panel process after the delay, if the option is on."""

        if self.visible or not self.running():
            return

        behaviour = app_config["behaviour"]

        if not behaviour["unload_when_hidden"]:
            return

        delay = max(0, int(behaviour["unload_delay"]))

        print(f"Panel unload in {delay} s", flush=True)

        if delay == 0:

            self.stop()

        else:

            self._unload_timer.start(delay * 1000)

    def stop(self):

        self._unload_timer.stop()

        if not self.running():
            return

        self._write("quit")

        if not self._process.waitForFinished(3000):

            # Kill the whole tree: the panel may have children (Chromium).
            window_backend.kill_process_tree(self._process.processId())

            self._process.kill()
            self._process.waitForFinished(1000)

    def _read(self):

        self._buffer += bytes(self._process.readAllStandardOutput()).decode()

        while "\n" in self._buffer:

            line, self._buffer = self._buffer.split("\n", 1)

            if line.startswith("size "):

                width, height = (int(part) for part in line.split()[1:])

                self.size_changed.emit(width, height)

            if line.startswith("hidden"):

                print(f"Panel {line}", flush=True)

                self.visible = False

                if line.endswith("outside"):

                    self.outside_hidden.emit()

                self.schedule_unload()

    def _finished(self, *_args):

        self.visible = False


panel = PanelProcess(app)


def taskbar_settings(screen=None):
    """(edge, thickness) of the taskbar.

    Read from the screen's work area where the system allows it, else from
    the values in Settings.
    """

    if info.DETECTS_TASKBAR:

        screen = screen or target_screen()

        return placement.detect_taskbar(
            _rect(screen.geometry()),
            _rect(screen.availableGeometry()),
        )

    behaviour = app_config["behaviour"]

    return (
        behaviour.get("taskbar_edge", "top"),
        int(behaviour.get("taskbar_thickness", 56)),
    )


def _rect(rect):

    return (rect.x(), rect.y(), rect.width(), rect.height())


def default_click_point():
    """Where a click on the taskbar would be, if none was given."""

    geometry = target_screen().geometry()

    return placement.default_click_point(
        (geometry.x(), geometry.y(), geometry.width(), geometry.height()),
        taskbar_settings()[0],
    )


last_outside_hide = 0.0


def _on_outside_hidden():

    global last_outside_hide

    last_outside_hide = time.monotonic()


panel.outside_hidden.connect(_on_outside_hidden)


def _on_panel_size(width, height):

    if settings_dialog is not None:

        try:
            settings_dialog.set_panel_size(width, height)
        except RuntimeError:
            pass


panel.size_changed.connect(_on_panel_size)


def show_at(x, y):

    global last_click

    if not ha_client.is_web_address(app_config["ha_url"]):

        ask_url_then(lambda: show_at(x, y))
        return

    last_click = (x, y)

    panel.show_click(x, y)


def toggle_at(x, y):

    tray_menu.hide()

    # The tray click may have been caused by an outside-click hide.
    if time.monotonic() - last_outside_hide < 0.6:
        return

    if panel.visible:

        panel.hide()

    else:

        show_at(x, y)


def shortcut_screen_name(point):
    """Screen for a shortcut-opened panel, or None to use the pinned screen.

    With "mouse", that is the screen under the pointer when the shortcut was
    pressed. Without a pointer position, or if no screen is there, the
    pinned screen is used.
    """

    if app_config["behaviour"].get("shortcut_screen") != "mouse" or point is None:
        return None

    screen = QGuiApplication.screenAt(QPoint(*point))

    return screen.name() if screen is not None else None


def toggle_position(position, point=None):

    if panel.visible:

        panel.hide()

        return

    if not ha_client.is_web_address(app_config["ha_url"]):

        print(
            "Panel shortcut ignored: no Home Assistant URL set",
            file=sys.stderr,
            flush=True,
        )
        return

    panel.show_position(position, shortcut_screen_name(point))


def restore_default_size():

    panel.restore_size()


def restart_app():
    """Quit this copy and start a new one, so startup settings are re-read.

    Hotkeys and the panel are released first, and the instance lock before
    the new copy starts, so the new copy does not see this one as running.
    """

    print("Restarting", flush=True)

    panel.stop()
    hotkeys.unload()

    instance_lock.unlock()

    QProcess.startDetached(
        sys.executable,
        [str(Path(__file__).resolve())],
        str(Path(__file__).resolve().parent),
    )

    app.quit()


class TrayMenu(QWidget):
    """Small popup placed next to the tray icon.

    A plain window placed like the panel, so it looks the same on every
    platform. It hides when it loses focus or after an item is chosen.
    """

    def __init__(self, items):

        super().__init__(
            None,
            window_backend.MENU_FLAGS,
        )

        layout = QVBoxLayout(self)

        layout.setContentsMargins(6, 6, 6, 6)

        layout.setSpacing(2)

        for label, callback in items:

            button = QPushButton(label)

            button.setFlat(True)

            button.clicked.connect(
                lambda _checked=False, cb=callback: self.run(cb)
            )

            layout.addWidget(button)

        self.setFixedWidth(MENU_WIDTH)

        self.setStyleSheet(
            """
            TrayMenu {
                background: rgba(30, 30, 30, 240);
                border-radius: 8px;
            }
            QPushButton {
                color: white;
                text-align: left;
                padding: 6px 10px;
                border-radius: 4px;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 40);
            }
            """
        )

        # Creates the native QWindow so it can be placed.
        self.winId()

        # When the menu was last hidden because it lost focus.
        self.last_deactivate = 0.0

    def run(self, callback):

        self.hide()

        callback()

    def event(self, event):

        if event.type() == QEvent.Type.WindowDeactivate:

            if self.isVisible():
                self.last_deactivate = time.monotonic()

            self.hide()

        return super().event(event)

    def keyPressEvent(self, event):

        if event.key() == Qt.Key.Key_Escape:

            self.hide()
            return

        super().keyPressEvent(event)


def show_tray_menu(x, y):

    if tray_menu.isVisible():

        tray_menu.hide()
        return

    # The click on the tray icon takes focus first, which hides the menu
    # before this right-click arrives. That click should close it, not reopen it.
    if time.monotonic() - tray_menu.last_deactivate < 0.4:
        return

    screen = QGuiApplication.screenAt(
        QPoint(x, y)
    ) or target_screen()

    geometry = screen.geometry()

    tray_menu.adjustSize()

    edge, thickness = taskbar_settings(screen)

    left, top = placement.tray_origin(
        (geometry.x(), geometry.y(), geometry.width(), geometry.height()),
        x,
        y,
        tray_menu.width(),
        tray_menu.height(),
        edge,
        thickness,
    )

    window_backend.configure_window(
        tray_menu.windowHandle(),
        screen,
        left_margin=left - geometry.x(),
        top_margin=top - geometry.y(),
        on_demand_keyboard=True,
    )

    tray_menu.show()

    tray_menu.activateWindow()


tray_menu = TrayMenu([
    (
        "Open Home Assistant",
        lambda: show_at(*(last_click or default_click_point())),
    ),
    (
        "Restore Default Size",
        restore_default_size,
    ),
    (
        "Shortcuts and settings…",
        lambda: open_settings(),
    ),
    (
        "Reload",
        restart_app,
    ),
    (
        "Quit",
        app.quit,
    ),
])


# ============================================================
# System tray
# ============================================================

tray = tray_backend.TrayItem(
    "hass-quickpanel",
    f"{APP_NAME} {version.label()}",
    str(current_icon_path()),
)

tray.activated.connect(
    toggle_at
)

tray.context_requested.connect(
    show_tray_menu
)


# ============================================================
# Home Assistant scripts and global shortcuts
# ============================================================

script_executor = ThreadPoolExecutor(max_workers=2)

# How often the entity list is fetched again while the app runs.
ENTITY_CHECK_SECONDS = 300

# Entity ids Home Assistant reported as present; None until a check worked.
known_entities = None

# Entities that Home Assistant does not have. Their shortcuts stay saved, but
# they are not registered, so a press cannot fail without anyone seeing it.
missing_entities = set()


class _Bridge(QObject):
    """Carries results from worker threads to the UI thread (queued)."""

    notice = Signal(str, str)
    entities_known = Signal(object)

    @Slot(str, str)
    def _show_notice(self, title, text):
        tray_backend.notify(title, text)

    @Slot(object)
    def _entities_received(self, known):
        check_entities(known)


bridge = _Bridge()
bridge.notice.connect(bridge._show_notice)
bridge.entities_known.connect(bridge._entities_received)


def _binding_label(entity_id):

    for binding in app_config["bindings"]:
        if binding["entity"] == entity_id:
            return binding.get("name") or entity_id

    return entity_id


def refresh_missing():
    """Work out which saved bindings point at entities Home Assistant lacks.

    Returns True when the set changed. The caller re-registers shortcuts."""

    global missing_entities

    if known_entities is None:
        return False

    wanted = {
        binding["entity"]
        for binding in app_config["bindings"]
        if binding["entity"] != ha_client.PANEL_DOMAIN
    }

    new_missing = wanted - known_entities

    if new_missing == missing_entities:
        return False

    missing_entities = new_missing

    if missing_entities:
        print(
            "Not in Home Assistant, not registered: "
            + ", ".join(sorted(missing_entities)),
            file=sys.stderr,
            flush=True,
        )

    return True


def check_entities(known):
    """Record the entities Home Assistant reported. None means it could not be asked."""

    global known_entities

    if known is None:
        return

    known_entities = set(known)

    if refresh_missing():
        apply_shortcuts()


def fetch_known_entities():
    """Ask Home Assistant which entities exist (worker thread)."""

    cfg = app_config

    if not cfg["ha_url"] or not cfg["token"]:
        return

    try:
        entities = ha_client.list_entities(
            cfg["ha_url"],
            cfg["token"],
            follow_redirects=cfg.get("follow_redirects", False),
        )

    except ha_client.HAError as exc:
        print(f"Could not check entities: {exc}", file=sys.stderr, flush=True)
        return

    bridge.entities_known.emit({item["entity_id"] for item in entities})

# After a restart of whatever holds the shortcuts (KWin on Linux) they are
# gone, and it can take a while before the new one accepts them.
SESSION_RETRY_DELAY_MS = 2000
SESSION_RETRIES = 5


def on_session_restarted(attempt=0):
    """The shortcut host restarted: reload the shortcuts and stop the panel
    (its window belonged to the old session) so the next click starts a
    fresh one. Shortcuts are retried while the host is not ready yet."""

    if attempt == 0:

        print(
            "Reloading shortcuts and stopping the panel after a restart",
            flush=True,
        )

        panel.stop()

        # Windows of the old session: close what is cheap to reopen.
        tray_menu.hide()

        if url_dialog is not None:
            url_dialog.close()

    if apply_shortcuts():
        return

    if attempt < SESSION_RETRIES:

        QTimer.singleShot(
            SESSION_RETRY_DELAY_MS,
            lambda: on_session_restarted(attempt + 1),
        )

    else:

        print("Gave up reloading shortcuts after a restart", flush=True)


hotkeys = hotkey_backend.Hotkeys(
    lambda action_id, point=None: run_binding(action_id, point),
    lambda: on_session_restarted(),
)

def action_id_for(binding):
    """Stable shortcut id for one entity + action pair."""

    return f"{binding['entity']}__{binding['action']}"


def run_binding(action_id, point=None):
    """Run a shortcut. point is the pointer position (x, y) when known."""

    entity_id, _sep, action = action_id.rpartition("__")

    # The D-Bus call can come from any process in the session. Run only what
    # a saved binding asks for, so an arbitrary entity or service is never called.
    if entity_id == ha_client.PANEL_DOMAIN:

        position = action.split(":", 1)[-1]

        if position not in ha_client.POSITION_CODES:
            print(f"Refused unknown panel action: {action_id}", file=sys.stderr, flush=True)
            return

        toggle_position(position, point)
        return

    if not any(action_id_for(item) == action_id for item in app_config["bindings"]):
        print(f"Refused action with no saved binding: {action_id}", file=sys.stderr, flush=True)
        return

    cfg = app_config

    label = _binding_label(entity_id)

    if not cfg["token"]:

        print(
            f"Cannot run {entity_id}: no access token set",
            file=sys.stderr,
            flush=True,
        )
        bridge.notice.emit(
            f"{label} did not run",
            "No access token is set. Add one in Settings.",
        )
        return

    def work():

        try:

            ha_client.call_action(
                cfg["ha_url"],
                cfg["token"],
                entity_id,
                action,
                follow_redirects=cfg.get("follow_redirects", False),
            )

            print(
                f"Ran {action} on {entity_id}",
                flush=True,
            )

        except ha_client.HAError as exc:

            print(
                f"{action} on {entity_id} failed: {exc}",
                file=sys.stderr,
                flush=True,
            )
            bridge.notice.emit(f"{label} did not run", str(exc))

        except Exception as exc:  # a worker error must not vanish silently

            print(
                f"{action} on {entity_id} failed: {exc!r}",
                file=sys.stderr,
                flush=True,
            )
            bridge.notice.emit(
                f"{label} did not run",
                "Unexpected error, see the app log.",
            )

    script_executor.submit(work)


def apply_shortcuts():
    """Register every saved binding with Windows (replaces all).

    Returns False when a shortcut could not be registered."""

    entries = []

    for binding in app_config["bindings"]:

        if not binding.get("keys") or not binding.get("enabled", True):
            continue

        if binding["entity"] in missing_entities:
            continue

        domain = binding["entity"].split(".", 1)[0]

        try:
            label = ha_client.action_label(domain, binding["action"])
        except KeyError:
            label = binding["action"]

        entries.append((
            action_id_for(binding),
            f"{binding.get('name', binding['entity'])}: {label}",
            binding["keys"],
        ))

    try:
        hotkeys.apply(entries)
    except RuntimeError as exc:
        print(
            f"Could not apply shortcuts: {exc}",
            file=sys.stderr,
            flush=True,
        )
        return False

    return True



# ============================================================
# Saving settings
# ============================================================

def save_app_config(new_config):

    global app_config, known_entities, missing_entities

    old_url = app_config["ha_url"]
    old_token = app_config["token"]

    old_flags = browser_flags.build(app_config["behaviour"])

    # The size is kept in the state file, where the panel reads it.
    size = new_config.pop("window_size", None)

    autostart.set_enabled(
        new_config["behaviour"].get("start_with_system", False),
        exec_path=str(LAUNCHER),
        icon_path=str(current_icon_path()),
    )

    app_config = new_config

    app_log.set_enabled(app_config["behaviour"].get("debug_log", False))

    if size is not None:
        panel.resize(*size)

    # Raises if the token cannot be saved (for example Credential Manager refused).
    config.save(app_config)

    if (app_config["ha_url"], app_config["token"]) != (old_url, old_token):

        # The old entity list was for the old server; ask the new one.
        known_entities = None
        missing_entities = set()
        script_executor.submit(fetch_known_entities)

    refresh_missing()
    apply_shortcuts()

    panel.push_config()

    # Browser flags are read when the panel starts. A hidden panel is
    # stopped so the next one picks them up; a shown one keeps its flags
    # until it next starts.
    if browser_flags.build(app_config["behaviour"]) != old_flags and not panel.visible:
        panel.stop()

    if not panel.visible:
        panel.schedule_unload()

    if app_config["ha_url"] and app_config["ha_url"] != old_url:

        # The tray icon is read at startup, so a new favicon shows after
        # a restart. Fetch it now so the restart picks it up.
        ha_icon.get(app_config["ha_url"])


settings_dialog = None


def open_settings():

    global settings_dialog

    if settings_dialog is not None:

        try:
            if settings_dialog.isVisible():
                settings_dialog.raise_()
                settings_dialog.activateWindow()
                return
        except RuntimeError:
            # The dialog was deleted after it closed.
            pass

    settings_dialog = SettingsDialog(
        copy.deepcopy(app_config),
        save_app_config,
        on_entities=check_entities,
    )

    # Free the dialog's widgets when it closes; it is rebuilt on next open.
    settings_dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

    settings_dialog.show()
    settings_dialog.raise_()
    settings_dialog.activateWindow()


# ============================================================
# Start (the tray process stays hidden until the tray icon is clicked)
# ============================================================

app.aboutToQuit.connect(panel.stop)
app.aboutToQuit.connect(hotkeys.unload)

info.on_tray_start(
    exec_path=str(LAUNCHER),
    icon_path=str(current_icon_path()),
)

autostart.set_enabled(
    app_config["behaviour"].get("start_with_system", False),
    exec_path=str(LAUNCHER),
    icon_path=str(current_icon_path()),
)

apply_shortcuts()

script_executor.submit(fetch_known_entities)

# Re-check now and then, so a renamed entity that comes back is registered
# again without a restart.
entity_timer = QTimer()
entity_timer.setInterval(ENTITY_CHECK_SECONDS * 1000)
entity_timer.timeout.connect(lambda: script_executor.submit(fetch_known_entities))
entity_timer.start()

sys.exit(
    app.exec()
)
