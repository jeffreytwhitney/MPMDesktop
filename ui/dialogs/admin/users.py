"""User maintenance list and add/edit form."""

import logging

from PyQt6.QtCore import QSignalBlocker, Qt
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QRadioButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from data.departments import DepartmentList
from data.sites import SiteList
from data.user_types import UserTypeList
from data.users import UserList, Users, get_current_user
from lib.utilities import get_site_id
from ui.dialogs.admin.base import AdminDialog
from ui.pagination import PaginationWidget


class UserEditorDialog(QDialog):
    def __init__(self, site_id: int, user_id: int | None = None, parent=None):
        super().__init__(parent)
        self.logger = logging.getLogger("MPMDesktop.UserEditor")
        self.site_id = site_id
        self.user_id = user_id
        self.setWindowTitle("Edit User" if user_id is not None else "Add User")
        self.resize(400, 300)
        record = Users().get(user_id) if user_id is not None else None
        if user_id is not None and record is None:
            raise ValueError("User no longer exists.")
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)

        self.first_name = QLineEdit((record or {}).get("FName") or "")
        self.last_name = QLineEdit((record or {}).get("LName") or "")
        self.employee_number = QLineEdit((record or {}).get("EmployeeNumber") or "")
        self.email = QLineEdit((record or {}).get("EMailAddress") or "")
        self.network_username = QLineEdit((record or {}).get("NetworkUserName") or "")
        if record is None:
            self.email.textChanged.connect(
                lambda email: self.network_username.setText(email.partition("@")[0].upper())
            )
        for field in (self.first_name, self.last_name, self.email, self.network_username):
            field.setMaxLength(255)
        self.employee_number.setMaxLength(10)
        form.addRow("First Name*:", self.first_name)
        form.addRow("Last Name*:", self.last_name)

        departments = DepartmentList().get_departments_for_site(site_id)
        types = UserTypeList().get_all_user_types()
        if record is None:
            self.department_combo = QComboBox()
            self.user_type_combo = QComboBox()
            for combo, options in ((self.department_combo, departments), (self.user_type_combo, types)):
                combo.addItem("", None)
                for option in options:
                    combo.addItem(option.name or "", option.id)
            form.addRow("Department*:", self.department_combo)
            form.addRow("User Type*:", self.user_type_combo)
        else:
            department = next((option.name for option in departments
                               if option.id == record["DepartmentID"]), None)
            user_type = next((option.name for option in types
                              if option.id == record["UserTypeID"]), None)
            form.addRow("Department:", QLabel(department or ""))
            form.addRow("User Type:", QLabel(user_type or ""))
            self.active_yes, self.active_no = self._radio_buttons(form, "Is Active*:", record["IsActive"] == 1)

        if record is None:
            self.admin_combo = QComboBox()
            self.admin_combo.addItem("No", 0)
            self.admin_combo.addItem("Yes", 1)
            form.addRow("Is Admin*:", self.admin_combo)
        else:
            self.admin_yes, self.admin_no = self._radio_buttons(form, "Is Admin*:", record["IsAdmin"] == 1)
        form.addRow("Employee Number*:", self.employee_number)
        form.addRow("EMail Address*:", self.email)
        form.addRow("Network Username*:", self.network_username)
        buttons = QDialogButtonBox()
        buttons.addButton(QDialogButtonBox.StandardButton.Save)
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @staticmethod
    def _radio_buttons(form, label, checked):
        container = QWidget()
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        yes, no = QRadioButton("Yes"), QRadioButton("No")
        yes.setChecked(checked)
        no.setChecked(not checked)
        layout.addWidget(yes)
        layout.addWidget(no)
        layout.addStretch()
        form.addRow(label, container)
        return yes, no

    def _save(self):
        try:
            current_user = get_current_user()
            if (current_user is None or current_user.is_active != 1
                    or not current_user.employee_number or not current_user.employee_number.strip()):
                raise ValueError("An active current user with an employee number is required.")
            values = dict(
                first_name=self.first_name.text(), last_name=self.last_name.text(),
                employee_number=self.employee_number.text(), email=self.email.text(),
                network_username=self.network_username.text(),
                is_admin=self.admin_combo.currentData() if self.user_id is None else int(self.admin_yes.isChecked()),
                update_user_employee_number=current_user.employee_number,
            )
            if self.user_id is None:
                if self.department_combo.currentData() is None or self.user_type_combo.currentData() is None:
                    raise ValueError("Department and User Type are required.")
                Users().add(site_id=self.site_id, department_id=self.department_combo.currentData(),
                            user_type_id=self.user_type_combo.currentData(), **values)
            else:
                Users().update(user_id=self.user_id, is_active=int(self.active_yes.isChecked()), **values)
        except ValueError as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))
            return
        except Exception:
            self.logger.exception("Unable to save user")
            QMessageBox.warning(self, self.windowTitle(), "Unable to save user. Check the log for details.")
            return
        self.accept()


