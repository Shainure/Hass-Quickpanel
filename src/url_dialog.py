"""First-run dialog that asks for the Home Assistant address."""

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
)

import ha_client


class UrlDialog(QDialog):

    def __init__(self, current_url="", parent=None):

        super().__init__(parent)

        self.setWindowTitle("Home Assistant address")

        self.url_edit = QLineEdit(current_url)
        self.url_edit.setPlaceholderText(
            "https://your-home-assistant.example:8123"
        )

        self.error = QLabel("")
        self.error.setWordWrap(True)

        intro = QLabel(
            "Enter the address of your Home Assistant. "
            "You can change it later in Settings."
        )
        intro.setWordWrap(True)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(self.url_edit)
        layout.addWidget(self.error)
        layout.addWidget(buttons)

        self.setMinimumWidth(460)

    def url(self):

        return self.url_edit.text().strip().rstrip("/")

    def _validate(self):

        if not ha_client.is_web_address(self.url()):

            self.error.setText(ha_client.ADDRESS_ERROR)
            return

        if ha_client.plain_http_risk(self.url()):

            answer = QMessageBox.warning(
                self,
                "Unencrypted address",
                ha_client.PLAIN_HTTP_WARNING + "\n\nUse this address anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )

            if answer != QMessageBox.StandardButton.Yes:
                return

        self.accept()
