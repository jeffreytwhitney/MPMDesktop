"""Paginated programming-task list."""

import calendar
import logging
from datetime import date, datetime
from html import escape
from urllib.parse import urlencode

from PyQt6.QtCore import QEvent, QSignalBlocker, QSize, Qt, QTimer, QUrl
from PyQt6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPalette, QPen, QPixmap, QResizeEvent
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel,
    QMessageBox, QStyle, QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget,
)

from data.departments import DepartmentList
from data.task_statuses import TaskStatusList
from data.task_types import TaskTypeList
from data.tasks import TaskList
from data.users import UserList
from lib.settings import get_task_preferences, save_task_assignee, save_task_exclude_waiting
from lib.utilities import get_site_id
from ui.dialogs.programming_tasks import (
    AddProgrammingNoteDialog, AddProgrammingTimeDialog, EditProgrammingTaskDialog,
    EditProgrammingTicketDialog,
)
from ui.filter_line_edit import FilterLineEdit
from ui.pagination import PaginationWidget


def _clock_icon() -> QIcon:
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor("#808080"), 2.5))
    painter.drawEllipse(4, 4, 24, 24)
    painter.drawLine(16, 8, 16, 16)
    painter.drawLine(16, 16, 21, 19)
    painter.end()
    return QIcon(pixmap)


