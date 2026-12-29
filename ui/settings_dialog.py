"""Application settings dialog."""

import logging

from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QMessageBox, QVBoxLayout,
)

from lib.settings import LOG_LEVELS, get_dark_mode, get_log_level, save_application_preferences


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

        appearance_group = QGroupBox("Appearance")
        appearance_form = QFormLayout(appearance_group)
        self.dark_mode_checkbox = QCheckBox("Dark mode")
        self.dark_mode_checkbox.setChecked(get_dark_mode())
        appearance_form.addRow(self.dark_mode_checkbox)
        layout.addWidget(appearance_group)

        buttons = QDialogButtonBox()
        buttons.addButton(QDialogButtonBox.StandardButton.Save)
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _save(self):
        try:
            save_application_preferences(self.log_level_combo.currentText(), self.dark_mode_checkbox.isChecked())
        except Exception:
            logging.getLogger("MPMDesktop.Settings").exception("Unable to save settings")
            QMessageBox.warning(self, "Settings", "Unable to save settings. Check the log for details.")
            return
        self.accept()

