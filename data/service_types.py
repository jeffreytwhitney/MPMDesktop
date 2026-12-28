"""Service-ticket-type data access."""

from data import schema
from data.base import ListableRepository, PaginatedList, _procedure


class ServiceTypes(ListableRepository):
    table = schema.service_types
    add_procedure = _procedure("spSERVICETICKETTYPE_AddNew", "ticket_type")
    update_procedure = _procedure("spSERVICETICKETTYPE_Update",
        "ticket_type_id is_active ticket_type", returns_id=False)


class ServiceTypeList(PaginatedList):
    table = schema.service_types
