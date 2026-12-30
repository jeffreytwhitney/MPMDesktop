"""Task-note data access."""

from sqlalchemy import select

from data import schema
from data.base import ListableRepository, PaginatedList, _procedure


class TaskNotes(ListableRepository):
    table = schema.task_notes
    add_procedure = _procedure("spTASKNOTE_AddNew",
        "task_id task_note is_note_automated update_employee_number")

    def add_programming_note(self, task_id: int, note: str, employee_number: str) -> None:
        if not note.strip() or not employee_number.strip():
            raise ValueError("A note and an employee number are required.")
        with self.engine.begin() as connection:
            if connection.execute(select(schema.tasks.c.ID).where(schema.tasks.c.ID == task_id)).first() is None:
                raise ValueError("The task no longer exists.")
            connection.execute(self.table.insert().values(
                TaskID=task_id, TaskNote=note.strip(), IsNoteAutomated=0, UpdateUserID=employee_number.strip(),
            ))


class TaskNoteList(PaginatedList):
    table = schema.task_notes
