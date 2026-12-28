"""Task-status data access."""

from data import schema
from data.base import ListableRepository, ListQuery, NameOption


class TaskStatuses(ListableRepository):
    table = schema.task_statuses


class TaskStatusList(ListQuery):
    table = schema.task_statuses

    def get_all_task_statuses(self) -> list[NameOption]:
        return self._name_options(self.table.c.Status)
