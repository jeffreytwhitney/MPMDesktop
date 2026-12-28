"""Service-ticket-note data access."""

from data import schema
from data.base import ListableRepository, PaginatedList, _procedure


class ServiceTicketNotes(ListableRepository):
    table = schema.service_notes
    add_procedure = _procedure("spSERVICETICKET_AddNote",
        "ticket_id task_note update_employee_number", output_id=True)


class ServiceTicketNoteList(PaginatedList):
    table = schema.service_notes