class UsersDialog(AdminDialog):
    title = "Users"
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("User Maintenance")
        self.resize(1880, 1000)
        self.close_buttons.hide()
        self.logger = logging.getLogger("MPMDesktop.Users")
        self.current_page = 1
        self.page_size = 25
        self.total_rows = 0
        self.sort_column = 0
        self.sort_order = Qt.SortOrder.AscendingOrder

        site_row = QHBoxLayout()
        site_row.addWidget(QLabel("Site:"))
        self.site_combo = QComboBox()
        site_row.addWidget(self.site_combo)
        site_row.addStretch()
        self.content_layout.addLayout(site_row)
        self.content_layout.addWidget(QLabel("Users:"))
        controls = QHBoxLayout()
        self.add_button = QPushButton("+ Add User")
        self.add_button.clicked.connect(self._add_user)
        controls.addWidget(self.add_button)
        self.include_inactive = QCheckBox("Include Inactive")
        self.include_inactive.toggled.connect(self._filter_changed)
        controls.addWidget(self.include_inactive)
        controls.addStretch()
        controls.addWidget(QLabel("Rows per page:"))
        self.page_size_combo = QComboBox()
        self.page_size_combo.addItems(["25", "50", "100", "250"])
        self.page_size_combo.currentTextChanged.connect(self._page_size_changed)
        controls.addWidget(self.page_size_combo)
        self.content_layout.addLayout(controls)

        self.table = QTableWidget(1, 5)
        self.table.setHorizontalHeaderLabels(["Name", "User Type", "Department", "Is Active", "Is Admin"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        header.setSortIndicator(0, self.sort_order)
        header.sectionClicked.connect(self._sort_changed)
        self.table.cellDoubleClicked.connect(self._edit_user)
        self.type_filter = QComboBox()
        self.department_filter = QComboBox()
        for column, combo in ((1, self.type_filter), (2, self.department_filter)):
            combo.addItem("", None)
            combo.setStyleSheet("QComboBox { background-color: goldenrod; }")
            combo.currentIndexChanged.connect(self._filter_changed)
            self.table.setCellWidget(0, column, combo)
        self.content_layout.addWidget(self.table)

        self.pagination = PaginationWidget()
        self.pagination.page_requested.connect(self.go_to_page)
        self.summary_label = self.pagination.summary_label
        self.content_layout.addWidget(self.pagination)
        try:
            for option in SiteList().get_all_sites():
                self.site_combo.addItem(option.name or "", option.id)
            selected = self.site_combo.findData(get_site_id())
            if selected >= 0:
                self.site_combo.setCurrentIndex(selected)
            for option in UserTypeList().get_all_user_types():
                self.type_filter.addItem(option.name or "", option.id)
            self.site_combo.currentIndexChanged.connect(self._site_changed)
            self._site_changed()
        except Exception:
            self.logger.exception("Unable to load user maintenance options")
            self.summary_label.setText("Unable to load data")

    def go_to_page(self, page):
        total_pages = max(1, (self.total_rows + self.page_size - 1) // self.page_size)
        page = max(1, min(page, total_pages))
        if page != self.current_page:
            self.current_page = page
            self.refresh_data()

    def _update_pagination(self, total_pages):
        self.pagination.update_page(self.current_page, total_pages, self.total_rows, self.page_size)

    def _site_changed(self, *_):
        self.current_page = 1
        site_id = self.site_combo.currentData()
        try:
            departments = DepartmentList().get_departments_for_site(site_id) if site_id is not None else []
            with QSignalBlocker(self.department_filter):
                self.department_filter.clear()
                self.department_filter.addItem("", None)
                for option in departments:
                    self.department_filter.addItem(option.name or "", option.id)
            self.add_button.setEnabled(site_id is not None)
            self.refresh_data()
        except Exception:
            self.logger.exception("Unable to load departments")
            self.table.setRowCount(1)
            self.summary_label.setText("Unable to load data")

    def _filter_changed(self, *_):
        self.current_page = 1
        self.refresh_data()

    def _page_size_changed(self, text):
        self.page_size = int(text)
        self._filter_changed()

    def _sort_changed(self, column):
        if column == self.sort_column:
            self.sort_order = (Qt.SortOrder.DescendingOrder if self.sort_order == Qt.SortOrder.AscendingOrder
                               else Qt.SortOrder.AscendingOrder)
        else:
            self.sort_column = column
            self.sort_order = Qt.SortOrder.AscendingOrder
        self.table.horizontalHeader().setSortIndicator(column, self.sort_order)
        self._filter_changed()

    def refresh_data(self):
        try:
            site_id = self.site_combo.currentData()
            if site_id is None:
                self.table.setRowCount(1)
                self.total_rows = 0
                self._update_pagination(1)
                return
            result = UserList().maintenance_page(
                site_id=site_id, include_inactive=self.include_inactive.isChecked(),
                user_type_id=self.type_filter.currentData(), department_id=self.department_filter.currentData(),
                sort_column=self.sort_column, descending=self.sort_order == Qt.SortOrder.DescendingOrder,
                page=self.current_page, page_size=self.page_size,
            )
            self.total_rows, self.current_page = result.total_rows, result.page
            self.table.setRowCount(1)
            self.table.setRowCount(len(result.records) + 1)
            for row, record in enumerate(result.records, 1):
                values = (record["DisplayName"], record["UserType"], record["DepartmentName"],
                          "Yes" if record["IsActive"] == 1 else "No",
                          "Yes" if record["IsAdmin"] == 1 else "No")
                for column, value in enumerate(values):
                    self.table.setItem(row, column, QTableWidgetItem(value or ""))
                self.table.item(row, 0).setData(Qt.ItemDataRole.UserRole, record["ID"])
            self._update_pagination(result.total_pages)
        except Exception:
            self.logger.exception("Unable to load users")
            self.table.setRowCount(1)
            self.summary_label.setText("Unable to load data")

    def _add_user(self):
        self._open_editor()

    def _edit_user(self, row, _column):
        item = self.table.item(row, 0) if row > 0 else None
        if item is not None:
            self._open_editor(item.data(Qt.ItemDataRole.UserRole))

    def _open_editor(self, user_id=None):
        try:
            dialog = UserEditorDialog(self.site_combo.currentData(), user_id, self)
        except Exception:
            self.logger.exception("Unable to open user form")
            QMessageBox.warning(self, self.windowTitle(), "Unable to open user form. Check the log for details.")
            return
        if dialog.exec() == QDialog.DialogCode.Accepted:
            if user_id is None:
                self.current_page = 1
            self.refresh_data()
