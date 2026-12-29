import logging

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget


class BasePage(QWidget):
    """Base class for pages in the main tab widget."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.logger = logging.getLogger(f"MPMDesktop.{title}")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)

        heading = QLabel(title)
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        heading.setStyleSheet("font-size: 16px; font-weight: bold;")

        placeholder = QLabel("Page scaffold ready")
        placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(heading)
        layout.addWidget(placeholder)
        layout.addStretch()

        self.logger.debug("Initialized %s page", title)

    def reload(self) -> None:
        """Refresh the page's data; pages that load data override this."""

