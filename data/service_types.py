"""Service-ticket-type data access."""

from sqlalchemy import select

from data import schema
from data.base import ListableRepository, NameOption, PaginatedList, _procedure


class ServiceTypes(ListableRepository):
    table = schema.service_types
    add_procedure = _procedure("spSERVICETICKETTYPE_AddNew", "ticket_type")
    update_procedure = _procedure("spSERVICETICKETTYPE_Update",
        "ticket_type_id is_active ticket_type", returns_id=False)


class ServiceTypeList(PaginatedList):
    table = schema.service_types

    def get_active_service_types(self) -> list[NameOption]:
        types = schema.active_service_types
        statement = select(types.c.ID, types.c.ServiceType).order_by(types.c.ServiceType, types.c.ID)
        with self.engine.connect() as connection:
            return [NameOption(row[0], row[1]) for row in connection.execute(statement)]
