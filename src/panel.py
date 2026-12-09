"""The panel process: the Home Assistant web view and its window.

Started on demand by the tray process (main.py). It reads commands on
stdin, one per line, and reports "hidden <reason>" on stdout when the
panel hides. The tray process stops it when it is no longer needed.

Commands:
    config <json>          ha_url and behaviour from the tray process
    show click <x> <y>     show under a tray click
    show position <name>   show at one of nine screen positions
    hide                   hide the panel
    restore                restore the default size
    quit                   save the size and exit
"""

import json
import os
import sys
import threading
import time
from pathlib import Path

import app_log

app_log.install()

from PySide6.QtCore import (
    QEvent,
    QObject,
    QPoint,
    QSettings,
    Signal,
    Slot,
    QStandardPaths,
    QTimer,
    QUrl,
    Qt,
)

from PySide6.QtGui import (
    QGuiApplication,
    QIcon,
    QKeySequence,
    QRegion,
    QShortcut,
)

from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QWidget,
)

from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
)

from PySide6.QtWebEngineWidgets import (
    QWebEngineView,
)

import config
import ha_icon
import placement
from constants import (
    APP_NAME,
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    EDGE_MARGIN,
    MIN_HEIGHT,
    MIN_WIDTH,
    ORG_NAME,
    PROFILE_NAME,
    RESIZE_BORDER,
    TARGET_SCREEN,
)
from backends import info
from backends import window as window_backend
import ha_client


FALLBACK_ICON = Path(__file__).resolve().parent.parent / "assets" / "hass-companion.svg"

# Settings received from the tray process. The token never reaches here.
app_config = config.default_config()


app = QApplication(sys.argv)

app.setApplicationName(APP_NAME)
info.configure_app(app)
app.setApplicationDisplayName(APP_NAME)
app.setOrganizationName(ORG_NAME)
app.setQuitOnLastWindowClosed(False)
app.setWindowIcon(QIcon(str(FALLBACK_ICON)))


# ============================================================
# Persistent settings
# ============================================================


settings = QSettings(
    ORG_NAME,
    APP_NAME,
)


# ============================================================
# Persistent WebEngine profile
# ============================================================


data_location = QStandardPaths.writableLocation(
    QStandardPaths.StandardLocation.AppDataLocation
)

webengine_path = Path(data_location) / "webengine"

webengine_path.mkdir(
    parents=True,
    exist_ok=True,
)

profile = QWebEngineProfile(
    PROFILE_NAME,
    app,
)

profile.setPersistentStoragePath(
    str(webengine_path)
)

profile.setCachePath(
    str(webengine_path / "cache")
)

profile.setPersistentCookiesPolicy(
    QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
)


# ============================================================
# Default screen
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


page = QWebEnginePage(
    profile
)


# A page that runs out of memory loses its renderer process. Reload it, but
# not in a loop: after RELOAD_LIMIT reloads within RELOAD_WINDOW seconds,
# show a message instead.
RELOAD_LIMIT = 3
RELOAD_WINDOW = 60

CRASH_HTML = (
    "<body style='font-family: sans-serif; padding: 2em'>"
    "<h3>The page stopped</h3>"
    "<p>It ran out of memory or crashed several times in a row. If you "
    "limited the browser's memory in Settings, raise the limit or turn it "
    "off, then open the panel again.</p></body>"
)

reload_times = []
reload_when_shown = False


def reload_page():

    now = time.monotonic()

    reload_times[:] = [t for t in reload_times if now - t < RELOAD_WINDOW]

    if len(reload_times) >= RELOAD_LIMIT:

        print("The page keeps stopping; not reloading it again", flush=True)

        page.setHtml(CRASH_HTML)

        return

    reload_times.append(now)

    QTimer.singleShot(
        500,
        lambda: page.triggerAction(QWebEnginePage.WebAction.Reload),
    )


