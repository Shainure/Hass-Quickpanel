"""StatusNotifierItem tray icon that receives click coordinates.

QSystemTrayIcon drops the (x, y) that the tray host sends with Activate
and ContextMenu, so this registers our own item on the session bus.
"""

import os
import shutil
import subprocess

from PySide6.QtCore import (
    ClassInfo,
    Property,
    QObject,
    Signal,
    Slot,
)
from PySide6.QtDBus import (
    QDBusAbstractAdaptor,
    QDBusConnection,
    QDBusInterface,
    QDBusMessage,
    QDBusObjectPath,
)


ITEM_PATH = "/StatusNotifierItem"

WATCHER_SERVICE = "org.kde.StatusNotifierWatcher"
WATCHER_PATH = "/StatusNotifierWatcher"
WATCHER_INTERFACE = "org.kde.StatusNotifierWatcher"


@ClassInfo({"D-Bus Interface": "org.kde.StatusNotifierItem"})
class _ItemAdaptor(QDBusAbstractAdaptor):

    def __init__(self, item):

        super().__init__(item)

        self._item = item

    # --------------------------------------------------------
    # Properties
    # --------------------------------------------------------

    @Property(str)
    def Category(self):

        return "ApplicationStatus"

    @Property(str)
    def Id(self):

        return self._item.item_id

    @Property(str)
    def Title(self):

        return self._item.title

    @Property(str)
    def Status(self):

        return "Active"

    @Property(str)
    def IconName(self):

        return self._item.icon_name

    @Property(str)
    def IconThemePath(self):

        return self._item.icon_theme_path

    @Property(bool)
    def ItemIsMenu(self):

        return False

    @Property(QDBusObjectPath)
    def Menu(self):

        # No DBusMenu: the host calls ContextMenu(x, y) instead.
        return QDBusObjectPath("/NO_DBUSMENU")

    # --------------------------------------------------------
    # Methods called by the tray host
    # --------------------------------------------------------

    @Slot(int, int)
    def Activate(self, x, y):

        self._item.activated.emit(x, y)

    @Slot(int, int)
    def SecondaryActivate(self, x, y):

        self._item.secondary_activated.emit(x, y)

    @Slot(int, int)
    def ContextMenu(self, x, y):

        self._item.context_requested.emit(x, y)

    @Slot(int, str)
    def Scroll(self, delta, orientation):

        pass


class TrayItem(QObject):

    activated = Signal(int, int)
    secondary_activated = Signal(int, int)
    context_requested = Signal(int, int)

    def __init__(
        self,
        item_id,
        title,
        icon_name,
        icon_theme_path="",
        parent=None,
    ):

        super().__init__(parent)

        self.item_id = item_id
        self.title = title
        self.icon_name = icon_name
        self.icon_theme_path = icon_theme_path

        bus = QDBusConnection.sessionBus()

        self.service = (
            f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        )

        if not bus.registerService(self.service):
            raise RuntimeError(
                "could not own bus name "
                f"{self.service}"
            )

        self._adaptor = _ItemAdaptor(self)

        if not bus.registerObject(ITEM_PATH, self):
            raise RuntimeError(
                "could not register tray item object"
            )

        watcher = QDBusInterface(
            WATCHER_SERVICE,
            WATCHER_PATH,
            WATCHER_INTERFACE,
            bus,
        )

        reply = watcher.call(
            "RegisterStatusNotifierItem",
            self.service,
        )

        if reply.type() == QDBusMessage.MessageType.ErrorMessage:
            raise RuntimeError(
                "StatusNotifierWatcher: "
                f"{reply.errorMessage()}"
            )



def notify(title, text):
    """Show a desktop notification with notify-send (libnotify).

    Failures are printed, never raised: the notice is a courtesy."""

    tool = shutil.which("notify-send")

    if tool is None:
        print(f"Notification not shown (no notify-send): {title}: {text}", flush=True)
        return

    try:
        subprocess.run(
            [tool, "--app-name=HASS Quickpanel", "--expire-time=8000", "--", title, text],
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"Notification failed: {exc}", flush=True)
