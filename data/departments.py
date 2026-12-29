"""Department data access."""

from data import schema
from data.base import ListableRepository, NameOption, PaginatedList, _procedure


class Departments(ListableRepository):
    table = schema.departments
    add_procedure = _procedure("spDEPARTMENT_AddNew",
        "site_id departmentName parentID qeEmail me_Email cellLeadEmail updateEmployeeNumber",
        output_id=True)
    update_procedure = _procedure("spDEPARTMENT_Update",
        "ID departmentName parentID qeEmail me_Email cellLeadEmail updateEmployeeNumber", returns_id=False)


class DepartmentList(PaginatedList):
    table = schema.departments

    def get_all_departments(self) -> list[NameOption]:
        return self._name_options(self.table.c.DepartmentName)

    def get_departments_for_site(self, site_id: int) -> list[NameOption]:
        return self._name_options(self.table.c.DepartmentName, self.table.c.SiteID == site_id)