def on_render_process_terminated(status, exit_code):

    global reload_when_shown

    if status == QWebEnginePage.RenderProcessTerminationStatus.NormalTerminationStatus:
        return

    print(f"The page's renderer stopped: {status.name} (code {exit_code})", flush=True)

    if window.isVisible():
        reload_page()
    else:
        # Nobody is looking; reload when the panel is shown again.
        reload_when_shown = True


page.renderProcessTerminated.connect(on_render_process_terminated)


# ============================================================
# Main window
# ============================================================

window = QWebEngineView()

# The window type for this system (see backends). It must be set before the
# native window is created.
window.setWindowFlags(window_backend.PANEL_FLAGS)

window.setWindowTitle(
    "Home Assistant"
)

window.setMinimumSize(
    MIN_WIDTH,
    MIN_HEIGHT
)

window.setPage(
    page
)


# ============================================================
# Restore size
# ============================================================

saved_width = settings.value(
    "window/width",
    DEFAULT_WIDTH,
    type=int,
)

saved_height = settings.value(
    "window/height",
    DEFAULT_HEIGHT,
    type=int,
)

window.resize(
    max(MIN_WIDTH, saved_width),
    max(MIN_HEIGHT, saved_height),
)


# ============================================================
# Load Home Assistant
# ============================================================

if app_config["ha_url"]:

    window.setUrl(
        QUrl(app_config["ha_url"])
    )


# ============================================================
# Native window handle
# ============================================================

window.winId()

qt_window = window.windowHandle()

if qt_window is None:

    print(
        "ERROR: Could not obtain QWindow handle.",
        file=sys.stderr,
    )

    sys.exit(1)


# ============================================================

# Panel placement
#
# panel_origin is the panel's top-left in global screen
# coordinates. Resizing works from panel_origin plus the pointer
# position inside the panel.
# ============================================================

panel_screen_name = None
panel_origin = QPoint()


def current_panel_screen():
    """The screen the panel is on now, looked up fresh.

    Returns None when that monitor has been removed. Resizing must then stop:
    panel_origin is in the removed screen's space, and clamping it against
    another screen would make the panel jump.
    """

    if panel_screen_name is None:
        return target_screen()

    for screen in app.screens():

        if screen.name() == panel_screen_name:
            return screen

    return None


def panel_window_handle():
    """The panel's current QWindow.

    Do not cache it: setUrl() on a web view that is not shown yet
    deletes its native window, which leaves a cached handle dangling.
    """

    window.winId()

    return window.windowHandle()


def set_panel_origin(screen, global_x, global_y):
    """Move the panel so its top-left is at global (x, y)."""

    global panel_screen_name, panel_origin

    panel_screen_name = screen.name()

    panel_origin = QPoint(
        global_x,
        global_y,
    )

    geometry = screen.geometry()

    # Margins are relative to the screen's top-left.
    window_backend.configure_window(
        panel_window_handle(),
        screen,
        left_margin=global_x - geometry.x(),
        top_margin=global_y - geometry.y(),
        on_demand_keyboard=True,
    )


def screen_tuple(screen):

    geometry = screen.geometry()

    return (geometry.x(), geometry.y(), geometry.width(), geometry.height())


def taskbar_settings(screen=None):
    """(edge, thickness) of the taskbar.

    Where the system allows it, read from the screen's work area each time,
    so a moved taskbar and a taskbar on another monitor are followed. Without
    a screen: the panel's own screen. Otherwise the values from Settings.
    """

    if not info.DETECTS_TASKBAR:

        behaviour = app_config["behaviour"]

        return (
            behaviour.get("taskbar_edge", "top"),
            int(behaviour.get("taskbar_thickness", 56)),
        )

    screen = screen or current_panel_screen() or target_screen()

    available = screen.availableGeometry()

    return placement.detect_taskbar(
        screen_tuple(screen),
        (available.x(), available.y(), available.width(), available.height()),
    )


def place_window(x, y):
    """Put the panel next to the taskbar icon clicked at global (x, y)."""

    screen = QGuiApplication.screenAt(
        QPoint(x, y)
    ) or target_screen()

    edge, thickness = taskbar_settings(screen)

    left, top = placement.tray_origin(
        screen_tuple(screen),
        x,
        y,
        window.width(),
        window.height(),
        edge,
        thickness,
    )

    set_panel_origin(screen, left, top)