def task_color(record: dict, today: date | None = None) -> str | None:
    if record.get("IsCompleteOrCancelled") == 1:
        return "#505050"
    today = today or date.today()

    def as_date(value):
        if isinstance(value, datetime):
            return value.date()
        return value if isinstance(value, date) else None

    due = as_date(record.get("DueDateValue"))
    started = as_date(record.get("DateStartedValue"))
    if due is not None and due < today:
        return "#e02020"
    status = (record.get("Status") or "").strip().casefold()
    if record.get("StatusID") in (3, 8, 9) or status.startswith("waiting"):
        return "#1671d9"
    if record.get("StatusID") == 2 or status == "started":
        year, month = (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
        month_ago = date(year, month, min(today.day, calendar.monthrange(year, month)[1]))
        return "#d16b00" if started is not None and started < month_ago else "#168322"
    return None


class TaskHeader(QHeaderView):
    ACTION_WIDTH = 40
    PREFERRED_WIDTHS = (80, 205, 195, 60, 55, 65, 110, 65, 160, 140,
                        100, 78, 78, 78, 55, 65, 110, 140, 78)

    def __init__(self, parent: QTableWidget) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setMinimumSectionSize(20)
        self.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.setFixedHeight(2 * self.fontMetrics().lineSpacing() + 8)

    def resizeEvent(self, event: QResizeEvent | None) -> None:
        super().resizeEvent(event)
        if self.count() != len(self.PREFERRED_WIDTHS) + 3:
            return
        minimum = self.minimumSectionSize()
        available = max(0, self.viewport().width() - 3 * self.ACTION_WIDTH
                        - len(self.PREFERRED_WIDTHS) * minimum)
        weights = [width - minimum for width in self.PREFERRED_WIDTHS]
        total = sum(weights)
        sizes = [minimum + available * weight // total for weight in weights]
        for index in range(available - sum(size - minimum for size in sizes)):
            sizes[index] += 1
        for column, width in enumerate((self.ACTION_WIDTH,) * 3 + tuple(sizes)):
            self.resizeSection(column, width)


class TasksPage(QWidget):
    SUMMARY_TOTAL_BACKGROUND = "#707070"
    HEADERS = (
        "Add\nNote", "Add\nTime", "1F", "Ticket\nNbr", "Ticket\nName", "Part\nNumber",
        "Cur\nRun", "Rev", "Op\nNum", "Status", "In\nSched", "Task\nType", "Assigned\nTo",
        "Job\nNbr", "Date\nStarted", "Due\nDate", "Sched\nDue Date", "Man\nDt", "Total\nHrs",
        "Department", "Submitter", "Create\nDate",
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.logger = logging.getLogger("MPMDesktop.Tasks")
        self.current_page = 1
        self.page_size = 25
        self.total_rows = 0
        self.sort_column = None
        self.descending = False
        self._site_id = None
        self._summary_site_id = None
        self._options_loaded = False
        self._assignee, exclude_waiting = get_task_preferences()
        self._exclude_waiting = exclude_waiting
        self.filter_timer = QTimer(self)
        self.filter_timer.setSingleShot(True)
        self.filter_timer.setInterval(300)
        self.filter_timer.timeout.connect(self.refresh_data)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 2)
        top = QHBoxLayout()
        filters = QVBoxLayout()
        self.include_not_scheduled = QCheckBox("Include Not Scheduled")
        self.show_completed = QCheckBox("Show Completed")
        self.exclude_waiting = QCheckBox("Exclude Waiting")
        self.exclude_waiting.setChecked(self._exclude_waiting)
        self.exclude_same_date = QCheckBox("Exclude Same Date")
        for checkbox in (self.include_not_scheduled, self.show_completed, self.exclude_same_date):
            checkbox.toggled.connect(self._filter_changed)
        self.exclude_waiting.toggled.connect(self._waiting_changed)
        for checkbox in (self.include_not_scheduled, self.show_completed,
                         self.exclude_waiting, self.exclude_same_date):
            filters.addWidget(checkbox)
        top.addLayout(filters)
        top.setAlignment(filters, Qt.AlignmentFlag.AlignTop)
        top.addStretch()
        self.summary = QTableWidget(0, 7)
        self.summary.setHorizontalHeaderLabels(["TaskType", "NST", "ST", "Wait", "NSch", "TOTAL", "UnAsn"])
        self.summary.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.summary.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.summary.verticalHeader().setVisible(False)
        self.summary.verticalHeader().setMinimumSectionSize(18)
        self.summary.verticalHeader().setDefaultSectionSize(20)
        self.summary.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.summary.setFixedWidth(370)
        self.summary.horizontalHeaderItem(5).setBackground(QColor(self.SUMMARY_TOTAL_BACKGROUND))
        self.summary.horizontalHeaderItem(5).setForeground(QColor("#ffffff"))
        self._resize_summary()
        top.addWidget(self.summary)
        layout.addLayout(top)

        self.table = QTableWidget(1, len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        for column, title in enumerate(self.HEADERS):
            self.table.horizontalHeaderItem(column).setToolTip(title.replace("\n", " "))
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setMinimumSectionSize(18)
        self.table.verticalHeader().setDefaultSectionSize(20)
        self.table.setRowHeight(0, 28)
        self.action_icons = (
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon),
            _clock_icon(),
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileLinkIcon),
        )
        header = TaskHeader(self.table)
        self.table.setHorizontalHeader(header)
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        header.setSortIndicator(15, Qt.SortOrder.AscendingOrder)
        header.sectionClicked.connect(self._sort_changed)
        self.ticket_number_filter = FilterLineEdit()
        self.ticket_name_filter = FilterLineEdit()
        self.part_number_filter = FilterLineEdit()
        for column, field in ((3, self.ticket_number_filter), (4, self.ticket_name_filter),
                              (5, self.part_number_filter)):
            field.setPlaceholderText("Filter...")
            field.setStyleSheet("QLineEdit { background-color: goldenrod; color: black; }")
            field.textChanged.connect(self._filter_changed)
            self.table.setCellWidget(0, column, field)
        self.status_filter, self.type_filter, self.assignee_filter = QComboBox(), QComboBox(), QComboBox()
        self.department_filter, self.submitter_filter = QComboBox(), QComboBox()
        for column, combo in ((9, self.status_filter), (11, self.type_filter), (12, self.assignee_filter),
                              (19, self.department_filter), (20, self.submitter_filter)):
            combo.addItem("", None)
            combo.setStyleSheet("QComboBox { background-color: goldenrod; }")
            self.table.setCellWidget(0, column, combo)
        self.assignee_filter.addItem("Unassigned", -1)
        for combo in (self.status_filter, self.type_filter, self.department_filter, self.submitter_filter):
            combo.currentIndexChanged.connect(self._filter_changed)
        self.assignee_filter.currentIndexChanged.connect(self._assignee_changed)
        layout.addWidget(self.table)
        self.pagination = PaginationWidget()
        self.pagination.page_requested.connect(self.go_to_page)
        self.pagination.page_size_combo.currentTextChanged.connect(self._page_size_changed)
        layout.addWidget(self.pagination)

    def changeEvent(self, event: QEvent | None) -> None:
        super().changeEvent(event)
        if event is None or event.type() != QEvent.Type.PaletteChange or not hasattr(self, "table"):
            return
        color = self._completed_color()
        for row in range(1, self.table.rowCount()):
            first = self.table.item(row, 3)
            if first is None or not first.data(Qt.ItemDataRole.UserRole):
                continue
            for column in range(3, self.table.columnCount()):
                item = self.table.item(row, column)
                if item is not None:
                    item.setForeground(QColor(color))
                    link = self.table.cellWidget(row, column)
                    if isinstance(link, QLabel):
                        link.setText(f'<a href="open" style="color: {color}">{escape(item.toolTip())}</a>')

    def _completed_color(self) -> str:
        base = self.palette().color(QPalette.ColorRole.Base)
        return "#b5b5b5" if base.lightness() < 128 else "#505050"

    def _load_options(self, site_id):
        if not self._options_loaded:
            statuses = TaskStatusList().get_all_task_statuses()
            types = TaskTypeList().get_all_task_types()
            assignees = UserList().get_active_metrology_users()
            for combo, options in ((self.status_filter, statuses), (self.type_filter, types),
                                   (self.assignee_filter, assignees)):
                with QSignalBlocker(combo):
                    for option in options:
                        combo.addItem(option.name or "", option.id)
            with QSignalBlocker(self.assignee_filter):
                index = self.assignee_filter.findData(self._assignee)
                if index < 0:
                    self.assignee_filter.addItem(f"Unavailable user ({self._assignee})", self._assignee)
                    index = self.assignee_filter.count() - 1
                self.assignee_filter.setCurrentIndex(index)
            self._options_loaded = True
        if site_id != self._site_id:
            departments = DepartmentList().get_departments_for_site(site_id)
            submitters = TaskList().submitters(site_id)
            for combo, options in ((self.department_filter, departments), (self.submitter_filter, submitters)):
                with QSignalBlocker(combo):
                    combo.clear()
                    combo.addItem("", None)
                    for option in options:
                        combo.addItem(option.name or "", option.id)
            self._site_id = site_id
            self.current_page = 1

    def _filter_changed(self, *_):
        self.current_page = 1
        self.filter_timer.start()

    def _assignee_changed(self, *_):
        value = self.assignee_filter.currentData()
        try:
            save_task_assignee(value)
        except Exception:
            self.logger.exception("Unable to save task assignee preference")
            with QSignalBlocker(self.assignee_filter):
                self.assignee_filter.setCurrentIndex(max(0, self.assignee_filter.findData(self._assignee)))
            QMessageBox.warning(self, "Tasks", "Unable to save assignee filter. Check the log for details.")
            return
        self._assignee = value
        self._filter_changed()

    def _waiting_changed(self, checked):
        try:
            save_task_exclude_waiting(checked)
        except Exception:
            self.logger.exception("Unable to save task waiting preference")
            with QSignalBlocker(self.exclude_waiting):
                self.exclude_waiting.setChecked(self._exclude_waiting)
            QMessageBox.warning(self, "Tasks", "Unable to save waiting filter. Check the log for details.")
            return
        self._exclude_waiting = checked
        self._filter_changed()

    def _page_size_changed(self, text):
        self.page_size = int(text)
        self._filter_changed()

    def _sort_changed(self, column):
        if column < 3:
            return
        self.descending = (not self.descending if self.sort_column == column
                           else self.sort_column is None and column == 15)
        self.sort_column = column
        self.table.horizontalHeader().setSortIndicator(
            column, Qt.SortOrder.DescendingOrder if self.descending else Qt.SortOrder.AscendingOrder)
        self._filter_changed()

    def go_to_page(self, page):
        pages = max(1, (self.total_rows + self.page_size - 1) // self.page_size)
        page = max(1, min(page, pages))
        if page != self.current_page:
            self.current_page = page
            self.refresh_data()

    def reload(self):
        self.refresh_data(refresh_summary=True)

    def refresh_data(self, *, refresh_summary=False):
        self.filter_timer.stop()
        try:
            site_id = get_site_id()
            self._load_options(site_id)
            query = TaskList()
            summary = query.summary(site_id) if refresh_summary or site_id != self._summary_site_id else None
            result = query.filtered_page(
                site_id=site_id, page=self.current_page, page_size=self.page_size,
                include_not_scheduled=self.include_not_scheduled.isChecked(),
                show_completed=self.show_completed.isChecked(), exclude_waiting=self.exclude_waiting.isChecked(),
                exclude_same_date=self.exclude_same_date.isChecked(), assignee_id=self.assignee_filter.currentData(),
                status_id=self.status_filter.currentData(), task_type_id=self.type_filter.currentData(),
                department_id=self.department_filter.currentData(), submitter_id=self.submitter_filter.currentData(),
                ticket_number=self.ticket_number_filter.text(), ticket_name=self.ticket_name_filter.text(),
                part_number=self.part_number_filter.text(), sort_column=self.sort_column, descending=self.descending,
            )
            if summary is not None:
                self._populate_summary(summary)
                self._summary_site_id = site_id
            self.current_page, self.total_rows = result.page, result.total_rows
            self._populate_table(result.records)
            self.pagination.update_page(result.page, result.total_pages, result.total_rows, self.page_size)
        except Exception:
            self.logger.exception("Unable to load programming tasks")
            self.table.setRowCount(1)
            self._populate_summary([])
            self._summary_site_id = None
            self.total_rows = 0
            self.current_page = 1
            self.pagination.update_page(1, 1, 0, self.page_size)
            self.pagination.summary_label.setText("Unable to load data")

    def _populate_summary(self, records):
        records = sorted(records, key=lambda row: (row.get("TaskType") == "TOTAL", row.get("TaskType") or ""))
        self.summary.setRowCount(len(records))
        fields = ("TaskType", "NotStartedCount", "StartedCount", "WaitingCount",
                  "NotScheduledCount", "TotalByType", "UnassignedCount")
        for row, record in enumerate(records):
            for column, field in enumerate(fields):
                value = record.get(field)
                item = QTableWidgetItem("" if value is None else str(value))
                if column == 5 or record.get("TaskType") == "TOTAL":
                    item.setBackground(QColor(self.SUMMARY_TOTAL_BACKGROUND))
                    item.setForeground(QColor("#ffffff"))
                self.summary.setItem(row, column, item)
        self._resize_summary()

    def _resize_summary(self):
        header_height = self.summary.horizontalHeader().sizeHint().height()
        rows_height = sum(self.summary.rowHeight(row) for row in range(self.summary.rowCount()))
        self.summary.setFixedHeight(min(180, header_height + rows_height + 2 * self.summary.frameWidth()))

    def _populate_table(self, records):
        self.table.setRowCount(1)
        self.table.setRowCount(len(records) + 1)
        for row, record in enumerate(records, 1):
            color = task_color(record)
            completed = record.get("IsCompleteOrCancelled") == 1
            if completed:
                color = self._completed_color()
            task_id, ticket_id = record.get("ID"), record.get("ProjectID")
            for column, title, action in (
                (0, "Add Note", lambda checked=False, task=task_id: self._open_dialog(AddProgrammingNoteDialog, task)),
                (1, "Add Time", lambda checked=False, task=task_id: self._open_dialog(AddProgrammingTimeDialog, task)),
                (2, "Open in 1Factory", lambda checked=False, part=record.get("TaskNameSearch") or record.get("TaskName"):
                 self._open_1factory(part)),
            ):
                button = QToolButton()
                button.setAutoRaise(True)
                button.setIcon(self.action_icons[column])
                button.setIconSize(QSize(14, 14))
                button.setToolTip(title)
                button.setAccessibleName(title)
                button.clicked.connect(action)
                self.table.setCellWidget(row, column, button)
            fields = (
                "ProjectTicketNumber", "ProjectName", "TaskName", "CurrentlyRunningDisplay",
                "ManufacturingRev", "Operation", "Status", "IsInSchedule", "TaskType", "AssignedToName",
                "JobNumber", "DateStarted", "DueDate", "ScheduledDueDate", "ManualDueDate",
                "SumOfHours", "DepartmentName", "InitiatorName", "CreatedTimestamp",
            )
            for column, field in enumerate(fields, 3):
                value = record.get(field)
                if field == "ManualDueDate":
                    value = "Yes" if value == 1 else "No"
                text = "" if value is None else str(value)
                has_link = column in (3, 4, 5) and bool(text)
                item = QTableWidgetItem("" if has_link else text)
                if column == 3 and completed:
                    item.setData(Qt.ItemDataRole.UserRole, True)
                if color:
                    item.setForeground(QColor(color))
                item.setToolTip(text)
                self.table.setItem(row, column, item)
                if has_link:
                    target = ticket_id if column in (3, 4) else task_id
                    dialog = EditProgrammingTicketDialog if column in (3, 4) else EditProgrammingTaskDialog
                    link = QLabel()
                    style = f' style="color: {color}"' if color else ""
                    link.setText(f'<a href="open"{style}>{escape(text)}</a>')
                    link.setToolTip(text)
                    link.setAccessibleName(text)
                    link.linkActivated.connect(lambda _, d=dialog, record_id=target: self._open_dialog(d, record_id))
                    self.table.setCellWidget(row, column, link)

    def _open_dialog(self, dialog_class, record_id):
        if not isinstance(record_id, int):
            QMessageBox.warning(self, "Tasks", "The selected record has no valid ID.")
            return
        try:
            dialog = dialog_class(record_id, self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.refresh_data()
        except Exception:
            self.logger.exception("Unable to open programming dialog")
            QMessageBox.warning(self, "Tasks", "Unable to open the form. Check the log for details.")

    def _open_1factory(self, part):
        if not part:
            QMessageBox.warning(self, "Tasks", "This task does not have a part number.")
            return
        query = urlencode({"f3": "0", "search": str(part)})
        url = QUrl.fromEncoded(f"https://val.1factory.com/plans/list?{query}".encode("ascii"))
        if not QDesktopServices.openUrl(url):
            QMessageBox.warning(self, "Tasks", "Unable to open 1Factory.")
