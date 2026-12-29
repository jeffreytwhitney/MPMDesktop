"""Machine and probe lookups for service-ticket equipment fields."""

from sqlalchemy import select

from data import schema
from data.base import NameOption, Query


class MetrologyMachineList(Query):
    table = schema.metrology_machines

    def get_active_for_service_type(self, site_id: int, service_type_id: int) -> list[NameOption]:
        types = schema.metrology_machine_types
        return self._name_options(
            self.table.c.MetrologyMachineName,
            self.table.c.SiteID == site_id,
            self.table.c.IsActive == 1,
            self.table.c.MetrologyMachineTypeID.in_(
                select(types.c.ID).where(types.c.ServiceTypeID == service_type_id)
            ),
        )


class MetrologyProbeList(Query):
    table = schema.metrology_probes

    def get_active_for_service_type(self, site_id: int, service_type_id: int) -> list[NameOption]:
        links = schema.metrology_machine_type_probes
        types = schema.metrology_machine_types
        return self._name_options(
            self.table.c.ProbeName,
            self.table.c.SiteID == site_id,
            self.table.c.IsActive == 1,
            self.table.c.ID.in_(
                select(links.c.MetrologyProbeID)
                .join(types, links.c.MetrologyMachineTypeID == types.c.ID)
                .where(links.c.SiteID == site_id, types.c.ServiceTypeID == service_type_id)
            ),
        )