def default_click_point():
    """Where a click on the taskbar would be, if none was given."""

    return placement.default_click_point(
        screen_tuple(target_screen()),
        taskbar_settings()[0],
    )


def place_at_position(name, screen_name=None):
    """Place the panel at one of the nine screen positions.

    screen_name, when given, is used instead of the pinned screen. A name
    that is not connected falls back to the primary screen.
    """

    screen = find_screen(screen_name) if screen_name else target_screen()

    edge, thickness = taskbar_settings(screen)

    left, top = placement.position_origin(
        screen_tuple(screen),
        name,
        window.width(),
        window.height(),
        edge,
        thickness,
    )

    set_panel_origin(screen, left, top)


place_window(*default_click_point())


# ============================================================
# Resize overlay
# ============================================================


ALL_EDGES = frozenset({"left", "right", "top", "bottom"})

# Edges the user may resize, for the panel as it was opened. Set on show.
allowed_edges = set(ALL_EDGES)


def resize_edges_for(source, position):
    """Which edges can be resized.

    Opened from the tray icon: every edge except the taskbar's side.
    Opened by a shortcut at a position: every edge except the sides the
    panel is anchored to (a corner anchors two sides, the centre none).
    """

    if not app_config["behaviour"].get("resize_enabled", True):
        return set()

    if source == "tray":

        return set(ALL_EDGES) - {taskbar_settings()[0]}

    vertical, horizontal = ha_client.POSITION_CODES[position]

    excluded = set()

    if vertical in ("top", "bottom"):
        excluded.add(vertical)

    if horizontal in ("left", "right"):
        excluded.add(horizontal)

    return set(ALL_EDGES) - excluded


