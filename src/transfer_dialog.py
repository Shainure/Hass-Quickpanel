"""The export and import dialogs opened from Settings (see config_transfer.py).

Export writes the values shown in Settings, including edits not yet saved.
Restore only reports what it found; Settings applies the ticked parts to its
form, and nothing is stored until the user presses Save there.
"""

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

import config_transfer


def _explained(box, explanation):
    """A checkbox with its explanation printed under it (and as a tooltip)."""

    box.setToolTip(explanation)

    note = QLabel(explanation)
    note.setWordWrap(True)
    note.setStyleSheet("color: gray; margin-left: 22px;")

    holder = QWidget()
    layout = QVBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    layout.addWidget(box)
    layout.addWidget(note)

    return holder


class ExportDialog(QDialog):

    def __init__(self, state, platform_name, parent=None):

        super().__init__(parent)

        self.setWindowTitle("Export settings")

        self._state = state
        self._platform = platform_name

        intro = QLabel(
            "Choose what goes into the file. It contains the values shown in "
            "Settings, including changes you have not saved yet. The access "
            "token is never included.\n\n"
            "The file works on Linux and Windows."
        )
        intro.setWordWrap(True)

        self._boxes = {}

        layout = QVBoxLayout(self)
        layout.addWidget(intro)

        for name, label in config_transfer.SECTIONS.items():

            box = QCheckBox(label)
            box.setChecked(config_transfer.DEFAULT_EXPORT[name])
            self._boxes[name] = box
            layout.addWidget(_explained(box, config_transfer.EXPLANATIONS[name]))

        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.save_button = QPushButton("Save file...")
        self.save_button.setDefault(True)
        cancel = QPushButton("Cancel")

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(self.save_button)
        layout.addLayout(buttons)

        self.save_button.clicked.connect(self._save)
        cancel.clicked.connect(self.reject)

    def _save(self):

        sections = [name for name, box in self._boxes.items() if box.isChecked()]

        if not sections:
            self.status.setText("Choose at least one part to export.")
            return

        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export settings",
            config_transfer.default_file_name(datetime.now()),
            "JSON files (*.json)",
        )

        if not path:
            return

        document = config_transfer.build_export(self._state, sections, self._platform)

        try:
            Path(path).write_text(config_transfer.dumps(document), encoding="utf-8")
        except OSError as exc:
            self.status.setText(f"Could not write the file: {exc}")
            return

        self.accept()


# Seconds the Restore button stays disabled while the address warning shows.
WARNING_SECONDS = 3


