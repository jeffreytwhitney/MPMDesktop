"""Modal form for editing an existing service ticket."""

import logging
from datetime import date, datetime
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QStandardItemModel
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QToolButton,
    QVBoxLayout, QWidget,
)

from data.base import NameOption
from data.metrology_equipment import MetrologyProbeList
from data.service_statuses import ServiceStatusList
from data.service_ticket_notes import ServiceTicketNotes
from data.service_tickets import ServiceTickets
from data.users import UserList, UserTypeId, get_current_user
from lib.ticket_notifications import send_probe_reorder_email, send_service_ticket_email


def _status_key(value: str | None) -> str:
    return (value or "").strip().casefold()


def _is_closed(status: str | None) -> bool:
    return _status_key(status) in {"complete", "completed", "closed", "cancelled", "canceled"}


class TicketTextDialog(QDialog):
    def __init__(self, title: str, label: str, *, required: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.required = required
        self.setWindowTitle(title)
        self.setModal(True)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(label))
        self.note = QPlainTextEdit()
        self.note.setMinimumSize(440, 150)
        self.note.setPlaceholderText(f"{label.rstrip(':')}...")
        layout.addWidget(self.note)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save,
        )
        self.buttons.accepted.connect(self._accept_if_valid)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def _accept_if_valid(self) -> None:
        if self.required and not self.note.toPlainText().strip():
            QMessageBox.warning(self, self.windowTitle(), "A reason is required.")
            return
        self.accept()


class ProbeCompletionDialog(TicketTextDialog):
    """Completion note plus the probes replaced, for CMM and Contracer Down tickets."""

    def __init__(self, probes: list[NameOption], broken_probe_id: int | None,
                 parent: QWidget | None = None) -> None:
        super().__init__("Add Completion Note", "Note:", required=False, parent=parent)
        self.probes = probes
        self.probe_rows: list[tuple[QComboBox, QSpinBox]] = []

        section = QWidget()
        section_layout = QHBoxLayout(section)
        section_layout.setContentsMargins(0, 0, 0, 0)
        section_layout.addWidget(QLabel("Broken Probes:"), alignment=Qt.AlignmentFlag.AlignTop)
        rows = QVBoxLayout()
        section_layout.addLayout(rows, 1)
        self.probe_grid = QGridLayout()
        self.probe_grid.addWidget(QLabel("Probe"), 0, 0)
        self.probe_grid.addWidget(QLabel("Number Replaced"), 0, 1)
        self.probe_grid.setColumnStretch(0, 1)
        rows.addLayout(self.probe_grid)
        self.add_probe_link = QLabel('<a href="#add">Add Probe</a>')
        self.add_probe_link.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse
                                                    | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        self.add_probe_link.linkActivated.connect(lambda _: self.add_probe_row())
        rows.addWidget(self.add_probe_link, alignment=Qt.AlignmentFlag.AlignRight)
        self.layout().insertWidget(0, section)
        self.add_probe_row(broken_probe_id)

    def add_probe_row(self, probe_id: int | None = None) -> None:
        combo = QComboBox()
        combo.addItem("", None)
        for probe in self.probes:
            combo.addItem(probe.name or "", probe.id)
        combo.setCurrentIndex(max(0, combo.findData(probe_id)))
        quantity = QSpinBox()
        quantity.setRange(0, 999)
        quantity.setValue(1)
        quantity.setButtonSymbols(QSpinBox.ButtonSymbols.PlusMinus)
        row = self.probe_grid.rowCount()
        self.probe_grid.addWidget(combo, row, 0)
        self.probe_grid.addWidget(quantity, row, 1)
        self.probe_rows.append((combo, quantity))

    def broken_probes(self) -> list[tuple[int, int]]:
        """Probe IDs and counts, skipping blank and zero rows and combining repeats."""
        totals: dict[int, int] = {}
        for combo, quantity in self.probe_rows:
            probe_id = combo.currentData()
            if probe_id is not None and quantity.value():
                totals[probe_id] = totals.get(probe_id, 0) + quantity.value()
        return list(totals.items())


