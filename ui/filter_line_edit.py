"""Text filter that clears on double-click."""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QLineEdit


class FilterLineEdit(QLineEdit):
    def mouseDoubleClickEvent(self, event: QMouseEvent | None) -> None:
        if event is not None and event.button() == Qt.MouseButton.LeftButton:
            self.clear()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)
