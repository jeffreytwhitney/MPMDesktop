"""Programming-task data access."""

from data import schema
from typing import Any

from sqlalchemy import select

from data.base import PaginatedQuery, Repository, _procedure


class Tasks(Repository):
    table = schema.tasks
    add_procedure = _procedure("spTASK_AddNew",
        "project_id task_name drawing_number due_date scheduled_due_date task_type_id "
        "manufacturing_rev operation update_user_id")
    update_procedure = _procedure("spTASK_Update",
        "site_id task_id status_id task_name drawing_number due_date scheduled_due_date "
        "assigned_to_id manual_due_date manufacturing_rev operation employee_number", returns_id=False)


class TaskList(PaginatedQuery):
    table = schema.tasks

    def for_programming_ticket(self, programming_ticket_id: int) -> list[dict[str, Any]]:
        if programming_ticket_id < 1:
            raise ValueError("Programming ticket ID must be positive")
        statement = (select(self.table)
                     .where(self.table.c.ProjectID == programming_ticket_id)
                     .order_by(self.table.c.ID))
        with self.engine.connect() as connection:
            return [dict(row) for row in connection.execute(statement).mappings()]
