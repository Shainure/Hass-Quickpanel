"""Settings window: Home Assistant connection, shortcuts and behaviour."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QGuiApplication, QIcon, QKeySequence
from constants import (
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    MIN_HEIGHT,
    MIN_WIDTH,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import ha_client
import browser_flags
import config_transfer
import state
import transfer_dialog
import version
from transfer_dialog import ExportDialog, ImportDialog
from backends import hotkeys as hotkey_backend
from backends import info, paths, secret_store



DEFAULT_SIZE = (784, 720)
MIN_SIZE = (560, 420)


def _icon(theme_name, fallback):
    """A theme icon, or the Qt standard icon when the theme lacks it."""

    icon = QIcon.fromTheme(theme_name)

    if icon.isNull():
        icon = QApplication.style().standardIcon(fallback)

    return icon


class _Signals(QObject):

    loaded = Signal(object)
    failed = Signal(str)
    tested = Signal(object)


class SettingsDialog(QDialog):

    def __init__(self, config, on_save, parent=None, on_entities=None):

        super().__init__(parent)

        self.setWindowTitle("HASS Quickpanel Settings")
        self.setWindowIcon(QApplication.windowIcon())
        self.setMinimumSize(*MIN_SIZE)

        self._on_save = on_save

        # Told the entity ids Home Assistant has, after each successful load.
        self._on_entities = on_entities

        # entity ids from the last successful load; None until one worked.
        self._known_ids = None

        self._config_url = config["ha_url"]
        self._config_token = config["token"]
        self._config_storage = config.get("token_storage", "file")
        self._config_redirects = bool(config.get("follow_redirects", False))

        # entity_id -> {"entity_id", "name", "domain"}
        self._entities = {}

        # Entity shortcuts only; the single panel shortcut is kept apart.
        self._bindings = [
            dict(item) for item in config["bindings"]
            if item["entity"] != ha_client.PANEL_DOMAIN
        ]
        self._panel = next(
            (
                dict(item) for item in config["bindings"]
                if item["entity"] == ha_client.PANEL_DOMAIN
            ),
            None,
        )

        # Binding index of each table row / panel list row.
        self._entity_index = []

        # Binding index being edited, or None when adding.
        self._editing_row = None

        self._clearing = False

        self._executor = ThreadPoolExecutor(max_workers=2)
        self._signals = _Signals(self)
        self._signals.loaded.connect(self._on_loaded)
        self._signals.failed.connect(self._on_failed)
        self._signals.tested.connect(self._on_tested)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setSpacing(8)

        content_layout.addWidget(self._build_connection())
        shortcuts_box = QGroupBox(
            "Shortcuts (click one to edit it, tick On to enable)"
        )
        shortcuts_layout = QVBoxLayout(shortcuts_box)
        shortcuts_layout.addWidget(self._build_new_shortcut())
        shortcuts_layout.addWidget(self._divider())
        shortcuts_layout.addWidget(self._build_table())

        content_layout.addWidget(shortcuts_box)
        content_layout.addWidget(self._build_panel())
        content_layout.addWidget(self._build_behaviour(config))
        content_layout.addStretch(1)

        # The content scrolls, so the window can be made smaller than it.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)

        self.status = QLabel("")
        self.status.setWordWrap(True)

        self.save_button = QPushButton("Save")
        self.cancel_button = QPushButton("Cancel")
        self.export_button = QPushButton("Export settings...")
        self.import_button = QPushButton("Restore from file...")

        buttons = QHBoxLayout()
        buttons.addWidget(self.export_button)
        buttons.addWidget(self.import_button)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.save_button)

        version_label = QLabel(version.label())
        version_label.setStyleSheet("color: gray; font-size: small;")
        version_label.setAlignment(Qt.AlignmentFlag.AlignRight)

        layout = QVBoxLayout(self)
        layout.addWidget(scroll, 1)
        layout.addWidget(self.status)
        layout.addWidget(version_label)
        layout.addLayout(buttons)

        self._wire()

        self._saved_state = self._state_json()

        self._render_table()
        self._load_panel_controls()
        self._update_dirty()

        self._restore_size()

        if self.url_edit.text().strip() and self.token_edit.text().strip():
            self._load_entities()

    # --------------------------------------------------------
    # Layout pieces
    # --------------------------------------------------------

    def _divider(self):

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)

        # Breathing room above and below the line.
        holder = QWidget()
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 10, 0, 10)
        layout.addWidget(line)

        return holder

    def _build_connection(self):

        self.url_edit = QLineEdit(self._config_url)
        self.url_edit.setPlaceholderText(
            "https://your-home-assistant.example:8123"
        )

        self.token_edit = QLineEdit(self._config_token)
        self.token_edit.setEchoMode(QLineEdit.EchoMode.Password)

        self.test_button = QPushButton()
        self.test_button.setIcon(
            _icon("network-connect", QStyle.StandardPixmap.SP_DialogApplyButton)
        )
        self.test_button.setToolTip(
            "Test connection: checks the URL, then the token"
        )

        self.reload_button = QPushButton()
        self.reload_button.setIcon(
            _icon("view-refresh", QStyle.StandardPixmap.SP_BrowserReload)
        )
        self.reload_button.setToolTip("Reload entities")

        self.storage_combo = QComboBox()
        self.storage_combo.addItem(f"{secret_store.LABEL} (recommended)", "secure")
        self.storage_combo.addItem(secret_store.FILE_LABEL, "file")
        self.storage_combo.setCurrentIndex(
            self.storage_combo.findData(self._config_storage)
        )
        if not secret_store.available():
            self.storage_combo.model().item(0).setEnabled(False)
            self.storage_combo.setToolTip(secret_store.UNAVAILABLE_HINT)

        grid = QGridLayout()
        grid.addWidget(QLabel("URL"), 0, 0)
        grid.addWidget(self.url_edit, 0, 1)
        grid.addWidget(self.test_button, 0, 2)
        grid.addWidget(QLabel("Access token"), 1, 0)
        grid.addWidget(self.token_edit, 1, 1)
        grid.addWidget(self.reload_button, 1, 2)
        grid.addWidget(QLabel("Token stored in"), 2, 0)
        grid.addWidget(self.storage_combo, 2, 1)

        self.redirect_check = QCheckBox(
            "Follow redirects from Home Assistant (not recommended)"
        )
        self.redirect_check.setChecked(self._config_redirects)
        self.redirect_check.setToolTip(
            "Off by default. If the server answers with a redirect, your "
            "access token is sent to the address it names, which could be "
            "another server."
        )
        self.redirect_check.toggled.connect(self._confirm_redirects)
        grid.addWidget(self.redirect_check, 3, 1)

        grid.setColumnStretch(1, 1)

        box = QGroupBox("Home Assistant")
        box.setLayout(grid)
        return box

    def _build_new_shortcut(self):

        self.category_combo = QComboBox()
        self.entity_combo = QComboBox()
        self.action_combo = QComboBox()
        self.key_edit = QKeySequenceEdit()

        for combo in (self.category_combo, self.entity_combo, self.action_combo):
            combo.setMinimumWidth(200)
            combo.setSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Fixed,
            )

        self.key_edit.setMinimumWidth(200)

        # Typing filters the entity list (matches name or entity id).
        self.entity_combo.setEditable(True)
        self.entity_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.entity_combo.lineEdit().setPlaceholderText(
            "Type to filter entities"
        )
        completer = self.entity_combo.completer()
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setCompletionMode(
            QCompleter.CompletionMode.PopupCompletion
        )

        self.add_button = QPushButton("Add shortcut")
        self.cancel_edit_button = QPushButton("Cancel edit")
        self.cancel_edit_button.setVisible(False)

        grid = QGridLayout()
        grid.addWidget(QLabel("Category"), 0, 0)
        grid.addWidget(self.category_combo, 0, 1)
        grid.addWidget(QLabel("Entity"), 0, 2)
        grid.addWidget(self.entity_combo, 0, 3)
        grid.addWidget(QLabel("Action"), 1, 0)
        grid.addWidget(self.action_combo, 1, 1)
        grid.addWidget(QLabel("Shortcut"), 1, 2)
        grid.addWidget(self.key_edit, 1, 3)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_edit_button)
        buttons.addWidget(self.add_button)

        layout = QVBoxLayout()
        layout.addLayout(grid)
        layout.addLayout(buttons)

        box = QWidget()
        box.setLayout(layout)
        return box

    def _build_panel(self):

        self.position_buttons = {}
        self._position_group = QButtonGroup(self)
        self._position_group.setExclusive(True)

        arrows = {
            "top-left": "↖", "top-center": "↑", "top-right": "↗",
            "middle-left": "←", "center": "•", "middle-right": "→",
            "bottom-left": "↙", "bottom-center": "↓", "bottom-right": "↘",
        }

        picker = QGridLayout()
        picker.setSpacing(4)

        for position, arrow in arrows.items():

            vertical, horizontal = ha_client.POSITION_CODES[position]

            button = QPushButton(arrow)
            button.setCheckable(True)
            button.setFixedSize(40, 32)
            button.setToolTip(ha_client.POSITION_LABELS[position])

            picker.addWidget(
                button,
                {"top": 0, "middle": 1, "bottom": 2}[vertical],
                {"left": 0, "center": 1, "right": 2}[horizontal],
            )

            self._position_group.addButton(button)
            self.position_buttons[position] = button

        self.position_buttons["top-center"].setChecked(True)

        self.panel_keys = QKeySequenceEdit()
        self.panel_keys.setMinimumWidth(200)

        self.panel_enabled = QCheckBox("Enabled")

        hint = QLabel(
            "Shows or hides the panel at the chosen position. "
            "Press Save to apply; Backspace in the key field clears it."
        )
        hint.setWordWrap(True)

        side = QGridLayout()
        side.addWidget(QLabel("Shortcut"), 0, 0)
        side.addWidget(self.panel_keys, 0, 1)
        side.addWidget(self.panel_enabled, 1, 1)
        side.addWidget(hint, 2, 0, 1, 2)
        side.setRowStretch(3, 1)

        top = QHBoxLayout()
        top.addLayout(picker)
        top.addSpacing(12)
        top.addLayout(side, 1)

        layout = QVBoxLayout()
        layout.addLayout(top)

        box = QGroupBox("Panel shortcut (show or hide at a position)")
        box.setLayout(layout)
        return box

    def _build_table(self):

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["Entity", "Action", "Shortcut", "On"]
        )
        self.table.verticalHeader().setVisible(False)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)

        self.table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )
        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.table.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.table.setMinimumHeight(150)

        self.remove_button = QPushButton("Remove selected")

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.remove_button)

        layout = QVBoxLayout()
        layout.addWidget(self.table)
        layout.addLayout(buttons)

        box = QWidget()
        box.setLayout(layout)
        return box

    def _build_behaviour(self, config):

        behaviour = config.get("behaviour", {})
        outside = behaviour.get("close_on_outside", {})

        self.unload_check = QCheckBox(
            "Stop the panel when it is hidden (saves about 150 MB while "
            "hidden; reopening takes a few seconds)"
        )
        self.unload_check.setChecked(
            behaviour.get("unload_when_hidden", False)
        )

        self.unload_delay = QSpinBox()
        self.unload_delay.setRange(0, 3600)
        self.unload_delay.setSuffix(" s")
        self.unload_delay.setValue(behaviour.get("unload_delay", 5))
        self.unload_delay.setToolTip("0 unloads immediately on hide")

        self.memory_check = QCheckBox(
            "Limit the browser's memory for the Home Assistant page"
        )
        self.memory_check.setChecked(
            behaviour.get("limit_browser_memory", True)
        )

        self.memory_mb = QSpinBox()
        self.memory_mb.setRange(
            browser_flags.MIN_MEMORY_MB, browser_flags.MAX_MEMORY_MB
        )
        self.memory_mb.setSingleStep(64)
        self.memory_mb.setSuffix(" MB")
        self.memory_mb.setValue(
            behaviour.get("browser_memory_mb", browser_flags.DEFAULT_MEMORY_MB)
        )
        self.memory_mb.setToolTip(
            "Memory the page's scripts may use before the browser must clean up"
        )

        self.memory_help = QLabel(
            "The Home Assistant page can use a lot of memory, because the "
            "browser delays cleaning up. A limit makes it clean up earlier, "
            "which lowers the memory used while the panel is open. A limit "
            "that is too low makes the page work hard (high CPU use) or run "
            "out of memory. The right value depends on your dashboards, so "
            "adjust it: raise it if the panel feels slow or reloads by "
            "itself. If the page does run out of memory, the panel reloads "
            "it, at most three times a minute. Takes effect the next time "
            "the panel starts."
        )
        self.memory_help.setWordWrap(True)
        self.memory_help.setEnabled(False)

        self.debug_check = QCheckBox(
            "Write a debug log file (for troubleshooting; off by default)"
        )
        self.debug_check.setChecked(behaviour.get("debug_log", False))

        self.outside_tray = QCheckBox(
            "Close the panel on an outside click (opened from the tray icon)"
        )
        self.outside_tray.setChecked(outside.get("tray", False))

        self.outside_shortcut = QCheckBox(
            "Close the panel on an outside click (opened by a shortcut)"
        )
        self.outside_shortcut.setChecked(outside.get("shortcut", False))

        # Where the taskbar is: only asked for when the system cannot say.
        self.taskbar_row = None

        if not info.DETECTS_TASKBAR:

            self.taskbar_edge = QComboBox()
            for edge in ("top", "bottom", "left", "right"):
                self.taskbar_edge.addItem(edge.capitalize(), edge)
            self.taskbar_edge.setCurrentIndex(
                self.taskbar_edge.findData(behaviour.get("taskbar_edge", "top"))
            )
            self.taskbar_edge.setToolTip(
                "Which screen edge the taskbar is on. The panel opened from the "
                "tray icon cannot be resized from that edge."
            )
            self.taskbar_thickness = QSpinBox()
            self.taskbar_thickness.setRange(0, 300)
            self.taskbar_thickness.setSuffix(" px")
            self.taskbar_thickness.setValue(behaviour.get("taskbar_thickness", 56))
            self.taskbar_thickness.setToolTip(
                "How thick the taskbar is. The panel and its positions keep this "
                "much space clear of the taskbar's edge."
            )

            self.taskbar_row = QHBoxLayout()
            self.taskbar_row.addWidget(QLabel("Taskbar edge"))
            self.taskbar_row.addWidget(self.taskbar_edge)
            self.taskbar_row.addSpacing(16)
            self.taskbar_row.addWidget(QLabel("Taskbar thickness"))
            self.taskbar_row.addWidget(self.taskbar_thickness)
            self.taskbar_row.addStretch(1)

        # Which screen the panel opens on. Panels from the tray icon always
        # open on the icon's screen; these apply to the others.
        self.pinned_screen = QComboBox()
        self.pinned_screen.setToolTip(
            "The screen the panel opens on. If it is not connected, the "
            "primary screen is used instead."
        )
        self._fill_screen_combo(behaviour.get("target_screen", ""))

        self.shortcut_screen = QComboBox()
        self.shortcut_screen.addItem("Pinned screen", "pinned")
        self.shortcut_screen.addItem("Screen with the mouse pointer", "mouse")
        self.shortcut_screen.setCurrentIndex(
            self.shortcut_screen.findData(behaviour.get("shortcut_screen", "pinned"))
        )
        self.shortcut_screen.setToolTip(
            "Where a panel opened by a shortcut goes. The mouse option uses the "
            "screen the pointer is on when the shortcut is pressed. The panel "
            "opened from the tray icon always opens on the icon's screen."
        )

        self.screen_row = QHBoxLayout()
        self.screen_row.addWidget(QLabel("Pinned screen"))
        self.screen_row.addWidget(self.pinned_screen)
        self.screen_row.addSpacing(16)
        self.screen_row.addWidget(QLabel("Shortcut panels open on"))
        self.screen_row.addWidget(self.shortcut_screen)
        self.screen_row.addStretch(1)

        delay_row = QHBoxLayout()
        delay_row.addWidget(QLabel("Unload after"))
        delay_row.addWidget(self.unload_delay)
        delay_row.addStretch(1)

        memory_row = QHBoxLayout()
        memory_row.addWidget(QLabel("Limit"))
        memory_row.addWidget(self.memory_mb)
        memory_row.addStretch(1)

        self.autostart_check = QCheckBox(
            "Start HASS Quickpanel when I log in"
        )
        self.autostart_check.setChecked(
            behaviour.get("start_with_system", False)
        )

        self.resize_check = QCheckBox(
            "Allow resizing the panel with the mouse"
        )
        self.resize_check.setChecked(behaviour.get("resize_enabled", True))

        # The panel's size, also settable here. It starts from the size the
        # panel was last left at; it is kept in the state file.
        remembered = state.open_settings()

        self.width_spin = QSpinBox()
        self.width_spin.setRange(MIN_WIDTH, 8000)
        self.width_spin.setSuffix(" px")
        self.width_spin.setValue(
            remembered.value("window/width", DEFAULT_WIDTH, type=int)
        )

        self.height_spin = QSpinBox()
        self.height_spin.setRange(MIN_HEIGHT, 4500)
        self.height_spin.setSuffix(" px")
        self.height_spin.setValue(
            remembered.value("window/height", DEFAULT_HEIGHT, type=int)
        )

        self.restore_size_button = QPushButton("Restore default size")
        self.restore_size_button.setToolTip(
            f"Set the panel back to {DEFAULT_WIDTH} × {DEFAULT_HEIGHT} px"
        )

        size_row = QHBoxLayout()
        size_row.addWidget(QLabel("Panel size: width"))
        size_row.addWidget(self.width_spin)
        size_row.addSpacing(12)
        size_row.addWidget(QLabel("height"))
        size_row.addWidget(self.height_spin)
        size_row.addSpacing(12)
        size_row.addWidget(self.restore_size_button)
        size_row.addStretch(1)

        layout = QVBoxLayout()

        layout.addWidget(self.autostart_check)
        layout.addWidget(self._divider())
        if self.taskbar_row is not None:
            layout.addLayout(self.taskbar_row)
            layout.addWidget(self._divider())
        layout.addLayout(self.screen_row)
        layout.addWidget(self._divider())
        layout.addLayout(size_row)
        layout.addWidget(self.resize_check)
        layout.addWidget(self._divider())
        layout.addWidget(self.outside_tray)
        layout.addWidget(self.outside_shortcut)
        layout.addWidget(self.unload_check)
        layout.addLayout(delay_row)
        layout.addWidget(self._divider())
        layout.addWidget(self.memory_check)
        layout.addLayout(memory_row)
        layout.addWidget(self.memory_help)
        layout.addWidget(self._divider())
        layout.addWidget(self.debug_check)

        box = QGroupBox("Behaviour")
        box.setLayout(layout)
        return box

    # --------------------------------------------------------
    # Signals
    # --------------------------------------------------------

    def _wire(self):

        self.test_button.clicked.connect(self._test_connection)
        self.reload_button.clicked.connect(self._load_entities)
        self.category_combo.currentIndexChanged.connect(
            self._refresh_entities
        )
        self.add_button.clicked.connect(self._add_or_update)
        self.cancel_edit_button.clicked.connect(self._clear_form)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.remove_button.clicked.connect(self._remove_selected)
        self.panel_keys.keySequenceChanged.connect(self._update_dirty)
        self.panel_enabled.toggled.connect(self._update_dirty)
        for button in self.position_buttons.values():
            button.toggled.connect(self._update_dirty)
        self.save_button.clicked.connect(self._save)
        self.cancel_button.clicked.connect(self.reject)
        self.export_button.clicked.connect(self._export_settings)
        self.import_button.clicked.connect(self._import_settings)
        self.url_edit.textChanged.connect(self._update_dirty)
        self.token_edit.textChanged.connect(self._update_dirty)
        self.storage_combo.currentIndexChanged.connect(self._update_dirty)
        self.redirect_check.toggled.connect(self._update_dirty)
        self.unload_check.toggled.connect(self._update_dirty)
        self.unload_check.toggled.connect(
            lambda on: self.unload_delay.setEnabled(on)
        )
        self.unload_delay.setEnabled(self.unload_check.isChecked())
        self.unload_delay.valueChanged.connect(self._update_dirty)
        self.outside_tray.toggled.connect(self._update_dirty)
        self.outside_shortcut.toggled.connect(self._update_dirty)
        self.resize_check.toggled.connect(self._update_dirty)
        self.autostart_check.toggled.connect(self._update_dirty)
        self.debug_check.toggled.connect(self._update_dirty)
        self.memory_check.toggled.connect(self._update_dirty)
        self.memory_check.toggled.connect(self.memory_mb.setEnabled)
        self.memory_mb.setEnabled(self.memory_check.isChecked())
        self.memory_mb.valueChanged.connect(self._update_dirty)
        if self.taskbar_row is not None:
            self.taskbar_edge.currentIndexChanged.connect(self._update_dirty)
            self.taskbar_thickness.valueChanged.connect(self._update_dirty)
        self.pinned_screen.currentIndexChanged.connect(self._update_dirty)
        self.shortcut_screen.currentIndexChanged.connect(self._update_dirty)
        self.width_spin.valueChanged.connect(self._update_dirty)
        self.restore_size_button.clicked.connect(self._restore_default_size)
        self.height_spin.valueChanged.connect(self._update_dirty)

    # --------------------------------------------------------
    # Remembered size
    # --------------------------------------------------------

    def _restore_size(self):

        settings = state.open_settings()

        width = settings.value("settings/width", DEFAULT_SIZE[0], type=int)
        height = settings.value("settings/height", DEFAULT_SIZE[1], type=int)

        available = QApplication.primaryScreen().availableGeometry()

        self.resize(
            max(MIN_SIZE[0], min(width, available.width())),
            max(MIN_SIZE[1], min(height, available.height())),
        )

    def _remember_size(self):

        settings = state.open_settings()

        settings.setValue("settings/width", self.width())
        settings.setValue("settings/height", self.height())
        settings.sync()

    def done(self, result):

        self._remember_size()

        super().done(result)

    # --------------------------------------------------------
    # Dirty tracking: Save is enabled only when something changed
    # --------------------------------------------------------

    def _restore_default_size(self):
        """Ask first, then put the default size in the fields (Save applies it)."""

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Restore default size?")
        box.setText(
            f"Set the panel size back to the default, "
            f"{DEFAULT_WIDTH} × {DEFAULT_HEIGHT} px?"
        )
        box.setInformativeText(
            f"The current size is {self.width_spin.value()} × "
            f"{self.height_spin.value()} px. Press Save afterwards to apply."
        )
        accept = box.addButton("Restore", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(accept)
        box.exec()

        if box.clickedButton() is not accept:
            return

        self.width_spin.setValue(DEFAULT_WIDTH)
        self.height_spin.setValue(DEFAULT_HEIGHT)

        self.status.setText("Default size set. Press Save to apply.")

    def set_panel_size(self, width, height):
        """Show a size the panel reports, without marking the dialog dirty."""

        self.width_spin.blockSignals(True)
        self.height_spin.blockSignals(True)

        self.width_spin.setValue(width)
        self.height_spin.setValue(height)

        self.width_spin.blockSignals(False)
        self.height_spin.blockSignals(False)

        # Same size in the saved state, so unsaved edits elsewhere remain.
        saved = json.loads(self._saved_state)
        saved["window_size"] = [width, height]
        self._saved_state = json.dumps(saved, sort_keys=True)

        self._update_dirty()

    def _fill_screen_combo(self, saved):
        """Connected screens, the primary screen first, then the saved one.

        The saved screen is listed even when it is not connected, so that
        saving the dialog does not silently change it.
        """

        self.pinned_screen.addItem("Primary screen (fallback)", "")

        for screen in QGuiApplication.screens():

            geometry = screen.geometry()

            self.pinned_screen.addItem(
                f"{screen.name()} ({geometry.width()} × {geometry.height()})",
                screen.name(),
            )

        index = self.pinned_screen.findData(saved)

        if saved and index < 0:

            self.pinned_screen.addItem(
                f"{saved} (not connected, primary screen used)", saved
            )

            index = self.pinned_screen.count() - 1

        self.pinned_screen.setCurrentIndex(max(index, 0))

    def _screen_state(self):

        return {
            "target_screen": self.pinned_screen.currentData(),
            "shortcut_screen": self.shortcut_screen.currentData(),
        }

    def _taskbar_state(self):

        if self.taskbar_row is None:
            return {}

        return {
            "taskbar_edge": self.taskbar_edge.currentData(),
            "taskbar_thickness": self.taskbar_thickness.value(),
        }

    def _state(self):

        return {
            "ha_url": self.url_edit.text().strip(),
            "token": self.token_edit.text().strip(),
            "token_storage": self.storage_combo.currentData(),
            "follow_redirects": self.redirect_check.isChecked(),
            "window_size": [self.width_spin.value(), self.height_spin.value()],
            "bindings": self._bindings + (
                [self._panel_state()] if self._panel_state() else []
            ),
            "behaviour": {
                **self._taskbar_state(),
                **self._screen_state(),
                "unload_when_hidden": self.unload_check.isChecked(),
                "unload_delay": self.unload_delay.value(),
                "close_on_outside": {
                    "tray": self.outside_tray.isChecked(),
                    "shortcut": self.outside_shortcut.isChecked(),
                },
                "resize_enabled": self.resize_check.isChecked(),
                "start_with_system": self.autostart_check.isChecked(),
                "debug_log": self.debug_check.isChecked(),
                "limit_browser_memory": self.memory_check.isChecked(),
                "browser_memory_mb": self.memory_mb.value(),
            },
        }

    def _state_json(self):

        return json.dumps(self._state(), sort_keys=True)

    def _update_dirty(self, *_args):

        self.save_button.setEnabled(
            self._state_json() != self._saved_state
        )

    # --------------------------------------------------------
    # Connection test (URL, then token)
    # --------------------------------------------------------

    def _test_connection(self):

        url = self.url_edit.text().strip()
        token = self.token_edit.text().strip()

        if not url:

            self.status.setText("Enter the Home Assistant URL first.")
            return

        follow_redirects = self.redirect_check.isChecked()

        self.test_button.setEnabled(False)
        self.status.setText("Testing connection…")

        def work():

            self._signals.tested.emit(
                ha_client.check_connection(url, token, follow_redirects)
            )

        self._executor.submit(work)

    def _on_tested(self, result):

        ok, message = result

        self.test_button.setEnabled(True)

        self.status.setText(
            ("Connection OK. " if ok else "Connection failed. ") + message
        )

    # --------------------------------------------------------
    # Loading entities (worker thread, never the UI thread)
    # --------------------------------------------------------

    def _load_entities(self):

        url = self.url_edit.text().strip()
        token = self.token_edit.text().strip()

        if not url or not token:

            self.status.setText(
                "Enter the Home Assistant URL and a token to load entities."
            )
            return

        follow_redirects = self.redirect_check.isChecked()

        self.reload_button.setEnabled(False)
        self.status.setText("Loading entities…")

        def work():

            try:

                entities = ha_client.list_entities(
                    url, token, follow_redirects
                )

            except ha_client.HAError as exc:

                self._signals.failed.emit(str(exc))
                return

            self._signals.loaded.emit(entities)

        self._executor.submit(work)

    def _on_loaded(self, entities):

        self.reload_button.setEnabled(True)

        self._entities = {
            item["entity_id"]: item for item in entities
        }

        # Only a list from the saved server may change live shortcuts. A list
        # from an address typed in the form is shown, but not applied.
        saved_server = (
            self.url_edit.text().strip() == self._config_url
            and self.token_edit.text().strip() == self._config_token
        )

        self._known_ids = set(self._entities) if saved_server else None

        if saved_server and self._on_entities is not None:
            self._on_entities(self._known_ids)

        previous = self.category_combo.currentData()

        self.category_combo.blockSignals(True)
        self.category_combo.clear()

        # Alphabetical by label, so the list is easy to scan.
        for domain in sorted(
            ha_client.CATEGORIES,
            key=lambda d: ha_client.CATEGORIES[d].lower(),
        ):

            if any(item["domain"] == domain for item in entities):

                self.category_combo.addItem(
                    ha_client.CATEGORIES[domain],
                    domain,
                )

        index = self.category_combo.findData(previous)

        if index >= 0:
            self.category_combo.setCurrentIndex(index)

        self.category_combo.blockSignals(False)

        self._refresh_entities()

        self._render_table()

        missing = self._missing_bindings()

        if missing:
            self.status.setText(
                f"{len(entities)} entities loaded. {len(missing)} shortcut(s) "
                "point at entities Home Assistant does not have; they are "
                "not registered until those entities exist."
            )
        else:
            self.status.setText(
                f"{len(entities)} entities loaded."
            )

    def _missing_bindings(self):
        """Bindings whose entity the last successful load did not list."""

        if self._known_ids is None:
            return []

        return [
            binding for binding in self._bindings
            if binding["entity"] not in self._known_ids
        ]

    def _on_failed(self, message):

        self.reload_button.setEnabled(True)

        self.status.setText(
            f"Could not load entities: {message}"
        )

    # --------------------------------------------------------
    # Category -> entity and action lists
    # --------------------------------------------------------

    def _refresh_entities(self, *_args):

        domain = self.category_combo.currentData()

        self.entity_combo.clear()
        self.action_combo.clear()

        if domain is None:
            return

        matching = sorted(
            (
                item for item in self._entities.values()
                if item["domain"] == domain
            ),
            key=lambda item: item["name"].lower(),
        )

        for item in matching:

            self.entity_combo.addItem(
                f"{item['name']}   ·   {item['entity_id']}",
                item["entity_id"],
            )

        self.entity_combo.setCurrentIndex(-1)
        self.entity_combo.setEditText("")

        for action, (_svc, _name, label) in ha_client.ACTIONS[domain].items():

            self.action_combo.addItem(label, action)

    # --------------------------------------------------------
    # Entity shortcuts
    # --------------------------------------------------------

    def _current_keys(self):

        return self.key_edit.keySequence().toString(
            QKeySequence.SequenceFormat.PortableText
        )

    def _keys_in_use(self, keys, ignore=None):
        """The binding that already uses these keys, or None."""

        for row, existing in enumerate(self._bindings):

            if row == ignore:
                continue

            if existing["keys"] == keys:

                return existing

        if self._panel and self._panel["keys"] == keys:

            return {"name": "Panel"}

        return None

    def _add_or_update(self):

        entity_id = self.entity_combo.currentData()
        action = self.action_combo.currentData()
        keys = self._current_keys()

        if not entity_id or not action:

            self.status.setText(
                "Pick an entity from the list. Type to filter it."
            )
            return

        if not keys:

            self.status.setText("Press a key combination first.")
            return

        reason = hotkey_backend.reserved_reason(keys)

        if reason:

            self.status.setText(reason)
            return

        clash = self._keys_in_use(keys, ignore=self._editing_row)

        if clash:

            self.status.setText(
                f"{keys} is already used by {clash['name']}."
            )
            return

        if not self._confirm_free_keys(keys):
            return

        binding = {
            "entity": entity_id,
            "action": action,
            "keys": keys,
            "name": self._entities[entity_id]["name"],
            "enabled": True,
        }

        if self._editing_row is None:

            existing_count = sum(
                1 for item in self._bindings
                if item["entity"] == entity_id
            )

            if existing_count and QMessageBox.question(
                self,
                "Add another shortcut?",
                f"{self._entities[entity_id]['name']} already has "
                f"{existing_count} shortcut(s). Add another one?",
            ) != QMessageBox.StandardButton.Yes:

                return

            self._bindings.append(binding)
            message = "Added. Press Save to apply."

        else:

            binding["enabled"] = self._bindings[self._editing_row].get(
                "enabled", True
            )
            self._bindings[self._editing_row] = binding
            message = "Updated. Press Save to apply."

        self._clear_form()

        self._render_table()
        self._update_dirty()

        self.status.setText(message)

    def _clear_form(self):

        self._editing_row = None

        # Guard: clearing the selection fires the selection signal again.
        self._clearing = True
        self.table.clearSelection()
        self._clearing = False

        self.entity_combo.setCurrentIndex(-1)
        self.entity_combo.setEditText("")

        if self.action_combo.count():
            self.action_combo.setCurrentIndex(0)

        self.key_edit.clear()

        self.add_button.setText("Add shortcut")
        self.cancel_edit_button.setVisible(False)

        self.status.setText("")

    def _on_selection_changed(self):

        if self._clearing:
            return

        rows = sorted(
            {index.row() for index in self.table.selectedIndexes()}
        )

        if not rows:

            # Deselecting the edited row returns the form to "add" mode.
            if self._editing_row is not None:
                self._clear_form()

            return

        if len(rows) != 1:

            return

        binding_index = self._entity_index[rows[0]]
        binding = self._bindings[binding_index]
        domain = binding["entity"].split(".", 1)[0]

        category_index = self.category_combo.findData(domain)

        if category_index < 0:

            self.status.setText(
                "Load entities (Reload) to edit this shortcut."
            )
            return

        self.category_combo.setCurrentIndex(category_index)

        entity_index = self.entity_combo.findData(binding["entity"])

        if entity_index >= 0:
            self.entity_combo.setCurrentIndex(entity_index)

        action_index = self.action_combo.findData(binding["action"])

        if action_index >= 0:
            self.action_combo.setCurrentIndex(action_index)

        self.key_edit.setKeySequence(
            QKeySequence(binding["keys"])
        )

        self._editing_row = binding_index

        self.add_button.setText("Update shortcut")
        self.cancel_edit_button.setVisible(True)

        self.status.setText(
            f"Editing {binding['name']}. Change it, then press Update."
        )

    def _remove_selected(self):

        indices = {
            self._entity_index[index.row()]
            for index in self.table.selectedIndexes()
        }

        self._remove_bindings(indices)

    def _remove_bindings(self, indices):

        for index in sorted(indices, reverse=True):

            del self._bindings[index]

        self._clear_form()

        self._render_table()
        self._update_dirty()

    def _render_table(self):

        self.table.blockSignals(True)

        self._entity_index = list(range(len(self._bindings)))

        self.table.setRowCount(len(self._entity_index))

        for row, binding_index in enumerate(self._entity_index):

            binding = self._bindings[binding_index]
            domain = binding["entity"].split(".", 1)[0]

            try:
                action_text = ha_client.action_label(
                    domain, binding["action"]
                )
            except (KeyError, IndexError):
                action_text = binding["action"]

            name_item = QTableWidgetItem(
                f"{binding['name']}   ({binding['entity']})"
            )

            if self._known_ids is not None and binding["entity"] not in self._known_ids:
                name_item.setText("⚠  " + name_item.text())
                name_item.setToolTip(MISSING_TIP)

            self.table.setItem(row, 0, name_item)
            self.table.setItem(row, 1, QTableWidgetItem(action_text))
            self.table.setItem(
                row,
                2,
                QTableWidgetItem(binding["keys"]),
            )

            on = QCheckBox()
            on.setChecked(binding.get("enabled", True))
            on.setToolTip("Enabled")
            on.toggled.connect(
                lambda checked, i=binding_index: self._set_enabled(i, checked)
            )

            holder = QWidget()
            holder_layout = QHBoxLayout(holder)
            holder_layout.setContentsMargins(0, 0, 0, 0)
            holder_layout.addWidget(on, alignment=Qt.AlignmentFlag.AlignCenter)

            self.table.setCellWidget(row, 3, holder)

        self.table.blockSignals(False)

    def _set_enabled(self, index, enabled):

        self._bindings[index]["enabled"] = bool(enabled)

        self._update_dirty()

    # --------------------------------------------------------
    # Panel shortcuts (own section, with enable toggles)
    # --------------------------------------------------------

    def _confirm_free_keys(self, keys):
        """Warn when another shortcut already uses these keys. True to go on."""

        owners = hotkey_backend.external_owners(keys)

        if not owners:
            return True

        return QMessageBox.question(
            self,
            "Key already in use",
            f"{keys} is already used by: {', '.join(owners)}.\n\n"
            "Add it anyway? Two shortcuts with the same keys can disable each other.",
        ) == QMessageBox.StandardButton.Yes

    def _current_position(self):

        return next(
            name for name, button in self.position_buttons.items()
            if button.isChecked()
        )

    def _panel_state(self):
        """The panel binding as it should be saved, or None when unset."""

        keys = self.panel_keys.keySequence().toString(
            QKeySequence.SequenceFormat.PortableText
        )

        if not keys:
            return None

        return {
            "entity": ha_client.PANEL_DOMAIN,
            "action": f"toggle:{self._current_position()}",
            "keys": keys,
            "name": "Panel",
            "enabled": self.panel_enabled.isChecked(),
        }

    def _load_panel_controls(self):

        panel = self._panel

        self.panel_keys.setKeySequence(
            QKeySequence(panel["keys"]) if panel else QKeySequence()
        )

        position = "top-center"

        if panel:
            position = panel["action"].split(":", 1)[-1]

        self.position_buttons[position].setChecked(True)

        self.panel_enabled.setChecked(
            panel.get("enabled", True) if panel else True
        )

    # --------------------------------------------------------
    # Save keeps the dialog open; Cancel closes it
    # --------------------------------------------------------

    def _confirm_redirects(self, checked):
        """Ask before turning redirects on; turning them off needs no question."""

        if not checked:
            return

        answer = QMessageBox.warning(
            self,
            "Follow redirects?",
            "If Home Assistant, or anyone between you and it, answers with a "
            "redirect, your access token is sent to the address it names. "
            "That could be a different server controlled by someone else.\n\n"
            "Only turn this on if your address is known to redirect (for "
            "example from http to https) and you trust the network.\n\n"
            "Allow redirects?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:

            self.redirect_check.blockSignals(True)
            self.redirect_check.setChecked(False)
            self.redirect_check.blockSignals(False)

    def _confirm_plain_http(self):
        """True when the URL is fine, or the user accepts an unencrypted one."""

        url = self.url_edit.text().strip()

        if (
            not ha_client.plain_http_risk(url)
            or url == self._config_url
            or url == getattr(self, "_accepted_http_url", None)
        ):
            return True

        answer = QMessageBox.warning(
            self,
            "Unencrypted address",
            ha_client.PLAIN_HTTP_WARNING + "\n\nSave this address anyway?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer == QMessageBox.StandardButton.Yes:

            self._accepted_http_url = url

            return True

        return False

    def _save(self):

        url = self.url_edit.text().strip()

        if url and not ha_client.is_web_address(url):

            self.status.setText(ha_client.ADDRESS_ERROR)
            return

        if not self._confirm_plain_http():
            return

        panel = self._panel_state()

        if panel:

            reason = hotkey_backend.reserved_reason(panel["keys"])

            if reason:
                self.status.setText(reason)
                return

            # A disabled panel shortcut is never registered, so its keys
            # cannot clash with anything.
            if panel["enabled"]:

                clash = self._keys_in_use(panel["keys"])

                if clash and clash.get("name") != "Panel":
                    self.status.setText(
                        f"{panel['keys']} is already used by {clash['name']}."
                    )
                    return

                panel_changed = panel["keys"] != (self._panel or {}).get("keys")

                if panel_changed and not self._confirm_free_keys(panel["keys"]):
                    return

        state = self._state()

        try:

            self._on_save(json.loads(json.dumps(state)))

        except Exception as exc:

            self.status.setText(f"Could not save: {exc}")
            return

        self._saved_state = self._state_json()

        self._update_dirty()

        self.status.setText("Saved.")

    # --------------------------------------------------------
    # Export and import (see config_transfer.py)
    # --------------------------------------------------------

    def _export_settings(self):

        ExportDialog(self._state(), info.NAME, self).exec()

    def _import_settings(self):

        path, _ = QFileDialog.getOpenFileName(
            self,
            "Restore from file",
            "",
            "JSON files (*.json)",
        )

        if not path:
            return

        try:

            text = transfer_dialog.read_file(path, config_transfer.MAX_BYTES)

            parsed = config_transfer.parse_import(
                text,
                hotkey_backend.reserved_reason,
                _key_problem,
            )

        except (OSError, ValueError) as exc:

            transfer_dialog.warn(self, str(exc))
            return

        dialog = ImportDialog(
            parsed,
            self._known_ids,
            self,
            current_url=self.url_edit.text().strip(),
            current_token=self.token_edit.text().strip(),
        )

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        # Back up the saved settings first, so a restore can be undone.
        try:
            backup = config_transfer.write_backup(
                json.loads(self._saved_state),
                info.NAME,
                paths.CONFIG_DIR / "backups",
                datetime.now(),
            )
        except (OSError, config_transfer.TransferError) as exc:
            transfer_dialog.warn(
                self,
                f"Could not save a backup of your settings, so nothing was "
                f"restored: {exc}",
            )
            return

        self.apply_imported(
            parsed,
            dialog.selected,
            dialog.override,
            dialog.picked,
            clear_token=dialog.clear_token,
        )

        self.status.setText(
            "Restored. The settings from before this restore are in "
            f"{backup}. Press Save to keep the changes."
        )

    def apply_imported(self, parsed, selected, override, picked=None, clear_token=False):
        """Fill the form with the chosen parts of an import. Save stores them.

        The token is never part of an import, so it is not touched here.
        """

        sections = parsed.sections
        notes = []

        if "connection" in selected and "connection" in sections:

            connection = sections["connection"]

            if connection["ha_url"] is not None:
                self.url_edit.setText(connection["ha_url"])

            # Turning redirects on asks first (see _confirm_redirects).
            self.redirect_check.setChecked(connection["follow_redirects"])

            if clear_token:
                self.token_edit.setText("")

        if "shortcuts" in selected and "shortcuts" in sections:

            items = sections["shortcuts"]

            if picked is not None:
                items = [items[index] for index in picked]

            self._import_shortcuts(items, override, notes)

        if "panel" in selected and sections.get("panel") is not None:

            self._panel = dict(sections["panel"])

            self._load_panel_controls()

        if "behaviour" in selected and "behaviour" in sections:
            self._import_behaviour(sections["behaviour"])

        if "panel_size" in selected and "panel_size" in sections:

            size = sections["panel_size"]

            self.width_spin.setValue(_within(size["width"], self.width_spin))
            self.height_spin.setValue(_within(size["height"], self.height_spin))

        if "this_computer" in selected and "this_computer" in sections:
            self._import_this_computer(sections["this_computer"], notes)

        self._clear_form()
        self._render_table()
        self._update_dirty()

        if notes:

            QMessageBox.information(
                self,
                "Restore from file",
                "Some items were not imported:\n\n" + "\n".join(notes),
            )

    def _import_shortcuts(self, incoming, override, notes):
        """Append the file's shortcuts, or override all entity shortcuts.

        Append never changes a shortcut that is already set: a shortcut for the
        same entity and action is a duplicate and is skipped, and so are keys
        that another shortcut already uses. Override first removes every entity
        shortcut, so the file's shortcuts are the only ones left."""

        if override:
            self._bindings = []

        for item in incoming:

            duplicate = next(
                (
                    existing for existing in self._bindings
                    if existing["entity"] == item["entity"]
                    and existing["action"] == item["action"]
                ),
                None,
            )

            if duplicate is not None:
                notes.append(
                    f"{item['name']}: already has a shortcut for this action; "
                    f"kept the one you have ({duplicate['keys']})."
                )
                continue

            clash = self._keys_in_use(item["keys"])

            if clash:
                notes.append(
                    f"{item['name']}: {item['keys']} is already used by "
                    f"{clash['name']}; skipped."
                )
                continue

            owners = hotkey_backend.external_owners(item["keys"])

            if owners:
                notes.append(
                    f"{item['name']}: {item['keys']} is also used by "
                    f"{', '.join(owners)}. It may not work."
                )

            self._bindings.append(dict(item))

    def _import_behaviour(self, behaviour):

        if "unload_when_hidden" in behaviour:
            self.unload_check.setChecked(behaviour["unload_when_hidden"])

        if "unload_delay" in behaviour:
            self.unload_delay.setValue(behaviour["unload_delay"])

        outside = behaviour.get("close_on_outside", {})

        if "tray" in outside:
            self.outside_tray.setChecked(outside["tray"])

        if "shortcut" in outside:
            self.outside_shortcut.setChecked(outside["shortcut"])

        if "resize_enabled" in behaviour:
            self.resize_check.setChecked(behaviour["resize_enabled"])

        if "shortcut_screen" in behaviour:
            index = self.shortcut_screen.findData(behaviour["shortcut_screen"])
            if index >= 0:
                self.shortcut_screen.setCurrentIndex(index)

        if "limit_browser_memory" in behaviour:
            self.memory_check.setChecked(behaviour["limit_browser_memory"])

        if "browser_memory_mb" in behaviour:
            self.memory_mb.setValue(behaviour["browser_memory_mb"])

    def _import_this_computer(self, values, notes):

        if self.taskbar_row is not None:

            if "taskbar_edge" in values:
                index = self.taskbar_edge.findData(values["taskbar_edge"])
                if index >= 0:
                    self.taskbar_edge.setCurrentIndex(index)

            if "taskbar_thickness" in values:
                self.taskbar_thickness.setValue(values["taskbar_thickness"])

        if "target_screen" in values:

            index = self.pinned_screen.findData(values["target_screen"])

            if index >= 0:
                self.pinned_screen.setCurrentIndex(index)
            else:
                notes.append(
                    f"The screen {values['target_screen']} is not connected "
                    "here, so the pinned screen was not changed."
                )

    def closeEvent(self, event):

        self._executor.shutdown(wait=False, cancel_futures=True)

        super().closeEvent(event)


MISSING_TIP = (
    "Home Assistant does not have this entity, so the shortcut is not "
    "registered. It stays saved and starts working once the entity exists."
)


def _key_problem(keys):
    """Why keys cannot be a shortcut at all, or None."""

    if QKeySequence(keys).isEmpty():
        return "not a key combination."

    return None


def _within(value, spin):
    """value limited to the spin box's range."""

    return max(spin.minimum(), min(value, spin.maximum()))
