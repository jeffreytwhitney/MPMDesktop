"""Site data access."""

from typing import Any

from sqlalchemy import select

from data import schema
from data.base import ListableRepository, NameOption, PaginatedList, _procedure


class Sites(ListableRepository):
    table = schema.sites
    add_procedure = _procedure("spSITE_AddNew",
        "site_name email_address_cclist metrology_email_address default_pm_assignee_id")
    update_procedure = _procedure("spSITE_Update",
        "site_id site_name email_address_cclist metrology_email_address default_pm_assignee_id", returns_id=False)

    def list_by_name(self) -> list[dict[str, Any]]:
        with self.engine.connect() as connection:
            return [dict(row) for row in connection.execute(
                select(self.table).order_by(self.table.c.SiteName)
            ).mappings()]


class SiteList(PaginatedList):
    table = schema.sites

    def get_all_sites(self) -> list[NameOption]:
        return self._name_options(self.table.c.SiteName)
