"""Programming-task data access."""

from data import schema
from typing import Any

from sqlalchemy import NVARCHAR, cast, func, select

from data.base import NameOption, Page, PaginatedQuery, Repository, _procedure
from data.service_tickets import _like_pattern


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
            return [row._asdict() for row in connection.execute(statement)]

    def summary(self, site_id: int) -> list[dict[str, Any]]:
        view = schema.task_summary
        statement = select(view).where(view.c.SiteID == site_id).order_by(view.c.TaskType)
        with self.engine.connect() as connection:
            return [row._asdict() for row in connection.execute(statement)]

    def submitters(self, site_id: int) -> list[NameOption]:
        view = schema.task_list
        statement = (select(view.c.InitiatorEmployeeID, view.c.InitiatorName).distinct()
                     .where(view.c.SiteID == site_id, view.c.InitiatorEmployeeID.is_not(None))
                     .order_by(view.c.InitiatorName, view.c.InitiatorEmployeeID))
        with self.engine.connect() as connection:
            return [NameOption(row[0], row[1]) for row in connection.execute(statement)]

    def filtered_page(self, *, site_id: int, page: int = 1, page_size: int = 25,
                      include_not_scheduled: bool = False, show_completed: bool = False,
                      exclude_waiting: bool = False, exclude_same_date: bool = False,
                      assignee_id: int | None = None, status_id: int | None = None,
                      task_type_id: int | None = None, department_id: int | None = None,
                      submitter_id: int | None = None, ticket_number: str = "",
                      ticket_name: str = "", part_number: str = "",
                      sort_column: int | None = None, descending: bool = False) -> Page:
        view, task = schema.task_list, self.table
        sort_columns = {
            3: view.c.ProjectTicketNumber, 4: view.c.ProjectName, 5: view.c.TaskName,
            6: view.c.CurrentlyRunning, 7: view.c.ManufacturingRev, 8: view.c.Operation,
            9: view.c.Status, 10: view.c.IsInSchedule, 11: view.c.TaskType,
            12: view.c.AssignedToName, 13: view.c.JobNumber, 14: task.c.DateStarted,
            15: view.c.DueDateSort, 16: view.c.ScheduledDueDateSort,
            17: view.c.ManualDueDate, 18: view.c.SumOfHours, 19: view.c.DepartmentName,
            20: view.c.InitiatorName, 21: view.c.CreatedTimestampSort,
        }
        if page < 1 or page_size < 1 or (sort_column is not None and sort_column not in sort_columns):
            raise ValueError("Invalid task pagination or sort column")
        conditions = [view.c.SiteID == site_id,
                      view.c.IsCompleteOrCancelled == (1 if show_completed else 0)]
        if not include_not_scheduled:
            conditions.append(view.c.StatusID != 7)
        if exclude_waiting:
            conditions.append(view.c.StatusID != 3)
        if exclude_same_date:
            conditions.append(view.c.DueDate != view.c.ScheduledDueDate)
        if assignee_id == -1:
            conditions.append(view.c.AssignedToID.is_(None))
        elif assignee_id is not None:
            conditions.append(view.c.AssignedToID == assignee_id)
        for column, value in ((view.c.StatusID, status_id), (view.c.TaskTypeID, task_type_id),
                              (view.c.DepartmentID, department_id), (view.c.InitiatorEmployeeID, submitter_id)):
            if value is not None:
                conditions.append(column == value)
        for column, value in ((cast(view.c.ProjectTicketNumber, NVARCHAR(255)), ticket_number),
                              (view.c.ProjectNameSearch, ticket_name), (view.c.TaskNameSearch, part_number)):
            if value.strip():
                conditions.append(column.collate("Latin1_General_100_CI_AS").like(
                    _like_pattern(value.strip()), escape="\\"))
        source = view.join(task, view.c.ID == task.c.ID)
        if sort_column is None:
            ordering = [view.c.CurrentlyRunning.desc(), view.c.DueDateSort.asc(), view.c.TaskName.asc()]
        else:
            sort = sort_columns[sort_column]
            ordering = [sort.desc() if descending else sort.asc()]
        ordering.append(view.c.ID.asc())
        with self.engine.connect() as connection:
            count = connection.execute(select(func.count()).select_from(source).where(*conditions)).scalar_one()
            total_pages = max(1, (count + page_size - 1) // page_size)
            page = min(page, total_pages)
            statement = (select(view, task.c.DueDate.label("DueDateValue"),
                                task.c.DateStarted.label("DateStartedValue"))
                         .select_from(source).where(*conditions).order_by(*ordering)
                         .offset((page - 1) * page_size).limit(page_size))
            records = [row._asdict() for row in connection.execute(statement)]
        return Page(records, count, page, total_pages)