class ResizeOverlay(QWidget):
    """Transparent strips on the left, right and bottom edges.

    Pointer positions are converted to global coordinates with
    panel_origin, so the edge can move while it is being dragged.
    """

    def __init__(self):

        super().__init__(window)

        self.setMouseTracking(True)

        self.setAttribute(
            Qt.WidgetAttribute.WA_NoSystemBackground,
            True,
        )

        self.setStyleSheet(
            "background: transparent;"
        )

        self.active = False
        self.edges = set()

        # Resize steps are coalesced: at most one per frame, so the
        # compositor can apply each move before the next one is computed.
        self._pending = None
        self._apply_timer = QTimer(self)
        self._apply_timer.setSingleShot(True)
        self._apply_timer.setInterval(16)
        self._apply_timer.timeout.connect(self._apply_pending)

        # Distance from the pointer to the grabbed edge, so the
        # edge does not jump when the drag starts.
        self.grab_left = 0
        self.grab_right = 0
        self.grab_bottom = 0

        self.start_left = 0
        self.start_right = 0
        self.start_bottom = 0
        self.grab_top = 0

        self.size_label = QLabel(self)

        self.size_label.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents
        )

        self.size_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self.size_label.setStyleSheet(
            """
            QLabel {
                background: rgba(0, 0, 0, 190);
                color: white;
                border-radius: 6px;
                padding: 6px 12px;
                font-size: 14px;
            }
            """
        )

        self.size_label.hide()

    # --------------------------------------------------------
    # Geometry
    # --------------------------------------------------------

    def update_geometry(self):

        self.setGeometry(
            window.rect()
        )

        self.update_mask()

        self.raise_()

    def update_mask(self):

        width = max(1, self.width())
        height = max(1, self.height())

        border = RESIZE_BORDER

        strips = {
            "left": (0, 0, min(border, width), height),
            "right": (max(0, width - border), 0, min(border, width), height),
            "top": (0, 0, width, min(border, height)),
            "bottom": (0, max(0, height - border), width, min(border, height)),
        }

        region = QRegion()

        for edge in allowed_edges:

            region = region.united(QRegion(*strips[edge]))

        self.setMask(region)

    # --------------------------------------------------------
    # Edges and cursor
    # --------------------------------------------------------

    def edges_at(self, position):

        edges = set()

        if "left" in allowed_edges and position.x() < RESIZE_BORDER:
            edges.add("left")

        if "right" in allowed_edges and position.x() >= self.width() - RESIZE_BORDER:
            edges.add("right")

        if "top" in allowed_edges and position.y() < RESIZE_BORDER:
            edges.add("top")

        if "bottom" in allowed_edges and position.y() >= self.height() - RESIZE_BORDER:
            edges.add("bottom")

        return edges

    def update_cursor(self, edges):

        horizontal = bool(edges & {"left", "right"})
        vertical = bool(edges & {"top", "bottom"})

        if horizontal and vertical:

            # Top-left and bottom-right share one diagonal, the others the other.
            if ("left" in edges) == ("top" in edges):
                self.setCursor(Qt.CursorShape.SizeFDiagCursor)
            else:
                self.setCursor(Qt.CursorShape.SizeBDiagCursor)

        elif horizontal:
            self.setCursor(Qt.CursorShape.SizeHorCursor)

        elif vertical:
            self.setCursor(Qt.CursorShape.SizeVerCursor)

        else:
            self.unsetCursor()

    # --------------------------------------------------------
    # Resize
    # --------------------------------------------------------

    def begin_resize(self, pos, edges):

        self.active = True
        self.edges = set(edges)

        self.start_left = panel_origin.x()
        self.start_right = panel_origin.x() + window.width()
        self.start_bottom = panel_origin.y() + window.height()

        if "top" in edges:
            self.grab_top = pos.y()

        if "left" in edges:
            self.grab_left = pos.x()

        if "right" in edges:
            self.grab_right = window.width() - pos.x()

        if "bottom" in edges:
            self.grab_bottom = window.height() - pos.y()

        self.show_size()

    def continue_resize(self, pos):

        panel_monitor = current_panel_screen()

        if panel_monitor is None:
            return

        # Global pointer position from the panel origin.
        pointer_x = panel_origin.x() + pos.x()
        pointer_y = panel_origin.y() + pos.y()

        left = panel_origin.x()
        top = panel_origin.y()
        right = left + window.width()
        bottom = top + window.height()

        if "left" in self.edges:

            left = min(
                pointer_x - self.grab_left,
                self.start_right - MIN_WIDTH,
            )

            left = max(
                left,
                panel_monitor.geometry().x(),
            )

            right = self.start_right

        if "right" in self.edges:

            right = max(
                pointer_x + self.grab_right,
                left + MIN_WIDTH,
            )

        if "top" in self.edges:

            top = min(
                pointer_y - self.grab_top,
                self.start_bottom - MIN_HEIGHT,
            )

            top = max(
                top,
                panel_monitor.geometry().y(),
            )

            bottom = self.start_bottom

        if "bottom" in self.edges:

            bottom = max(
                pointer_y + self.grab_bottom,
                top + MIN_HEIGHT,
            )

        width = right - left
        height = bottom - top

        if left != panel_origin.x() or top != panel_origin.y():

            set_panel_origin(
                panel_monitor,
                left,
                top,
            )

        window.resize(
            width,
            height,
        )

        self.update_geometry()

        self.show_size()

    def _apply_pending(self):

        if self.active and self._pending is not None:

            pos, self._pending = self._pending, None

            self.continue_resize(pos)

    def finish_resize(self):

        if not self.active:
            return

        self._apply_timer.stop()
        self._apply_pending()

        self.active = False
        self.edges.clear()

        save_window_size()

        # Tell the tray process, so an open Settings window can follow.
        send(f"size {window.width()} {window.height()}")

        self.hide_size()

    # --------------------------------------------------------
    # Size label (drawn inside the window)
    # --------------------------------------------------------

    def show_size(self):

        self.size_label.setText(
            f"{window.width()} × {window.height()}"
        )

        self.size_label.adjustSize()

        self.size_label.move(
            self.width()
            - self.size_label.width()
            - 16,
            self.height()
            - self.size_label.height()
            - 16,
        )

        self.size_label.show()

        self.size_label.raise_()

    def hide_size(self):

        self.size_label.hide()

    # --------------------------------------------------------
    # Mouse events
    # --------------------------------------------------------

    def mousePressEvent(self, event):

        if event.button() != Qt.MouseButton.LeftButton:

            event.ignore()
            return

        pos = event.position().toPoint()

        edges = self.edges_at(pos)

        if edges:

            self.begin_resize(pos, edges)

            event.accept()
            return

        event.ignore()

    def mouseMoveEvent(self, event):

        pos = event.position().toPoint()

        if self.active:

            self._pending = pos

            if not self._apply_timer.isActive():
                self._apply_timer.start()

        else:

            self.update_cursor(
                self.edges_at(pos)
            )

        event.accept()

    def mouseReleaseEvent(self, event):

        if event.button() == Qt.MouseButton.LeftButton:

            self.finish_resize()

            event.accept()
            return

        event.ignore()

    def resizeEvent(self, event):

        self.update_mask()

        super().resizeEvent(event)


