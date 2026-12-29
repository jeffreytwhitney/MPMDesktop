"""Service ticket data access and queries for the service-ticket grid."""

from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import NVARCHAR, cast, func, select, text

from data import schema
from data.base import Repository
from data.metrology_equipment import decrement_probe_quantity
from data.service_ticket_notes import add_status_note

_view = schema.service_ticket_list
_columns = (
    _view.c.ID, _view.c.TicketNumber, _view.c.TicketName, _view.c.InitiatorFullName,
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


_add_ticket = text("""
    SET NOCOUNT ON;
    DECLARE @SiteID int = :SiteID, @TicketName varchar(500) = :TicketName,
        @TicketDetails varchar(2000) = :TicketDetails, @InitiatorID int = :InitiatorID,
        @DepartmentID int = :DepartmentID, @TicketTypeID int = :TicketTypeID,
        @CMMDownID int = :CMMDownID, @CMMDownPartNumber varchar(255) = :CMMDownPartNumber,
        @CMMDownOperatorID varchar(10) = :CMMDownOperatorID,
        @CMMDownOperatorName varchar(255) = :CMMDownOperatorName,
        @CMMDownBrokeProbeID int = :CMMDownBrokeProbeID, @DueDate date = :DueDate,
        @UpdatedBy varchar(10) = :UpdatedBy, @CarbonCopyEmailList varchar(2000) = :CarbonCopyEmailList;
    DECLARE @error_message nvarchar(max) = '', @CRLF nvarchar(2) = CHAR(13) + CHAR(10);

    IF @CMMDownID = 0 SET @CMMDownID = NULL;
    IF @CMMDownOperatorID = 0 SET @CMMDownOperatorID = NULL;
    IF @CMMDownBrokeProbeID = 0 SET @CMMDownBrokeProbeID = NULL;

    IF @SiteID IS NULL OR @SiteID NOT IN (SELECT ID FROM dbo.tblSite)
        SET @error_message = @error_message + 'Invalid Site ID.' + @CRLF;
    IF @TicketName IS NULL OR @TicketName = ''
        SET @error_message = @error_message + 'Project Name is required.' + @CRLF;
    IF @DepartmentID IS NULL OR @DepartmentID NOT IN (SELECT ID FROM dbo.tblDepartment)
        SET @error_message = @error_message + 'Department ID value is invalid.' + @CRLF;
    IF @InitiatorID NOT IN (SELECT ID FROM dbo.tblUser WHERE IsActive = 1)
        SET @error_message = @error_message + 'Initiator value is required.' + @CRLF;
    IF @DueDate IS NULL
        SET @error_message = @error_message + 'Due Date is required.' + @CRLF;
    IF TRY_CAST(@DueDate AS date) IS NULL
        SET @error_message = @error_message + 'Invalid Due Date.' + @CRLF;
    IF @UpdatedBy IS NULL OR @UpdatedBy NOT IN (SELECT EmployeeNumber FROM dbo.tblUser WHERE IsActive = 1)
        SET @error_message = @error_message + 'Invalid UserUpdateID.' + @CRLF;
    IF @TicketTypeID NOT IN (SELECT ID FROM dbo.tblServiceType WHERE IsActive = 1)
        SET @error_message = @error_message + 'Ticket Type ID value is required.' + @CRLF;
    IF @TicketTypeID = 1 AND @CMMDownID NOT IN (SELECT ID FROM dbo.tblMetrologyMachine WHERE IsActive = 1)
        SET @error_message = @error_message + 'CMM Down ID value is required.' + @CRLF;
    IF @TicketTypeID = 1 AND @CMMDownOperatorID IS NULL
        SET @error_message = @error_message + 'CMM Operator ID value is required.' + @CRLF;
    IF @TicketTypeID = 1 AND @CMMDownOperatorName IS NULL
        SET @error_message = @error_message + 'CMM Operator Name value is required.' + @CRLF;
    IF @TicketTypeID = 1 AND @CMMDownPartNumber IS NULL
        SET @error_message = @error_message + 'Part Number value is required.' + @CRLF;
    IF @error_message <> ''
    BEGIN
        RAISERROR(@error_message, 16, 1);
        RETURN;
    END;

    INSERT INTO dbo.tblServiceTicket
        (SiteID, StatusID, TicketName, TicketDetails, InitiatorID, DepartmentID, TicketTypeID,
         CMMDownID, CMMDownPartNumber, CMMDownOperatorID, CMMDownOperatorName,
         CMMDownBrokenProbeID, DueDate, UpdatedBy, CarbonCopyEmailList)
    VALUES
        (@SiteID, 1, @TicketName, @TicketDetails, @InitiatorID, @DepartmentID, @TicketTypeID,
         @CMMDownID, @CMMDownPartNumber, @CMMDownOperatorID, @CMMDownOperatorName,
         @CMMDownBrokeProbeID, @DueDate, @UpdatedBy, @CarbonCopyEmailList);
    SELECT CAST(SCOPE_IDENTITY() AS int);
""")

_update_ticket = text("""
    SET NOCOUNT ON;
    DECLARE @TicketID int = :TicketID, @TicketName varchar(500) = :TicketName,
        @TicketDetails varchar(2000) = :TicketDetails, @AssigneeID int = :AssigneeID,
        @StatusID int = :StatusID, @DueDate date = :DueDate, @UpdatedBy varchar(10) = :UpdatedBy;
    DECLARE @error_message nvarchar(max) = '', @CRLF nvarchar(2) = CHAR(13) + CHAR(10),
        @CurrentStatusID int, @CurrentAssigneeID int, @CurrentStatus varchar(50),
        @NextStatus varchar(50);

    IF @AssigneeID = 0 SET @AssigneeID = NULL;
    SELECT @CurrentStatusID = ticket.StatusID, @CurrentAssigneeID = ticket.AssignedToID,
        @CurrentStatus = status.ServiceStatus
    FROM dbo.tblServiceTicket AS ticket WITH (UPDLOCK, HOLDLOCK)
    LEFT JOIN dbo.tblServiceStatus AS status ON status.ID = ticket.StatusID
    WHERE ticket.ID = @TicketID;
    SELECT @NextStatus = ServiceStatus FROM dbo.tblServiceStatus WHERE ID = @StatusID;

    IF @TicketID IS NULL OR @CurrentStatusID IS NULL
        SET @error_message = @error_message + 'Invalid Ticket ID.' + @CRLF;
    IF LOWER(ISNULL(@CurrentStatus, '')) IN ('complete', 'completed', 'closed', 'cancelled', 'canceled')
        SET @error_message = @error_message + 'Closed service tickets cannot be edited.' + @CRLF;
    IF @TicketName IS NULL OR @TicketName = ''
        SET @error_message = @error_message + 'Ticket Name is required.' + @CRLF;
    IF (ISNULL(@StatusID, -1) <> ISNULL(@CurrentStatusID, -1)
        OR ISNULL(@AssigneeID, -1) <> ISNULL(@CurrentAssigneeID, -1))
        AND NOT EXISTS (SELECT 1 FROM dbo.tblUser
            WHERE EmployeeNumber = @UpdatedBy AND IsActive = 1 AND UserTypeID IN (1, 2))
        SET @error_message = @error_message + 'Only metrology users can change status or assignee.' + @CRLF;
    IF @AssigneeID IS NOT NULL AND @AssigneeID NOT IN
        (SELECT ID FROM dbo.tblUser WHERE IsActive = 1 AND UserTypeID IN (1, 2))
        SET @error_message = @error_message + 'Assignee ID value is invalid.' + @CRLF;
    IF @CurrentAssigneeID IS NOT NULL AND @AssigneeID IS NULL
        SET @error_message = @error_message + 'An assigned ticket cannot be unassigned.' + @CRLF;
    IF @StatusID IS NULL OR @StatusID NOT IN (SELECT ID FROM dbo.tblServiceStatus WHERE IsActive = 1)
        SET @error_message = @error_message + 'Status ID value is invalid.' + @CRLF;
    IF LOWER(ISNULL(@CurrentStatus, '')) IN ('work in progress', 'waiting')
        AND LOWER(ISNULL(@NextStatus, '')) = 'awaiting dispatch'
        SET @error_message = @error_message + 'This ticket cannot return to Awaiting Dispatch.' + @CRLF;
    IF @StatusID <> @CurrentStatusID
        AND LOWER(ISNULL(@NextStatus, '')) <> 'awaiting dispatch' AND @AssigneeID IS NULL
        SET @error_message = @error_message + 'An assignee is required for this status.' + @CRLF;
    IF @DueDate IS NULL
        SET @error_message = @error_message + 'Due Date is required.' + @CRLF;
    IF TRY_CAST(@DueDate AS date) IS NULL
        SET @error_message = @error_message + 'Invalid Due Date.' + @CRLF;
    IF @error_message <> ''
    BEGIN
        RAISERROR(@error_message, 16, 1);
        RETURN;
    END;

    UPDATE dbo.tblServiceTicket SET TicketName = @TicketName, TicketDetails = @TicketDetails,
        AssignedToID = @AssigneeID, StatusID = @StatusID, DueDate = @DueDate,
        UpdateTimestamp = CURRENT_TIMESTAMP, UpdatedBy = @UpdatedBy
    WHERE ID = @TicketID
        AND StatusID = @CurrentStatusID;
""")


class ServiceTickets(Repository):
    table = schema.service_tickets

    def add(self, *, SiteID: int, TicketName: str, TicketDetails: str | None,
            InitiatorID: int, DepartmentID: int, TicketTypeID: int, CMMDownID: int | None,
            CMMDownPartNumber: str | None, CMMDownOperatorID: str | None,
            CMMDownOperatorName: str | None, CMMDownBrokeProbeID: int | None,
            DueDate: date, UpdatedBy: str, CarbonCopyEmailList: str | None) -> int:
        values = locals().copy()
        del values["self"]
        with self.engine.begin() as connection:
            new_id = connection.execute(_add_ticket, values).scalar_one()
            if new_id is None:
                raise ValueError("Service ticket insert did not return a new ID")
            return int(new_id)

    def update(self, *, TicketID: int, TicketName: str, TicketDetails: str | None,
               AssigneeID: int | None, StatusID: int, DueDate: date, UpdatedBy: str,
               StatusNote: str | None = None,
               BrokenProbes: list[tuple[int, int]] | None = None) -> None:
        values = locals().copy()
        del values["self"]
        del values["StatusNote"]
        del values["BrokenProbes"]
        if any(quantity < 1 for _, quantity in BrokenProbes or ()):
            raise ValueError("Decrement quantity must be positive")
        with self.engine.begin() as connection:
            connection.execute(_update_ticket, values).close()
            for probe_id, quantity in BrokenProbes or ():
                connection.execute(
                    decrement_probe_quantity, {"probe_id": probe_id, "quantity": quantity},
                ).close()
            if StatusNote:
                connection.execute(
                    add_status_note,
                    {
                        "ticket_id": TicketID,
                        "task_note": StatusNote,
                        "update_employee_number": UpdatedBy,
                    },
                ).close()

    def get_edit_record(self, ticket_id: int) -> dict[str, Any] | None:
        view = schema.service_ticket_list
        statement = (
            select(
                *self.table.c,
                view.c.InitiatorFullName,
                view.c.InitiatorDisplayName,
                view.c.ServiceType,
                view.c.DepartmentName,
                view.c.MetrologyMachineName,
                view.c.ProbeName,
                view.c.AssignedToName,
                view.c.ServiceStatus,
            )
            .join(view, self.table.c.ID == view.c.ID)
            .where(self.table.c.ID == ticket_id)
        )
        with self.engine.connect() as connection:
            row = connection.execute(statement).mappings().one_or_none()
            return dict(row) if row is not None else None

    def get_notes(self, ticket_id: int) -> list[dict[str, Any]]:
        notes, users = schema.service_notes, schema.users
        statement = (
            select(
                notes.c.TaskNote,
                notes.c.CreatedTimestamp,
                users.c.FullName.label("Author"),
                users.c.DisplayName.label("AuthorDisplayName"),
            )
            .select_from(notes.outerjoin(users, notes.c.UpdateUserID == users.c.EmployeeNumber))
            .where(notes.c.ServiceTicketID == ticket_id)
            .order_by(notes.c.CreatedTimestamp.desc(), notes.c.ID.desc())
        )
        with self.engine.connect() as connection:
            return [dict(row) for row in connection.execute(statement).mappings()]

    def get_history(self, ticket_id: int) -> list[dict[str, Any]]:
        history = schema.service_ticket_history
        statement = (
            select(history)
            .where(history.c.ServiceTicketID == ticket_id)
            .order_by(history.c.CreatedDateStamp.desc(), history.c.ID.desc())
        )
        with self.engine.connect() as connection:
            return [dict(row) for row in connection.execute(statement).mappings()]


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
