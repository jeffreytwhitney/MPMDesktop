import logging

from PyQt6.QtCore import QSize, QSignalBlocker, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ui.theme import theme_icon
from ui.dialogs.add_service_ticket import AddServiceTicketDialog
from ui.dialogs.edit_service_ticket import EditServiceTicketDialog
from data.departments import DepartmentList
from data.service_tickets import ServiceTicketList
from data.service_types import ServiceTypeList
from data.users import UserList
from lib.utilities import get_site_id


class FittingHeader(QHeaderView):
    """Keep interactive columns within the available table width."""

    def __init__(self, parent: QTableWidget) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self._adjusting = False
        self.setMinimumSectionSize(20)
        self.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.sectionResized.connect(self._section_resized)

    def fit_columns(self, preferred_widths: list[int] | None = None) -> None:
        count = self.count()
        width = self.viewport().width()
        minimum = self.minimumSectionSize()
        if not count or width < count * minimum:
            return

        weights = preferred_widths or [self.sectionSize(i) for i in range(count)]
        # Reserve a minimum for every column, then share remaining space in
        # proportion to the space each column would ideally use.
        weights = [max(1, value - minimum) for value in weights]
        extra = width - count * minimum
        total = sum(weights)
        sizes = [minimum + extra * value // total for value in weights]
        for i in range(width - sum(sizes)):
            sizes[i % count] += 1

        self._adjusting = True
        try:
            for i, size in enumerate(sizes):
                self.resizeSection(i, size)
        finally:
            self._adjusting = False

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.fit_columns()

    def _section_resized(self, index: int, old_size: int, new_size: int) -> None:
        if self._adjusting or self.count() < 2:
            return

        # The neighboring columns give up (or receive) the changed width.
        others = list(range(index + 1, self.count())) + list(range(index - 1, -1, -1))
        difference = new_size - old_size
        self._adjusting = True
        try:
            if difference > 0:
                remaining = difference
                for other in others:
                    available = self.sectionSize(other) - self.minimumSectionSize()
                    taken = min(remaining, available)
                    self.resizeSection(other, self.sectionSize(other) - taken)
                    remaining -= taken
                    if not remaining:
                        break
                if remaining:
                    self.resizeSection(index, new_size - remaining)
            elif difference < 0:
                self.resizeSection(others[0], self.sectionSize(others[0]) - difference)
        finally:
            self._adjusting = False


class ServiceTicketsPage(QWidget):
    theme_requested = pyqtSignal()
    settings_requested = pyqtSignal()
    PAGE_BUTTONS = 5
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.logger = logging.getLogger("MPMDesktop.ServiceTickets")
        self.current_page = 1
        self.page_size = 25
        self.total_rows = 0
        self._columns_fitted = False
        self._filter_site_id = None
        self._assignees_loaded = False
        self._service_types_loaded = False
        self.sort_column = 0
        self.sort_order = Qt.SortOrder.DescendingOrder
        self.filter_timer = QTimer(self)
        self.filter_timer.setSingleShot(True)
        self.filter_timer.setInterval(300)
        self.filter_timer.timeout.connect(self.refresh_data)

        self.setObjectName("ServiceTicketsPage")
        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        controls = QHBoxLayout()
        self.add_ticket_button = QPushButton("Add Service Ticket")
        self.add_ticket_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon))
        self.add_ticket_button.setIconSize(QSize(16, 16))
        self.add_ticket_button.clicked.connect(self._add_service_ticket)
        self.show_completed_checkbox = QCheckBox("Show Completed")
        self.show_completed_checkbox.toggled.connect(self._checkbox_filter_changed)
        self.exclude_gaging_checkbox = QCheckBox("Exclude Gaging")
        self.exclude_gaging_checkbox.toggled.connect(self._checkbox_filter_changed)

        controls.addWidget(self.add_ticket_button)
        controls.addWidget(self.show_completed_checkbox)
        controls.addWidget(self.exclude_gaging_checkbox)
        controls.addStretch()
        controls.addWidget(QLabel("Rows per page:"))

        self.page_size_combo = QComboBox()
        self.page_size_combo.addItems(["25", "50", "100", "250"])
        self.page_size_combo.setCurrentText("25")
        self.page_size_combo.currentTextChanged.connect(self._page_size_changed)
        controls.addWidget(self.page_size_combo)
        layout.addLayout(controls)

        self.table = QTableWidget()
        self.table.setColumnCount(12)
        self.table.setHorizontalHeaderLabels([
            "Ticket Number",
            "Ticket Name",
            "Submitted By",
            "Ticket Type",
            "Department",
            "Machine Name",
            "Assigned To",
            "Status",
            "Due Date",
            "Last Updated",
            "Last Updated By",
            "Create Date",
        ])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.setHorizontalHeader(FittingHeader(self.table))
        self.table.setSortingEnabled(False)
        self.table.cellDoubleClicked.connect(self._edit_service_ticket)
        header = self.table.horizontalHeader()
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        header.setSortIndicator(self.sort_column, self.sort_order)
        header.sectionClicked.connect(self._sort_changed)

        self.table.setRowCount(1)
        self.ticket_number_filter = QLineEdit()
        self.ticket_name_filter = QLineEdit()
        for column, field in enumerate((self.ticket_number_filter, self.ticket_name_filter)):
            field.setPlaceholderText("Filter...")
            field.setStyleSheet("QLineEdit { background-color: goldenrod; color: black; }")
            field.textChanged.connect(self._filter_changed)
            self.table.setCellWidget(0, column, field)
        self.submitter_filter = QComboBox()
        self.submitter_filter.addItem("", None)
        self.submitter_filter.currentIndexChanged.connect(self._filter_changed)
        self.table.setCellWidget(0, 2, self.submitter_filter)
        self.ticket_type_filter = QComboBox()
        self.ticket_type_filter.addItem("", None)
        self.ticket_type_filter.currentIndexChanged.connect(self._filter_changed)
        self.table.setCellWidget(0, 3, self.ticket_type_filter)
        self.department_filter = QComboBox()
        self.department_filter.addItem("", None)
        self.department_filter.currentIndexChanged.connect(self._filter_changed)
        self.table.setCellWidget(0, 4, self.department_filter)
        self.assignee_filter = QComboBox()
        self.assignee_filter.addItem("", None)
        self.assignee_filter.addItem("Unassigned", "unassigned")
        self.assignee_filter.currentIndexChanged.connect(self._filter_changed)
        self.table.setCellWidget(0, 6, self.assignee_filter)
        for dropdown in (
            self.submitter_filter, self.ticket_type_filter, self.department_filter, self.assignee_filter,
        ):
            dropdown.setStyleSheet(
                "QComboBox { background-color: goldenrod; }"
            )
        layout.addWidget(self.table)

        footer = QGridLayout()
        footer.setColumnStretch(0, 1)
        footer.setColumnStretch(2, 1)
        footer.addWidget(QWidget(), 0, 0)
        pagination = QHBoxLayout()

        self.first_button = QPushButton("|<")
        self.previous_button = QPushButton("<")
        self.next_button = QPushButton(">")
        self.last_button = QPushButton(">|")

        self.first_button.setToolTip("First page")
        self.previous_button.setToolTip("Previous page")
        self.next_button.setToolTip("Next page")
        self.last_button.setToolTip("Last page")

        self.first_button.clicked.connect(lambda: self.go_to_page(1))
        self.previous_button.clicked.connect(lambda: self.go_to_page(self.current_page - 1))
        self.next_button.clicked.connect(lambda: self.go_to_page(self.current_page + 1))
        self.last_button.clicked.connect(self.go_to_last_page)

        pagination.addWidget(self.first_button)
        pagination.addWidget(self.previous_button)

        self.page_button_layout = pagination
        self.page_buttons: list[QPushButton] = []

        pagination.addWidget(self.next_button)
        pagination.addWidget(self.last_button)

        self.summary_label = QLabel()
        pagination.addSpacing(12)
        pagination.addWidget(self.summary_label)

        footer.addLayout(pagination, 0, 1, Qt.AlignmentFlag.AlignVCenter)
        actions = QHBoxLayout()
        actions.addStretch()
        self.theme_button = QToolButton()
        self.theme_button.setFixedSize(28, 28)
        self.theme_button.setIcon(theme_icon())
        self.theme_button.setIconSize(QSize(20, 20))
        self.theme_button.setToolTip("Switch to dark theme")
        self.theme_button.setAccessibleName("Toggle light and dark theme")
        self.theme_button.clicked.connect(self.theme_requested.emit)
        actions.addWidget(self.theme_button)
        self.settings_button = QToolButton()
        self.settings_button.setFixedSize(28, 28)
        self.settings_button.setText("⚙")
        self.settings_button.setToolTip("Settings")
        self.settings_button.setAccessibleName("Settings")
        self.settings_button.clicked.connect(self.settings_requested.emit)
        actions.addWidget(self.settings_button)
        footer.setColumnMinimumWidth(0, 62)
        footer.setColumnMinimumWidth(2, 62)
        footer.addLayout(actions, 0, 2, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(footer)

    def _add_service_ticket(self) -> None:
        try:
            dialog = AddServiceTicketDialog(self)
        except Exception:
            self.logger.exception("Unable to open Add Service Ticket")
            QMessageBox.warning(
                self, "Add Service Ticket", "Unable to open the form. Check the log for details.",
            )
            return
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.current_page = 1
            self.refresh_data()

    def _edit_service_ticket(self, row: int, _column: int) -> None:
        if row < 1:
            return
        item = self.table.item(row, 0)
        ticket_id = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if not isinstance(ticket_id, int):
            return
        try:
            dialog = EditServiceTicketDialog(ticket_id, self)
        except Exception:
            self.logger.exception("Unable to open Edit Service Ticket")
            QMessageBox.warning(
                self, "Edit Service Ticket", "Unable to open the form. Check the log for details.",
            )
            return
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh_data()

    def _checkbox_filter_changed(self) -> None:
        self.current_page = 1
        self.refresh_data()

    def _page_size_changed(self, text: str) -> None:
        self.page_size = int(text)
        self.current_page = 1
        self.refresh_data()

    def _sort_changed(self, column: int) -> None:
        if column == self.sort_column:
            self.sort_order = (
                Qt.SortOrder.AscendingOrder
                if self.sort_order == Qt.SortOrder.DescendingOrder
                else Qt.SortOrder.DescendingOrder
            )
        else:
            self.sort_column = column
            self.sort_order = (
                Qt.SortOrder.DescendingOrder if column == 0 else Qt.SortOrder.AscendingOrder
            )
        self.table.horizontalHeader().setSortIndicator(self.sort_column, self.sort_order)
        self.current_page = 1
        self.refresh_data()

    def _filter_changed(self) -> None:
        self.current_page = 1
        self.filter_timer.start()

    def reload(self) -> None:
        """Refresh the current page without losing the selected ticket or scroll position."""
        scroll_bar = self.table.verticalScrollBar()
        scroll_position = scroll_bar.value()
        selected = self.table.selectionModel().selectedRows()
        selected_item = self.table.item(selected[0].row(), 0) if selected else None
        selected_id = selected_item.data(Qt.ItemDataRole.UserRole) if selected_item else None
        self.refresh_data()
        if selected_id is not None:
            for row in range(1, self.table.rowCount()):
                if self.table.item(row, 0).data(Qt.ItemDataRole.UserRole) == selected_id:
                    self.table.selectRow(row)
                    break
        scroll_bar.setValue(scroll_position)

    def refresh_data(self) -> None:
        self.filter_timer.stop()
        try:
            site_id = get_site_id()
            if site_id != self._filter_site_id:
                departments = DepartmentList().get_departments_for_site(site_id)
                submitters = UserList().get_active_service_ticket_submitters(site_id)
                blocker = QSignalBlocker(self.department_filter)
                self.department_filter.clear()
                self.department_filter.addItem("", None)
                for department in departments:
                    self.department_filter.addItem(department.name or "", department.id)
                del blocker
                blocker = QSignalBlocker(self.submitter_filter)
                self.submitter_filter.clear()
                self.submitter_filter.addItem("", None)
                for submitter in submitters:
                    self.submitter_filter.addItem(submitter.name or "", submitter.id)
                del blocker
                self._filter_site_id = site_id
                self.current_page = 1
            if not self._assignees_loaded:
                users = UserList().get_active_metrology_users()
                for user in users:
                    self.assignee_filter.addItem(user.name or "", user.id)
                self._assignees_loaded = True
            if not self._service_types_loaded:
                types = ServiceTypeList().get_active_service_types()
                for ticket_type in types:
                    self.ticket_type_filter.addItem(ticket_type.name or "", ticket_type.id)
                self._service_types_loaded = True
            assignee = self.assignee_filter.currentData()
            result = ServiceTicketList().page(
                site_id=site_id,
                show_completed=self.show_completed_checkbox.isChecked(),
                exclude_gaging=self.exclude_gaging_checkbox.isChecked(),
                ticket_number=self.ticket_number_filter.text(),
                ticket_name=self.ticket_name_filter.text(),
                department_id=self.department_filter.currentData(),
                submitter_id=self.submitter_filter.currentData(),
                ticket_type_id=self.ticket_type_filter.currentData(),
                assignee_id=assignee if isinstance(assignee, int) else None,
                unassigned=assignee == "unassigned",
                sort_column=self.sort_column,
                descending=self.sort_order == Qt.SortOrder.DescendingOrder,
                page=self.current_page,
                page_size=self.page_size,
            )
            self.total_rows = result.total_rows
            self.current_page = result.page
            self._populate_table(result.records)
            self._update_pagination(result.total_pages)
        except Exception:
            self.logger.exception("Unable to load service tickets")
            self.table.setRowCount(1)
            self.summary_label.setText("Unable to load data")

    def _populate_table(self, records: list[dict]) -> None:
        # Keep the filter widgets in row zero when results change.
        self.table.setRowCount(1)
        self.table.setRowCount(len(records) + 1)

        for row_index, record in enumerate(records, start=1):
            values = [
                record.get("TicketNumber"),
                record.get("TicketName"),
                self._first_value(record.get("InitiatorFullName"), record.get("InitiatorDisplayName")),
                record.get("ServiceType"),
                record.get("DepartmentName"),
                record.get("MetrologyMachineName"),
                record.get("AssignedToName"),
                record.get("ServiceStatus"),
                self._format_datetime(record.get("DueDate")),
                self._format_datetime(record.get("UpdateTimestamp")),
                self._first_value(record.get("LastUpdatedByFullName"), record.get("LastUpdatedByDisplayName")),
                self._format_datetime(record.get("CreateTimestamp")),
            ]

            for column_index, value in enumerate(values):
                item = QTableWidgetItem("" if value is None else str(value))
                item.setToolTip(item.text())
                item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row_index, column_index, item)
            self.table.item(row_index, 0).setData(Qt.ItemDataRole.UserRole, record.get("ID"))

        if not self._columns_fitted:
            self._columns_fitted = True
            QTimer.singleShot(0, self._fit_initial_columns)

    def _fit_initial_columns(self) -> None:
        header = self.table.horizontalHeader()
        widths = [
            max(self.table.sizeHintForColumn(i), header.sectionSizeHint(i))
            for i in range(self.table.columnCount())
        ]
        header.fit_columns(widths)

    @staticmethod
    def _first_value(*values):
        for value in values:
            if value not in (None, ""):
                return value
        return ""

    @staticmethod
    def _format_datetime(value) -> str:
        if value is None:
            return ""
        if hasattr(value, "strftime"):
            return value.strftime("%m/%d/%Y %I:%M %p")
        return str(value)

    def go_to_page(self, page: int) -> None:
        total_pages = max(1, (self.total_rows + self.page_size - 1) // self.page_size)
        page = max(1, min(page, total_pages))
        if page == self.current_page:
            return
        self.current_page = page
        self.refresh_data()

    def go_to_last_page(self) -> None:
        total_pages = max(1, (self.total_rows + self.page_size - 1) // self.page_size)
        self.go_to_page(total_pages)

    def _update_pagination(self, total_pages: int) -> None:
        for button in self.page_buttons:
            self.page_button_layout.removeWidget(button)
            button.deleteLater()
        self.page_buttons.clear()

        if total_pages <= self.PAGE_BUTTONS:
            start_page = 1
            end_page = total_pages
        else:
            half = self.PAGE_BUTTONS // 2
            start_page = max(1, self.current_page - half)
            end_page = min(total_pages, start_page + self.PAGE_BUTTONS - 1)
            if end_page - start_page + 1 < self.PAGE_BUTTONS:
                start_page = max(1, end_page - self.PAGE_BUTTONS + 1)

        for page in range(start_page, end_page + 1):
            button = QPushButton(str(page))
            button.setCheckable(True)
            button.setChecked(page == self.current_page)
            button.setFixedWidth(36)
            button.clicked.connect(lambda checked=False, p=page: self.go_to_page(p))
            next_index = self.page_button_layout.indexOf(self.next_button)
            self.page_button_layout.insertWidget(next_index, button)
            self.page_buttons.append(button)

        self.first_button.setEnabled(self.current_page > 1)
        self.previous_button.setEnabled(self.current_page > 1)
        self.next_button.setEnabled(self.current_page < total_pages)
        self.last_button.setEnabled(self.current_page < total_pages)

        first_row = (self.current_page - 1) * self.page_size + 1 if self.total_rows else 0
        last_row = min(self.current_page * self.page_size, self.total_rows)
        self.summary_label.setText(f"Showing {first_row}-{last_row} of {self.total_rows}")