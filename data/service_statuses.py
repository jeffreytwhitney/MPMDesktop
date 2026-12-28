"""Service-ticket-status data access."""

from data import schema
from data.base import ListableRepository, ListQuery, NameOption


class ServiceStatuses(ListableRepository):
    table = schema.service_statuses


class ServiceStatusList(ListQuery):
    table = schema.service_statuses

    def get_all_service_statuses(self) -> list[NameOption]:
        return self._name_options(self.table.c.ServiceStatus)

    def get_active_service_statuses(self) -> list[NameOption]:
        return self._name_options(self.table.c.ServiceStatus, self.table.c.IsActive == 1)
