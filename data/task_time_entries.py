"""Task-time-entry data access."""

from data import schema
from data.base import ListableRepository, PaginatedList, _procedure


class TaskTimeEntries(ListableRepository):
    table = schema.task_time_entries
    add_procedure = _procedure("spTASK_AddTimeToTask",
        "task_id assigned_to_id hours_to_add time_entry_date", returns_id=False)


class TaskTimeEntryList(PaginatedList):
    table = schema.task_time_entries
