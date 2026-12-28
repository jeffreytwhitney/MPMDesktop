"""Task-type data access."""

from data import schema
from data.base import ListableRepository, NameOption, PaginatedList, _procedure


class TaskTypes(ListableRepository):
    table = schema.task_types
    add_procedure = _procedure("spTASKTYPE_AddNew",
        "task_type task_type_group_id requires_job_number requires_models update_employee_number")
    update_procedure = _procedure("spTASKTYPE_Update",
        "task_type_id is_active task_type task_type_group_id requires_job_number requires_models "
        "update_employee_number", returns_id=False)


class TaskTypeList(PaginatedList):
    table = schema.task_types

    def get_all_task_types(self) -> list[NameOption]:
        return self._name_options(self.table.c.TaskType)

    def get_active_task_types(self) -> list[NameOption]:
        return self._name_options(self.table.c.TaskType, self.table.c.IsActive == 1)
