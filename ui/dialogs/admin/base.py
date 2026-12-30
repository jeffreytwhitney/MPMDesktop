"""Shared layout for the administration pages."""

from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout


class AdminDialog(QDialog):
    title = ""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(self.title)
        if parent is not None:
            window = parent.window()
            self.resize(window.width() * 4 // 5, window.height() * 4 // 5)
        layout = QVBoxLayout(self)
        self.content_layout = QVBoxLayout()
        layout.addLayout(self.content_layout, 1)
        self.close_buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.close_buttons.rejected.connect(self.reject)
        layout.addWidget(self.close_buttons)
