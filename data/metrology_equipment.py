"""Machine and probe lookups for service-ticket equipment fields."""

from sqlalchemy import select, text
from sqlalchemy.sql.elements import ColumnElement

from data import schema
from data.base import NameOption, Query, Repository

# Stock floors at zero.
decrement_probe_quantity = text("""
    UPDATE dbo.tblMetrologyProbes
    SET CurrentQuantity = CASE WHEN CurrentQuantity > :quantity THEN CurrentQuantity - :quantity ELSE 0 END
    WHERE ID = :probe_id
""")


def needs_reorder() -> tuple[ColumnElement[bool], ...]:
    """Conditions for a stocked probe that has run low and isn't on order yet."""
    probes = schema.metrology_probes
    return (
        probes.c.CurrentQuantity <= probes.c.ReorderQuantity,
        probes.c.ReorderQuantity > 0,
        probes.c.IsOrdered == 0,
    )


class MetrologyProbes(Repository):
    table = schema.metrology_probes

    def any_need_reorder(self, probe_ids: list[int]) -> bool:
        statement = select(self.table.c.ID).where(self.table.c.ID.in_(probe_ids), *needs_reorder()).limit(1)
        with self.engine.connect() as connection:
            return connection.execute(statement).first() is not None

    def decrement_current_quantity(self, probe_id: int, quantity: int) -> None:
        if quantity < 1:
            raise ValueError("Decrement quantity must be positive")
        with self.engine.begin() as connection:
            connection.execute(decrement_probe_quantity, {"probe_id": probe_id, "quantity": quantity})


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
