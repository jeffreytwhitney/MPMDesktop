"""Programming-ticket data access; tickets are stored in tblProject."""

from data import schema
from data.base import PaginatedQuery, Repository, _procedure


class ProgrammingTickets(Repository):
    table = schema.programming_tickets
    add_procedure = _procedure("spPROJECT_AddNew",
        "site_id project_name project_description department_id primary_project_owner_id "
        "secondary_project_owner_id requires_models carbon_copy_email_list update_user_employee_id",
        output_id=True)
    update_procedure = _procedure("spPROJECT_Update",
        "project_id project_name project_description primary_project_owner_id "
        "secondary_project_owner_id requires_model update_user_employee_id", returns_id=False)


class ProgrammingTicketList(PaginatedQuery):
    table = schema.programming_tickets