resize_overlay = ResizeOverlay()

resize_overlay.update_geometry()


# ============================================================
# Window event watcher
# ============================================================


class WindowResizeWatcher(QObject):

    def eventFilter(self, obj, event):

        global was_activated

        if event.type() == QEvent.Type.MouseButtonPress:

            # Clicks anywhere inside the panel window (including the web view).
            if obj is window or (
                isinstance(obj, QWidget) and window.isAncestorOf(obj)
            ):
                was_activated = True

        if event.type() == QEvent.Type.Resize:

            resize_overlay.update_geometry()

        elif event.type() == QEvent.Type.WindowDeactivate:

            # Focus moved elsewhere: a click outside the panel.
            behaviour = app_config["behaviour"]["close_on_outside"]

            if (
                window.isVisible()
                and behaviour.get(panel_opened_by, False)
                and was_activated
            ):

                hide_window("outside")

        return False


resize_watcher = WindowResizeWatcher(
    app
)

window.installEventFilter(
    resize_watcher
)



# ============================================================
# Save size
# ============================================================


def save_window_size():

    settings.setValue(
        "window/width",
        window.width(),
    )

    settings.setValue(
        "window/height",
        window.height(),
    )

    settings.sync()


# ============================================================
# Restore default window size
# ============================================================

def restore_default_size():

    if resize_overlay.active:
        resize_overlay.finish_resize()

    window.resize(
        DEFAULT_WIDTH,
        DEFAULT_HEIGHT,
    )

    save_window_size()

    resize_overlay.update_geometry()


# ============================================================
# Show / hide
# ============================================================




# ============================================================
# Show / hide, reported to the tray process
# ============================================================

panel_opened_by = None

# Where the panel was last shown at a position (None when shown by a click).
panel_position = None

# Set when the user clicks inside the panel. Losing focus only counts as
# an outside click after that: the compositor can move focus by itself
# shortly after the panel opens.
was_activated = False


def send(line):

    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def watch_child_widgets():
    """Also see clicks on the window's child widgets (the web view).

    An application-wide event filter crashes PySide on some WebEngine
    objects, so only widgets of this window are watched.
    """

    for widget in window.findChildren(QWidget):

        if not widget.property("hass_watched"):

            widget.installEventFilter(resize_watcher)
            widget.setProperty("hass_watched", True)


def show_panel(source, click=None, position=None, screen=None):

    global panel_opened_by, was_activated, allowed_edges, panel_position
    global reload_when_shown

    panel_opened_by = source
    panel_position = None if click is not None else position
    was_activated = False

    allowed_edges = resize_edges_for(source, panel_position)

    if click is not None:
        place_window(*click)
    else:
        place_at_position(position, screen)

    watch_child_widgets()

    page.setLifecycleState(QWebEnginePage.LifecycleState.Active)

    if reload_when_shown:

        reload_when_shown = False

        reload_page()

    window.show()

    resize_overlay.update_geometry()

    resize_overlay.show()

    window.raise_()

    window.activateWindow()


