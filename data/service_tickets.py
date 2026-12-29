"""Service ticket data access and queries for the service-ticket grid."""

from dataclasses import dataclass
from typing import Any

from sqlalchemy import NVARCHAR, cast, func, select

from data import schema
from data.base import Repository, _procedure

_view = schema.service_ticket_list
_columns = (
    _view.c.TicketNumber, _view.c.TicketName, _view.c.InitiatorFullName,
    _view.c.InitiatorDisplayName, _view.c.ServiceType, _view.c.DepartmentName,
    _view.c.MetrologyMachineName, _view.c.AssignedToName, _view.c.ServiceStatus,
    _view.c.DueDate, _view.c.UpdateTimestamp, _view.c.LastUpdatedByFullName,
    _view.c.LastUpdatedByDisplayName, _view.c.CreateTimestamp,
)
_sort_columns = (
    _view.c.TicketNumber, _view.c.TicketName,
    func.coalesce(func.nullif(_view.c.InitiatorFullName, ""), _view.c.InitiatorDisplayName),
    _view.c.ServiceType, _view.c.DepartmentName, _view.c.MetrologyMachineName,
    _view.c.AssignedToName, _view.c.ServiceStatus, _view.c.DueDate, _view.c.UpdateTimestamp,
    func.coalesce(func.nullif(_view.c.LastUpdatedByFullName, ""), _view.c.LastUpdatedByDisplayName),
    _view.c.CreateTimestamp,
)


@dataclass(frozen=True)
class ServiceTicketPage:
    records: list[dict[str, Any]]
    total_rows: int
    page: int
    total_pages: int


def _like_pattern(value: str) -> str:
    for character in ("\\", "%", "_", "["):
        value = value.replace(character, "\\" + character)
    return f"%{value}%"


class ServiceTickets(Repository):
    table = schema.service_tickets
    add_procedure = _procedure("spSERVICETICKET_AddNew",
        "SiteID TicketName TicketDetails InitiatorID DepartmentID TicketTypeID CMMDownID "
        "CMMDownPartNumber CMMDownOperatorID CMMDownOperatorName CMMDownBrokeProbeID DueDate "
        "UpdatedBy CarbonCopyEmailList", output_id=True)
    update_procedure = _procedure("spSERVICETICKET_Update",
        "TicketID TicketName TicketDetails AssigneeID StatusID DueDate UpdatedBy", returns_id=False)


class ServiceTicketList(ServiceTickets):
    def page(self, *, site_id: int, show_completed: bool, ticket_number: str,
             ticket_name: str, sort_column: int, descending: bool,
             page: int, page_size: int, department_id: int | None = None,
             exclude_gaging: bool = False, assignee_id: int | None = None,
             unassigned: bool = False, submitter_id: int | None = None,
             ticket_type_id: int | None = None) -> ServiceTicketPage:
        if not 0 <= sort_column < len(_sort_columns):
            raise ValueError("Invalid service ticket sort column")
        if page < 1 or page_size < 1:
            raise ValueError("Page and page size must be positive")
        if unassigned and assignee_id is not None:
            raise ValueError("Cannot filter by assignee and unassigned at the same time")

        conditions = [_view.c.SiteID == site_id]
        if show_completed:
            conditions.append(_view.c.StatusID.in_((5, 6)))
        else:
            conditions.extend((_view.c.StatusID != 5, _view.c.StatusID != 6))
        if (department_id is not None or exclude_gaging or assignee_id is not None
                or unassigned or submitter_id is not None or ticket_type_id is not None):
            ticket_conditions = [schema.service_tickets.c.SiteID == site_id]
            if department_id is not None:
                ticket_conditions.append(schema.service_tickets.c.DepartmentID == department_id)
            if exclude_gaging:
                ticket_conditions.append(schema.service_tickets.c.TicketTypeID.in_((1, 2, 7, 8)))
            if ticket_type_id is not None:
                ticket_conditions.append(schema.service_tickets.c.TicketTypeID == ticket_type_id)
            if submitter_id is not None:
                ticket_conditions.append(schema.service_tickets.c.InitiatorID == submitter_id)
            if unassigned:
                ticket_conditions.append(schema.service_tickets.c.AssignedToID.is_(None))
            elif assignee_id is not None:
                ticket_conditions.append(schema.service_tickets.c.AssignedToID == assignee_id)
            conditions.append(_view.c.ID.in_(
                select(schema.service_tickets.c.ID).where(*ticket_conditions)
            ))
        for column, value in (
            (cast(_view.c.TicketNumber, NVARCHAR(255)), ticket_number),
            (_view.c.TicketName, ticket_name),
        ):
            if value:
                conditions.append(
                    column.collate("Latin1_General_100_CI_AS").like(_like_pattern(value), escape="\\")
                )

        count_statement = select(func.count()).select_from(_view).where(*conditions)
        with self.engine.connect() as connection:
            total_rows = connection.execute(count_statement).scalar_one()
            total_pages = max(1, (total_rows + page_size - 1) // page_size)
            page = min(page, total_pages)
            sort = _sort_columns[sort_column]
            statement = (
                select(*_columns).where(*conditions)
                .order_by(sort.desc() if descending else sort.asc(), _view.c.ID.desc())
                .offset((page - 1) * page_size).limit(page_size)
            )
            records = [dict(row) for row in connection.execute(statement).mappings()]
        return ServiceTicketPage(records, total_rows, page, total_pages)
