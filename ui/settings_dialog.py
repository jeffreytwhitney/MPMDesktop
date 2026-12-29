"""Application settings dialog."""

import logging

from PyQt6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QMessageBox, QVBoxLayout,
)

from lib.settings import LOG_LEVELS, get_log_level, save_log_level


class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        logging_group = QGroupBox("Logging")
        logging_form = QFormLayout(logging_group)
        self.log_level_combo = QComboBox()
        self.log_level_combo.addItems(LOG_LEVELS)
        self.log_level_combo.setCurrentText(get_log_level())
        logging_form.addRow("Logging level:", self.log_level_combo)
        layout.addWidget(logging_group)

        buttons = QDialogButtonBox()
        buttons.addButton(QDialogButtonBox.StandardButton.Save)
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _save(self):
        try:
            save_log_level(self.log_level_combo.currentText())
        except Exception:
            logging.getLogger("MPMDesktop.Settings").exception("Unable to save settings")
            QMessageBox.warning(self, "Settings", "Unable to save settings. Check the log for details.")
            return
        self.accept()

