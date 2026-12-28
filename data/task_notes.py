"""Task-note data access."""

from data import schema
from data.base import ListableRepository, PaginatedList, _procedure


class TaskNotes(ListableRepository):
    table = schema.task_notes
    add_procedure = _procedure("spTASKNOTE_AddNew",
        "task_id task_note is_note_automated update_employee_number")


class TaskNoteList(PaginatedList):
    table = schema.task_notes
