"""Dialogs opened from the programming-task list."""

import logging

from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QMessageBox, QPlainTextEdit, QVBoxLayout

from data.task_notes import TaskNotes
from data.users import get_current_user


class ProgrammingPlaceholderDialog(QDialog):
    def __init__(self, title: str, record_id: int, parent=None):
        super().__init__(parent)
        self.record_id = record_id
        self.setWindowTitle(title)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("This form has not been implemented yet."))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class EditProgrammingTicketDialog(ProgrammingPlaceholderDialog):
    def __init__(self, ticket_id: int, parent=None):
        super().__init__("Edit Programming Ticket", ticket_id, parent)
        self.resize(1800, 1000)


class EditProgrammingTaskDialog(ProgrammingPlaceholderDialog):
    def __init__(self, task_id: int, parent=None):
        super().__init__("Edit Programming Task", task_id, parent)


class AddProgrammingTimeDialog(ProgrammingPlaceholderDialog):
    def __init__(self, task_id: int, parent=None):
        super().__init__("Add Programming Time", task_id, parent)


class AddProgrammingNoteDialog(QDialog):
    def __init__(self, task_id: int, parent=None):
        super().__init__(parent)
        self.task_id = task_id
        self.logger = logging.getLogger("MPMDesktop.ProgrammingNote")
        self.setWindowTitle("Add Programming Note")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Note*:"))
        self.note = QPlainTextEdit()
        self.note.setMinimumSize(440, 150)
        layout.addWidget(self.note)
        buttons = QDialogButtonBox()
        buttons.addButton(QDialogButtonBox.StandardButton.Save)
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _save(self):
        note = self.note.toPlainText().strip()
        if not note:
            QMessageBox.warning(self, self.windowTitle(), "A note is required.")
            return
        try:
            user = get_current_user()
            if user is None or user.is_active != 1 or not user.employee_number or not user.employee_number.strip():
                raise ValueError("An active current user with an employee number is required.")
            TaskNotes().add_programming_note(self.task_id, note, user.employee_number)
        except ValueError as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))
            return
        except Exception:
            self.logger.exception("Unable to save programming note")
            QMessageBox.warning(self, self.windowTitle(), "Unable to save note. Check the log for details.")
            return
        self.accept()