class EditServiceTicketDialog(QDialog):
    def __init__(self, ticket_id: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.logger = logging.getLogger("MPMDesktop.EditServiceTicket")
        self.ticket_id = ticket_id
        self.current_user = get_current_user()
        if (self.current_user is None or self.current_user.is_active != 1
                or not self.current_user.employee_number
                or not self.current_user.employee_number.strip()):
            raise ValueError("An active current user with an employee number is required to edit tickets.")
        self.is_metrology_user = self.current_user.user_type_id in (
            int(UserTypeId.METROLOGY_PROGRAMMER),
            int(UserTypeId.METROLOGY_CALIBRATION_TECHNICIAN),
        )
        self.ticket = ServiceTickets().get_edit_record(ticket_id)
        if self.ticket is None:
            raise ValueError(f"Service ticket {ticket_id} does not exist.")

        status_name = self.ticket.get("ServiceStatus")
        self.is_closed = _is_closed(status_name)
        self.setWindowTitle(f"Edit Service Ticket {self.ticket.get('TicketNumber') or ''}".strip())
        self.setModal(True)
        self.setMinimumWidth(760)
        layout = QVBoxLayout(self)

        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        layout.addLayout(form)
        self.ticket_number = self._readonly(self.ticket.get("TicketNumber"))
        self.department = self._readonly(self.ticket.get("DepartmentName"))
        self.contact = self._readonly(
            self.ticket.get("InitiatorFullName") or self.ticket.get("InitiatorDisplayName"),
        )
        self.cc_list = self._readonly(self.ticket.get("CarbonCopyEmailList"))
        self.due_date = self._readonly(self._format_date(self.ticket.get("DueDate")))
        self.ticket_type = self._readonly(self.ticket.get("ServiceType"))
        form.addRow("Ticket Number:", self.ticket_number)
        form.addRow("Department:", self.department)
        form.addRow("Contact Name:", self.contact)
        form.addRow("Carbon Copy Email List:", self.cc_list)
        form.addRow("Due Date:", self.due_date)
        form.addRow("Ticket Type:", self.ticket_type)

        ticket_type = _status_key(self.ticket.get("ServiceType"))
        if ticket_type in {"cmm down", "contracer down"}:
            machine_label = "Contracer:" if ticket_type == "contracer down" else "Machine Name:"
            probe_label = "Broken Tip:" if ticket_type == "contracer down" else "Broken Probe:"
            form.addRow(machine_label, self._readonly(self.ticket.get("MetrologyMachineName")))
            form.addRow(probe_label, self._readonly(self.ticket.get("ProbeName")))
        if ticket_type == "cmm down":
            form.addRow("Part Number:", self._readonly(self.ticket.get("CMMDownPartNumber")))
            form.addRow("Operator:", self._readonly(self.ticket.get("CMMDownOperatorName")))
            form.addRow("Operator Employee Number:", self._readonly(self.ticket.get("CMMDownOperatorID")))

        self.subject = QLineEdit(str(self.ticket.get("TicketName") or ""))
        self.subject.setMaxLength(500)
        self.details = QPlainTextEdit(str(self.ticket.get("TicketDetails") or ""))
        self.details.setMaximumHeight(120)
        form.addRow("Ticket Subject:", self.subject)
        form.addRow("Ticket Details:", self.details)

        self.status_combo = QComboBox()
        self.status_combo.setModel(QStandardItemModel(self.status_combo))
        statuses = ServiceStatusList().get_active_service_statuses()
        current_status_id = self.ticket.get("StatusID")
        current_status_key = _status_key(status_name)
        status_options = list(statuses)
        if not any(option.id == current_status_id for option in status_options):
            status_options.append(NameOption(current_status_id, status_name))
        for option in status_options:
            if (current_status_key in {"work in progress", "waiting"}
                    and _status_key(option.name) == "awaiting dispatch"):
                continue
            self.status_combo.addItem(option.name or "", option.id)
        selected_status = self.status_combo.findData(current_status_id)
        if selected_status >= 0:
            self.status_combo.setCurrentIndex(selected_status)

        self.assignee_combo = QComboBox()
        assignees = UserList().get_active_metrology_users()
        assigned_id = self.ticket.get("AssignedToID")
        if assigned_id is None:
            self.assignee_combo.addItem("", None)
        if not any(option.id == assigned_id for option in assignees) and assigned_id is not None:
            assignees.append(NameOption(assigned_id, self.ticket.get("AssignedToName")))
        for option in assignees:
            self.assignee_combo.addItem(option.name or "", option.id)
        selected_assignee = self.assignee_combo.findData(assigned_id)
        if selected_assignee >= 0:
            self.assignee_combo.setCurrentIndex(selected_assignee)

        form.addRow("Status:", self.status_combo)
        form.addRow("Assignee:", self.assignee_combo)

        self.add_note_button = QPushButton("Add Note")
        self.add_note_button.clicked.connect(self._add_note)
        layout.addWidget(self.add_note_button, alignment=Qt.AlignmentFlag.AlignLeft)

        self.note_history = self._history_table(
            [("Author", 130), ("Create Date", 140), ("Note", 440)],
        )
        self._fill_note_history()
        layout.addWidget(self._collapsible_section("Note History", self.note_history))

        self.ticket_history = self._history_table(
            [("Field Name", 120), ("From", 140), ("To", 140), ("On", 140), ("By", 130)],
        )
        self._fill_ticket_history()
        layout.addWidget(self._collapsible_section("Ticket History", self.ticket_history))
        # Any extra height from manual resizing goes here rather than between fields.
        layout.addStretch()

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save,
        )
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        if not self.is_metrology_user:
            self.status_combo.setEnabled(False)
            self.assignee_combo.setEnabled(False)
        if self.is_closed:
            self.subject.setReadOnly(True)
            self.details.setReadOnly(True)
            self.status_combo.setEnabled(False)
            self.assignee_combo.setEnabled(False)
            self.add_note_button.setEnabled(False)
            self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(False)

        self.resize(self.minimumWidth(), layout.sizeHint().height())

    @staticmethod
    def _readonly(value: Any) -> QLineEdit:
        field = QLineEdit("" if value is None else str(value))
        field.setReadOnly(True)
        return field

    @staticmethod
    def _format_date(value: Any) -> str:
        if isinstance(value, (date, datetime)):
            return value.strftime("%m/%d/%Y")
        return "" if value is None else str(value)

    @staticmethod
    def _format_datetime(value: Any) -> str:
        if isinstance(value, (date, datetime)):
            return value.strftime("%m/%d/%Y %I:%M %p")
        return "" if value is None else str(value)

    @staticmethod
    def _history_table(columns: list[tuple[str, int]]) -> QTableWidget:
        table = QTableWidget(0, len(columns))
        table.setHorizontalHeaderLabels([header for header, _ in columns])
        for column, (_, width) in enumerate(columns):
            table.setColumnWidth(column, width)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setAlternatingRowColors(True)
        table.setWordWrap(True)
        table.setFixedHeight(180)
        table.setVerticalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(True)
        return table

    def _collapsible_section(self, title: str, table: QTableWidget) -> QWidget:
        section = QWidget()
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        toggle = QToolButton()
        toggle.setText(title)
        toggle.setCheckable(True)
        toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toggle.setArrowType(Qt.ArrowType.RightArrow)
        toggle.toggled.connect(
            lambda expanded: self._set_section_expanded(toggle, table, expanded),
        )
        layout.addWidget(toggle)
        layout.addWidget(table)
        table.hide()
        return section

    def _set_section_expanded(self, toggle: QToolButton, table: QTableWidget, expanded: bool) -> None:
        toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        section_layout = table.parentWidget().layout()
        delta = table.minimumHeight() + section_layout.spacing()
        height = self.height() + (delta if expanded else -delta)
        table.setVisible(expanded)
        # Update the minimum size now, or it would block the dialog from shrinking.
        section_layout.activate()
        self.layout().activate()
        self.resize(self.width(), height)
        screen = self.screen()
        if expanded and self.isVisible() and screen is not None:
            overflow = self.frameGeometry().bottom() - screen.availableGeometry().bottom()
            if overflow > 0:
                self.move(self.x(), max(screen.availableGeometry().top(), self.y() - overflow))

    def _fill_note_history(self) -> None:
        notes = ServiceTickets().get_notes(self.ticket_id)
        self.note_history.setRowCount(len(notes))
        for row, note in enumerate(notes):
            author = note.get("Author") or note.get("AuthorDisplayName") or ""
            values = (
                author,
                self._format_datetime(note.get("CreatedTimestamp")),
                note.get("TaskNote") or "",
            )
            for column, value in enumerate(values):
                self.note_history.setItem(row, column, QTableWidgetItem(str(value)))
        self.note_history.resizeRowsToContents()

    def _fill_ticket_history(self) -> None:
        history = ServiceTickets().get_history(self.ticket_id)
        self.ticket_history.setRowCount(len(history))
        for row, item in enumerate(history):
            values = (
                item.get("FieldName") or "",
                item.get("ValueFrom") or "",
                item.get("ValueTo") or "",
                self._format_datetime(item.get("CreatedDateStamp")),
                item.get("UpdateByName") or "",
            )
            for column, value in enumerate(values):
                self.ticket_history.setItem(row, column, QTableWidgetItem(str(value)))
        self.ticket_history.resizeRowsToContents()

    def _add_note(self) -> None:
        if self.is_closed:
            return
        dialog = TicketTextDialog("Add Service Ticket Note", "Note:", required=True, parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.add_note_button.setEnabled(False)
        try:
            note_id = ServiceTicketNotes().add(
                ticket_id=self.ticket_id,
                task_note=dialog.note.toPlainText().strip(),
                update_employee_number=self.current_user.employee_number,
            )
        except Exception:
            self.logger.exception("Unable to add a note to service ticket %s", self.ticket_id)
            QMessageBox.warning(
                self, "Add Service Ticket Note", "Unable to save the note. Check the log for details.",
            )
        else:
            # A failed reload must not look like a failed save, or the note gets added twice.
            try:
                self._fill_note_history()
                self.note_history.scrollToTop()
            except Exception:
                self.logger.exception("Unable to reload notes for service ticket %s", self.ticket_id)
                QMessageBox.warning(
                    self, "Add Service Ticket Note", "The note was saved, but the history could not be reloaded.",
                )
            self._notify(
                "ADD_SERVICE_NOTE",
                f"Ticket {self.ticket.get('TicketNumber')} Updated. (New Note)",
                "The note was saved, but the email notification could not be confirmed. "
                "Do not add the note again. Check the log for details.",
                note_id=note_id,
            )
        finally:
            self.add_note_button.setEnabled(not self.is_closed)

    def _save(self) -> None:
        if self.is_closed:
            return
        subject = self.subject.text().strip()
        details = self.details.toPlainText().strip()
        if not subject:
            QMessageBox.warning(self, "Edit Service Ticket", "Ticket Subject is required.")
            return
        if len(details) > 2000:
            QMessageBox.warning(self, "Edit Service Ticket", "Ticket Details must be 2,000 characters or fewer.")
            return

        status_id = self.status_combo.currentData()
        status_name = self.status_combo.currentText().strip()
        assignee_id = self.assignee_combo.currentData()
        if not self.is_metrology_user and (
                status_id != self.ticket.get("StatusID")
                or assignee_id != self.ticket.get("AssignedToID")):
            QMessageBox.warning(
                self, "Edit Service Ticket", "Only metrology users can change status or assignee.",
            )
            return
        if _status_key(status_name) != "awaiting dispatch" and assignee_id is None:
            if status_id != self.ticket.get("StatusID"):
                QMessageBox.warning(self, "Edit Service Ticket", "An assignee is required for this status.")
                return
        if self.ticket.get("AssignedToID") is not None and assignee_id is None:
            QMessageBox.warning(self, "Edit Service Ticket", "An assigned ticket cannot be unassigned.")
            return
        original_status = _status_key(self.ticket.get("ServiceStatus"))
        if (original_status in {"work in progress", "waiting"}
                and _status_key(status_name) == "awaiting dispatch"):
            QMessageBox.warning(
                self, "Edit Service Ticket",
                "A ticket in Work In Progress or Waiting cannot return to Awaiting Dispatch.",
            )
            return

        status_note = None
        broken_probes: list[tuple[int, int]] = []
        if _is_closed(status_name) and _status_key(status_name) != original_status:
            is_cancellation = _status_key(status_name) in {"cancelled", "canceled"}
            uses_probes = (not is_cancellation
                           and _status_key(self.ticket.get("ServiceType")) in {"cmm down", "contracer down"})
            if uses_probes:
                try:
                    prompt = self._probe_completion_dialog()
                except Exception:
                    self.logger.exception("Unable to load probes for service ticket %s", self.ticket_id)
                    QMessageBox.warning(
                        self, "Edit Service Ticket", "Unable to load probes. Check the log for details.",
                    )
                    return
            else:
                prompt = TicketTextDialog(
                    "Add Cancellation Reason" if is_cancellation else "Add Completion Note",
                    "Reason:" if is_cancellation else "Note:",
                    required=is_cancellation,
                    parent=self,
                )
            if prompt.exec() != QDialog.DialogCode.Accepted:
                return
            status_note = prompt.note.toPlainText().strip() or None
            if uses_probes:
                broken_probes = prompt.broken_probes()

        self.buttons.setEnabled(False)
        try:
            ServiceTickets().update(
                TicketID=self.ticket_id,
                TicketName=subject,
                TicketDetails=details or None,
                AssigneeID=assignee_id,
                StatusID=status_id,
                DueDate=self.ticket["DueDate"],
                UpdatedBy=self.current_user.employee_number,
                StatusNote=status_note,
                BrokenProbes=broken_probes,
            )
        except Exception:
            self.logger.exception("Unable to update service ticket %s", self.ticket_id)
            QMessageBox.warning(
                self, "Edit Service Ticket", "Unable to save the ticket. Check the log for details.",
            )
            self.buttons.setEnabled(True)
            return
        if broken_probes:
            try:
                send_probe_reorder_email(self.ticket["SiteID"], [probe_id for probe_id, _ in broken_probes])
            except Exception:
                self.logger.exception("Probe re-order email failed for service ticket %s", self.ticket_id)
                QMessageBox.warning(
                    self, "Probe Re-order Email",
                    "The ticket was saved, but the probe re-order email could not be confirmed. "
                    "Check the probe stock and the log.",
                )
        status_changed = status_id != self.ticket.get("StatusID")
        original_details = str(self.ticket.get("TicketDetails") or "").replace("\r\n", "\n").strip()
        if (status_changed
                or subject != str(self.ticket.get("TicketName") or "").strip()
                or details != original_details
                or assignee_id != self.ticket.get("AssignedToID")):
            self._notify(
                "UPDATE_SERVICE_TICKET",
                self._update_subject(status_name if status_changed else None),
                "The ticket was saved, but the email notification could not be confirmed. "
                "Check the log for details.",
            )
        self.accept()

    def _probe_completion_dialog(self) -> ProbeCompletionDialog:
        probes = MetrologyProbeList().get_active_for_service_type(
            self.ticket["SiteID"], self.ticket["TicketTypeID"],
        )
        broken_id = self.ticket.get("CMMDownBrokenProbeID")
        # The ticket's probe may since have been deactivated or unmapped.
        if broken_id and not any(probe.id == broken_id for probe in probes):
            probes.append(NameOption(broken_id, self.ticket.get("ProbeName")))
        return ProbeCompletionDialog(probes, broken_id, parent=self)

    def _update_subject(self, new_status: str | None) -> str:
        key = _status_key(new_status)
        if key in {"cancelled", "canceled"}:
            action = "has been cancelled"
        elif key in {"complete", "completed", "closed"}:
            action = "has been completed"
        elif key == "waiting":
            action = "has been set to 'Waiting'"
        else:
            action = "has been updated"
        return f"Ticket '{self.ticket.get('TicketNumber')}' {action}."

    def _notify(self, event: str, subject: str, failure_message: str, **parameters: Any) -> None:
        try:
            send_service_ticket_email(event, self.ticket, subject=subject, **parameters)
        except Exception:
            self.logger.exception("Email %s failed for service ticket %s", event, self.ticket_id)
            QMessageBox.warning(self, "Service Ticket Email", failure_message)
