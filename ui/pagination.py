"""Reusable pagination controls for server-side lists."""

from typing import TYPE_CHECKING

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QWidget

if TYPE_CHECKING:
    from PyQt6.QtCore import pyqtBoundSignal


class PaginationWidget(QWidget):
    if TYPE_CHECKING:
        page_requested: pyqtBoundSignal
    else:
        page_requested = pyqtSignal(int)
    PAGE_BUTTONS = 5

    def __init__(self, parent=None):
        super().__init__(parent)
        self.current_page = 1
        self.total_pages = 1
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addStretch()
        self.buttons_layout = QHBoxLayout()
        self.first_button = QPushButton("|<")
        self.previous_button = QPushButton("<")
        self.next_button = QPushButton(">")
        self.last_button = QPushButton(">|")
        for button, tooltip, target in (
            (self.first_button, "First page", lambda: 1),
            (self.previous_button, "Previous page", lambda: self.current_page - 1),
            (self.next_button, "Next page", lambda: self.current_page + 1),
            (self.last_button, "Last page", lambda: self.total_pages),
        ):
            button.setToolTip(tooltip)
            button.clicked.connect(lambda checked=False, get_target=target: self.page_requested.emit(get_target()))
            self.buttons_layout.addWidget(button)
        self.page_buttons = []
        self.summary_label = QLabel()
        self.buttons_layout.addSpacing(12)
        self.buttons_layout.addWidget(self.summary_label)
        self.buttons_layout.addSpacing(12)
        self.buttons_layout.addWidget(QLabel("Rows per page:"))
        self.page_size_combo = QComboBox()
        self.page_size_combo.addItems(["25", "50", "100", "250"])
        self.buttons_layout.addWidget(self.page_size_combo)
        layout.addLayout(self.buttons_layout)
        layout.addStretch()

    def update_page(self, current_page: int, total_pages: int, total_rows: int, page_size: int):
        self.current_page = current_page
        self.total_pages = total_pages
        for button in self.page_buttons:
            self.buttons_layout.removeWidget(button)
            button.deleteLater()
        self.page_buttons.clear()
        start = max(1, current_page - self.PAGE_BUTTONS // 2)
        end = min(total_pages, start + self.PAGE_BUTTONS - 1)
        start = max(1, end - self.PAGE_BUTTONS + 1)
        for page in range(start, end + 1):
            button = QPushButton(str(page))
            button.setCheckable(True)
            button.setChecked(page == current_page)
            button.setFixedWidth(36)
            button.clicked.connect(lambda checked=False, p=page: self.page_requested.emit(p))
            self.buttons_layout.insertWidget(self.buttons_layout.indexOf(self.next_button), button)
            self.page_buttons.append(button)
        self.first_button.setEnabled(current_page > 1)
        self.previous_button.setEnabled(current_page > 1)
        self.next_button.setEnabled(current_page < total_pages)
        self.last_button.setEnabled(current_page < total_pages)
        first = (current_page - 1) * page_size + 1 if total_rows else 0
        last = min(current_page * page_size, total_rows)
        self.summary_label.setText(f"Showing {first}-{last} of {total_rows}")
