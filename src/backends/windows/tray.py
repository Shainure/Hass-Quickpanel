"""Tray icon through QSystemTrayIcon.

On Windows Qt reports clicks reliably, and the cursor position is real,
so no custom StatusNotifierItem is needed. Emits the same signals the
Linux tray item did: activated(x, y) for a left click and
context_requested(x, y) for a right click, in global screen coordinates.
"""

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QCursor, QIcon
from PySide6.QtWidgets import QSystemTrayIcon


# The icon that notify() shows balloons from: the last one created.
_current = None


def notify(title, text):
    """Show a balloon from the tray icon. Does nothing without an icon."""

    if _current is None:
        print(f"Notification not shown (no tray icon): {title}: {text}", flush=True)
        return

    _current._icon.showMessage(
        title,
        text,
        QSystemTrayIcon.MessageIcon.Warning,
        8000,
    )


class TrayItem(QObject):

    activated = Signal(int, int)
    secondary_activated = Signal(int, int)
    context_requested = Signal(int, int)

    def __init__(self, item_id, title, icon_path, parent=None):

        super().__init__(parent)

        self.item_id = item_id

        icon = QIcon(icon_path)

        self._icon = QSystemTrayIcon(icon, self)

        global _current
        _current = self

        self._icon.setToolTip(title)

        self._icon.activated.connect(self._on_activated)

        self._icon.show()

        print(
            f"Tray icon shown (tray available: "
            f"{QSystemTrayIcon.isSystemTrayAvailable()}, "
            f"icon empty: {icon.isNull()}, file: {icon_path})",
            flush=True,
        )

    def _on_activated(self, reason):

        # The click just happened, so the cursor is still over the icon.
        position = QCursor.pos()

        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.activated.emit(position.x(), position.y())

        elif reason == QSystemTrayIcon.ActivationReason.Context:
            self.context_requested.emit(position.x(), position.y())

        elif reason == QSystemTrayIcon.ActivationReason.MiddleClick:
            self.secondary_activated.emit(position.x(), position.y())
