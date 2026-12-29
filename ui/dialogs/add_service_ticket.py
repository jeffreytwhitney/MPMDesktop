"""Modal form for creating a service ticket."""

import logging

from PyQt6.QtCore import QDate, Qt
from PyQt6.QtWidgets import (
    QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from data.base import NameOption
from data.departments import DepartmentList
from data.metrology_equipment import MetrologyMachineList, MetrologyProbeList
from data.service_tickets import ServiceTickets
from data.service_types import ServiceTypeList
from data.sites import Sites
from data.users import UserList, get_current_user
from lib.email_sender import EmailService
from lib.utilities import get_site_id


class AddServiceTicketDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.logger = logging.getLogger("MPMDesktop.AddServiceTicket")
        self.site_id = get_site_id()
        self.ticket_id: int | None = None
        self._equipment_ready = True
        self.current_user = get_current_user()
        if (self.current_user is None or self.current_user.is_active != 1
                or not self.current_user.employee_number
                or not self.current_user.employee_number.strip()):
            raise ValueError("An active current user with an employee number is required to add tickets.")

        self.setWindowTitle("Add Service Ticket")
        self.setModal(True)
        self.setMinimumWidth(620)
        layout = QVBoxLayout(self)
        self.form = QFormLayout()
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        layout.addLayout(self.form)

        self.department_combo = QComboBox()
        self.contact_combo = QComboBox()
        self.due_date = QDateEdit(QDate.currentDate())
        self.due_date.setCalendarPopup(True)
        self.due_date.setDisplayFormat("yyyy-MM-dd")
        self.ticket_type_combo = QComboBox()
        self.machine_combo = QComboBox()
        self.broken_probe_combo = QComboBox()
        self.machine_label = QLabel("CMM:")
        self.broken_probe_label = QLabel("Broken Probe:")
        self.part_number = QLineEdit()
        self.part_number.setMaxLength(255)
        self.operator_name = QLineEdit()
        self.operator_name.setMaxLength(255)
        self.operator_employee_number = QLineEdit()
        self.operator_employee_number.setMaxLength(10)
        self.subject = QLineEdit()
        self.subject.setMaxLength(500)
        self.details = QPlainTextEdit()
        self.details.setPlaceholderText("Ticket Details...")
        self.details.setMinimumHeight(130)
        self.form.addRow("Department:", self.department_combo)
        self.form.addRow("Contact Name:", self.contact_combo)
        self.form.addRow("Due Date:", self.due_date)
        self.form.addRow("Ticket Type:", self.ticket_type_combo)
        self.form.addRow(self.machine_label, self.machine_combo)
        self.form.addRow(self.broken_probe_label, self.broken_probe_combo)
        self.form.addRow("Part Number:", self.part_number)
        self.form.addRow("Operator:", self.operator_name)
        self.form.addRow("Operator Employee Number:", self.operator_employee_number)
        self.form.addRow("Ticket Subject:", self.subject)
        self.form.addRow("Ticket Details:", self.details)

        self._cc_users = {user.id: user for user in UserList().get_active_email_users()}
        self.cc_combos: list[QComboBox] = []
        cc_fields = QWidget()
        cc_layout = QVBoxLayout(cc_fields)
        cc_layout.setContentsMargins(0, 0, 0, 0)
        cc_rows = QWidget()
        self.cc_rows_layout = QVBoxLayout(cc_rows)
        self.cc_rows_layout.setContentsMargins(4, 4, 4, 4)
        self.cc_rows_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        cc_scroll = QScrollArea()
        cc_scroll.setWidgetResizable(True)
        cc_scroll.setMinimumHeight(70)
        cc_scroll.setMaximumHeight(140)
        cc_scroll.setWidget(cc_rows)
        cc_layout.addWidget(cc_scroll)
        self.add_cc_button = QPushButton("Add Person")
        self.add_cc_button.clicked.connect(self._add_cc_row)
        cc_layout.addWidget(self.add_cc_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.form.addRow("Carbon Copy List:", cc_fields)
        self._add_cc_row()

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save,
        )
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self._populate(self.department_combo, DepartmentList().get_departments_for_site(self.site_id))
        self._populate(self.contact_combo, UserList().get_active_users_for_site(self.site_id))
        self._populate(self.ticket_type_combo, ServiceTypeList().get_active_service_types())
        for combo, value in (
            (self.department_combo, self.current_user.department_id),
            (self.contact_combo, self.current_user.id),
        ):
            index = combo.findData(value)
            if index >= 0:
                combo.setCurrentIndex(index)
        self.ticket_type_combo.currentIndexChanged.connect(self._ticket_type_changed)
        self._ticket_type_changed()

    @staticmethod
    def _populate(combo: QComboBox, options: list[NameOption]) -> None:
        combo.clear()
        combo.addItem("", None)
        for option in options:
            combo.addItem(option.name or "", option.id)

    def _add_cc_row(self) -> None:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        combo = QComboBox()
        combo.addItem("", None)
        for user in self._cc_users.values():
            combo.addItem(user.name or user.email_address or str(user.id), user.id)
            combo.setItemData(
                combo.count() - 1, user.email_address or "No email address", Qt.ItemDataRole.ToolTipRole,
            )
        remove = QPushButton("Remove")
        remove.clicked.connect(lambda: self._remove_cc_row(row, combo))
        layout.addWidget(combo, 1)
        layout.addWidget(remove)
        self.cc_combos.append(combo)
        self.cc_rows_layout.addWidget(row)

    def _remove_cc_row(self, row: QWidget, combo: QComboBox) -> None:
        if len(self.cc_combos) == 1:
            combo.setCurrentIndex(0)
            return
        self.cc_combos.remove(combo)
        self.cc_rows_layout.removeWidget(row)
        row.deleteLater()

    def _cc_addresses(self) -> list[str]:
        addresses: list[str] = []
        seen: set[str] = set()
        for combo in self.cc_combos:
            user_id = combo.currentData()
            if user_id is None:
                continue
            user = self._cc_users[user_id]
            address = (user.email_address or "").strip()
            if not address:
                raise ValueError(f"{user.name or user.id} does not have an email address.")
            if address.casefold() not in seen:
                seen.add(address.casefold())
                addresses.append(address)
        return addresses

    def _ticket_type_changed(self) -> None:
        ticket_type = self.ticket_type_combo.currentText().strip().casefold()
        cmm = ticket_type == "cmm down"
        contracer = ticket_type == "contracer down"
        self.machine_label.setText("Contracer:" if contracer else "CMM:")
        self.broken_probe_label.setText("Broken Tip:" if contracer else "Broken Probe:")
        for field in (self.machine_combo, self.broken_probe_combo):
            self.form.setRowVisible(field, cmm or contracer)
            field.clear()
            field.addItem("", None)
        for field in (self.part_number, self.operator_name, self.operator_employee_number):
            self.form.setRowVisible(field, cmm)
        self._equipment_ready = True
        if cmm or contracer:
            try:
                type_id = self.ticket_type_combo.currentData()
                machines = MetrologyMachineList().get_active_for_service_type(self.site_id, type_id)
                probes = MetrologyProbeList().get_active_for_service_type(self.site_id, type_id)
                self._populate(self.machine_combo, machines)
                self._populate(self.broken_probe_combo, probes)
            except Exception:
                self._equipment_ready = False
                self.logger.exception("Unable to load service-ticket equipment")
                QMessageBox.warning(
                    self, "Add Service Ticket",
                    "Unable to load equipment. Select the ticket type again to retry. Check the log for details.",
                )
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(self._equipment_ready)

    def _save(self) -> None:
        if self.ticket_id is not None:
            return
        if not self._equipment_ready:
            QMessageBox.warning(self, "Add Service Ticket", "Equipment must load before saving.")
            return
        due_date = self.due_date.date().toPyDate() if self.due_date.hasAcceptableInput() else None
        required = [
            (self.department_combo.currentData(), "Department"),
            (self.contact_combo.currentData(), "Contact Name"),
            (due_date, "Due Date"),
            (self.ticket_type_combo.currentData(), "Ticket Type"),
            (self.subject.text().strip(), "Ticket Subject"),
        ]
        ticket_type = self.ticket_type_combo.currentText().strip().casefold()
        cmm = ticket_type == "cmm down"
        equipment = cmm or ticket_type == "contracer down"
        if equipment:
            required.append((self.machine_combo.currentData(), "CMM" if cmm else "Contracer"))
        if cmm:
            required.extend([
                (self.part_number.text().strip(), "Part Number"),
                (self.operator_name.text().strip(), "Operator"),
                (self.operator_employee_number.text().strip(), "Operator Employee Number"),
            ])
        missing = [name for value, name in required if value is None or value == ""]
        if missing:
            QMessageBox.warning(self, "Add Service Ticket", "Required fields: " + ", ".join(missing))
            return
        details = self.details.toPlainText().strip()
        if len(details) > 2000:
            QMessageBox.warning(self, "Add Service Ticket", "Ticket Details must be 2,000 characters or fewer.")
            return
        try:
            cc_addresses = self._cc_addresses()
        except ValueError as error:
            QMessageBox.warning(self, "Add Service Ticket", str(error))
            return
        cc_list = ";".join(cc_addresses)
        if len(cc_list) > 2000:
            QMessageBox.warning(self, "Add Service Ticket", "Carbon Copy List must be 2,000 characters or fewer.")
            return
        self.buttons.setEnabled(False)
        try:
            tickets = ServiceTickets()
            ticket_id = tickets.add(
                SiteID=self.site_id,
                TicketName=self.subject.text().strip(),
                TicketDetails=details or None,
                InitiatorID=self.contact_combo.currentData(),
                DepartmentID=self.department_combo.currentData(),
                TicketTypeID=self.ticket_type_combo.currentData(),
                CMMDownID=self.machine_combo.currentData() if equipment else None,
                CMMDownPartNumber=self.part_number.text().strip() if cmm else None,
                CMMDownOperatorID=self.operator_employee_number.text().strip() if cmm else None,
                CMMDownOperatorName=self.operator_name.text().strip() if cmm else None,
                CMMDownBrokeProbeID=self.broken_probe_combo.currentData() if equipment else None,
                DueDate=due_date,
                UpdatedBy=self.current_user.employee_number,
                CarbonCopyEmailList=cc_list or None,
            )
            if ticket_id is None or ticket_id <= 0:
                raise ValueError("The database did not return a valid new ticket ID.")
        except Exception:
            self.buttons.setEnabled(True)
            self.logger.exception("Unable to add service ticket")
            QMessageBox.warning(self, "Add Service Ticket", "Unable to save the ticket. Check the log for details.")
            return
        self.ticket_id = ticket_id
        try:
            ticket = tickets.get(ticket_id)
            if ticket is None:
                raise ValueError("The saved service ticket could not be retrieved.")
            ticket_number = ticket.get("TicketNumber")
            ticket_subject = ticket.get("TicketName")
            if not isinstance(ticket_number, str) or not ticket_number.strip():
                raise ValueError("The saved service ticket does not have a ticket number.")
            if not isinstance(ticket_subject, str) or not ticket_subject.strip():
                raise ValueError("The saved service ticket does not have a subject.")
            metrology_email = Sites().get_metrology_email_by_site_id(self.site_id)
            EmailService().send(
                "NEW_SERVICE_TICKET",
                ticket_id=ticket_id,
                to=[metrology_email],
                cc=cc_addresses,
                subject=f"New Service Ticket {ticket_number}: '{ticket_subject}'",
            )
        except Exception:
            self.logger.exception("Ticket %s was saved, but its email notification failed", ticket_id)
            QMessageBox.warning(
                self, "Add Service Ticket",
                f"Ticket {ticket_id} was saved, but the email notification could not be confirmed. "
                "Do not create the ticket again. Check the log for details.",
            )
        finally:
            self.buttons.setEnabled(True)
        self.accept()