def freeze_page():
    """Stop a hidden page from running.

    A hidden page otherwise keeps running its scripts, and a live dashboard
    keeps a renderer busy (over half a core in a test). A frozen page uses
    no CPU, and wakes by itself when the panel is shown again.
    """

    if not window.isVisible():
        page.setLifecycleState(QWebEnginePage.LifecycleState.Frozen)


def hide_window(reason="hide"):

    if not window.isVisible():
        return

    save_window_size()

    if resize_overlay.active:

        resize_overlay.finish_resize()

    resize_overlay.hide()

    window.hide()

    # The page only counts as hidden once Qt has processed the hide.
    QTimer.singleShot(300, freeze_page)

    send(f"hidden {reason}")


def apply_config(new_config):

    global app_config, allowed_edges

    old_url = app_config.get("ha_url", "")

    app_config = new_config

    app_log.set_enabled(app_config.get("behaviour", {}).get("debug_log", False))

    allowed_edges = resize_edges_for(
        panel_opened_by or "tray",
        panel_position,
    )
    resize_overlay.update_mask()

    if app_config["ha_url"] and app_config["ha_url"] != old_url:

        window.setUrl(QUrl(app_config["ha_url"]))

        app.setWindowIcon(QIcon(str(
            ha_icon.get(app_config["ha_url"]) or FALLBACK_ICON
        )))


def handle_command(line):

    command, _sep, argument = line.strip().partition(" ")

    if command == "config":

        apply_config(json.loads(argument))

    elif command == "show":

        kind, _sep, value = argument.partition(" ")

        if kind == "click":

            x, y = (int(part) for part in value.split())

            show_panel("tray", click=(x, y))

        else:

            # "NAME" or "NAME SCREEN": the screen is the one under the pointer.
            name, _sep, screen = value.partition(" ")

            show_panel("shortcut", position=name, screen=screen or None)

    elif command == "hide":

        hide_window("hide")

    elif command == "restore":

        restore_default_size()

    elif command == "resize":

        width, height = (int(part) for part in argument.split())

        window.resize(
            max(MIN_WIDTH, width),
            max(MIN_HEIGHT, height),
        )

        resize_overlay.update_geometry()

        save_window_size()

    elif command == "quit":

        save_window_size()

        app.quit()


# ============================================================
# Commands from the tray process (stdin)
# ============================================================

class CommandReader(QObject):
    """Reads commands on a thread: QSocketNotifier cannot watch a pipe on Windows."""

    line = Signal(str)
    closed = Signal()

    def run(self):

        # Raw reads: a buffered readline() would hold a lock that Python
        # cannot take back when the process shuts down with this thread
        # still waiting.
        descriptor = sys.stdin.fileno()

        pending = b""

        while True:

            try:
                data = os.read(descriptor, 65536)
            except OSError:
                data = b""

            if not data:

                # The tray process went away.
                self.closed.emit()
                return

            pending += data

            while b"\n" in pending:

                raw, pending = pending.split(b"\n", 1)

                text = raw.decode("utf-8").strip()

                if text:
                    self.line.emit(text)


class CommandDispatcher(QObject):
    """Lives on the main thread, so queued signals run handle_command there."""

    @Slot(str)
    def dispatch(self, text):

        handle_command(text)


command_reader = CommandReader()

command_dispatcher = CommandDispatcher()

# The reader thread emits; these run on the main thread.
command_reader.line.connect(
    command_dispatcher.dispatch,
    Qt.ConnectionType.QueuedConnection,
)
command_reader.closed.connect(app.quit, Qt.ConnectionType.QueuedConnection)

threading.Thread(target=command_reader.run, daemon=True).start()


# ============================================================
# ESC
# ============================================================

escape_shortcut = QShortcut(
    QKeySequence(
        Qt.Key.Key_Escape
    ),
    window,
)

escape_shortcut.setContext(
    Qt.ShortcutContext.ApplicationShortcut
)

escape_shortcut.activated.connect(
    lambda: hide_window("hide")
)


send("ready")

sys.exit(
    app.exec()
)