class ImportDialog(QDialog):

    def __init__(self, parsed, known_ids=None, parent=None, current_url="", current_token=""):

        super().__init__(parent)

        self.setWindowTitle("Restore from file")

        self.selected = set()
        self.picked = []
        self.override = False
        self.clear_token = False

        self._current_url = current_url.rstrip("/")
        self._current_token = current_token
        self._file_url = (parsed.sections.get("connection") or {}).get("ha_url") or ""
        self._countdown = 0

        intro = QLabel(
            f"The file was exported from {parsed.exported_from}. Choose what to "
            "restore. Nothing is saved until you press Save in Settings, so you "
            "can still cancel. Before anything changes, the settings you have "
            "saved are copied to a backup file."
        )
        intro.setWordWrap(True)

        # The options scroll, so the window can be made smaller than them. The
        # status line and the buttons stay in view below.
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.addWidget(intro)

        layout.addWidget(QLabel("Parts of the file:"))

        self._boxes = {}

        for name in parsed.sections:

            label = config_transfer.SECTIONS[name]

            box = QCheckBox(label)

            # The screen names of another computer rarely match this one.
            box.setChecked(name != "this_computer")

            self._boxes[name] = box
            layout.addWidget(_explained(box, config_transfer.EXPLANATIONS[name]))

        self._shortcut_boxes = []

        if "shortcuts" in parsed.sections:

            items = parsed.sections["shortcuts"]

            layout.addWidget(QLabel("Entity shortcuts (tick the ones to restore):"))

            for index, item in enumerate(items):

                text = f"{item['name']}  ({item['entity']})   {item['keys']}"

                if known_ids is not None and item["entity"] not in known_ids:
                    text += "   ⚠ not in Home Assistant, so not registered until it exists"

                box = QCheckBox(text)
                box.setChecked(True)

                self._shortcut_boxes.append((index, box))
                layout.addWidget(box)

            self.append_button = QRadioButton(
                "Append: add the shortcuts you do not have yet. Shortcuts you "
                "already have are kept, and duplicates are skipped."
            )
            self.override_button = QRadioButton(
                "Override: remove all your entity shortcuts first, then restore "
                "the ticked ones"
            )
            self.append_button.setChecked(True)

            self.append_button.setToolTip(
                "Keeps every shortcut you have. A shortcut for an entity and action "
                "you already have is skipped, and so is a shortcut whose keys are in use."
            )
            self.override_button.setToolTip(
                "Deletes all your entity shortcuts, then adds the ticked ones. "
                "Use it to make the shortcuts match the file exactly."
            )

            group = QButtonGroup(self)
            group.addButton(self.append_button)
            group.addButton(self.override_button)

            layout.addWidget(self.append_button)
            layout.addWidget(self.override_button)

        # Shown when the file would change the address while a token is set.
        # The token would then be sent to the new address, so the user reads
        # this first; Restore stays disabled for a few seconds.
        self.address_warning = QLabel("")
        self.address_warning.setWordWrap(True)
        self.address_warning.setStyleSheet("color: #b00020; font-weight: bold;")
        self.address_warning.setHidden(True)
        layout.addWidget(self.address_warning)

        self.clear_box = QCheckBox("Clear my access token")
        self.clear_box.setToolTip(
            "Removes the token from Settings. Enter the new address's token "
            "afterwards, before you use shortcuts."
        )
        self.clear_box.setHidden(True)
        self.clear_box.toggled.connect(self._clear_toggled)
        layout.addWidget(self.clear_box)

        if parsed.notes:

            layout.addWidget(QLabel("Left out or changed:"))

            notes = QPlainTextEdit("\n".join(parsed.notes))
            notes.setReadOnly(True)
            notes.setMaximumHeight(140)
            layout.addWidget(notes)

        self.status = QLabel("")
        self.status.setWordWrap(True)

        self.restore_button = QPushButton("Restore")
        self.restore_button.setDefault(True)
        cancel = QPushButton("Cancel")

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(self.restore_button)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)

        outer = QVBoxLayout(self)
        outer.addWidget(scroll, 1)
        outer.addWidget(self.status)
        outer.addLayout(buttons)

        self.resize(560, 640)

        self.restore_button.clicked.connect(self._accept)
        cancel.clicked.connect(self.reject)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)

        if "connection" in self._boxes:
            self._boxes["connection"].toggled.connect(self._refresh_warning)

        self._refresh_warning()

    def _address_changes(self):
        """The file's address, when it differs from the one in Settings while a token is set."""

        if "connection" not in self._boxes or not self._boxes["connection"].isChecked():
            return None

        address = self._file_url.rstrip("/")

        if not address or not self._current_token or address == self._current_url:
            return None

        return address

    def _refresh_warning(self, *_args):

        address = self._address_changes()

        self.address_warning.setHidden(address is None)
        self.clear_box.setHidden(address is None)

        if address is None:
            self._timer.stop()
            self.restore_button.setEnabled(True)
            self.restore_button.setText("Restore")
            return

        self.address_warning.setText(
            f"Warning: this file uses {address}. Your access token would be "
            "sent there."
        )

        if self._timer.isActive() or self._countdown > 0:
            return

        self._countdown = WARNING_SECONDS
        self.restore_button.setEnabled(False)
        self.restore_button.setText(f"Restore ({self._countdown})")
        self._timer.start()

    def _tick(self):

        self._countdown -= 1

        if self._countdown > 0:
            self.restore_button.setText(f"Restore ({self._countdown})")
            return

        self._timer.stop()
        self.restore_button.setText("Restore")
        self.restore_button.setEnabled(True)

    def _clear_toggled(self, checked):

        self.clear_token = checked

    def _accept(self):

        if not self.restore_button.isEnabled():
            return

        self.selected = {name for name, box in self._boxes.items() if box.isChecked()}

        if not self.selected:
            self.status.setText("Tick at least one part to restore.")
            return

        self.picked = [index for index, box in self._shortcut_boxes if box.isChecked()]

        self.override = (
            hasattr(self, "override_button") and self.override_button.isChecked()
        )

        if "shortcuts" in self.selected and self.override and not self.picked:
            self.status.setText(
                "Tick at least one shortcut for Override, or choose Append. "
                "Override with nothing ticked would remove all your shortcuts."
            )
            return

        self.accept()


def read_file(path, limit):
    """The file's text. Raises ValueError (with a message for the user) when it is not usable."""

    size = Path(path).stat().st_size

    if size > limit:
        raise ValueError("The file is too large to be a settings file.")

    try:
        return config_transfer.decode_file(Path(path).read_bytes())
    except config_transfer.TransferError as exc:
        raise ValueError(str(exc))


def warn(parent, text):

    QMessageBox.warning(parent, "Restore from file", text)
