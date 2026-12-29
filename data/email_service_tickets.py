"""Local renderers for service-ticket email templates."""

from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection


_ticket_query = text("""
    SELECT v.TicketNumber, v.TicketName, COALESCE(v.TicketDetails, '') AS TicketDetails,
        v.InitiatorFullName, v.DepartmentName, CONVERT(varchar, v.DueDate, 101) AS DueDate,
        v.TicketTypeID, v.ServiceType, COALESCE(v.MetrologyMachineName, '') AS MetrologyMachineName,
        COALESCE(v.CMMDownPartNumber, '') AS CMMDownPartNumber,
        COALESCE(v.ProbeName, '') AS ProbeName, COALESCE(v.CMMDownOperatorID, '') AS CMMDownOperatorID,
        COALESCE(v.CMMDownOperatorName, '') AS CMMDownOperatorName,
        CONVERT(varchar, v.CreateTimestamp, 0) AS CreateDate,
        CONVERT(varchar, SYSDATETIME(), 22) AS UpdateDate,
        v.LastUpdatedByFullName, v.ServiceStatus, COALESCE(v.AssignedToName, '') AS AssignedToName,
        v.SiteID, COALESCE(s.SiteName, '') AS SiteName
    FROM dbo.qryServiceTicketList AS v
    LEFT JOIN dbo.tblSite AS s ON s.ID = v.SiteID
    WHERE v.ID = :ticket_id
""")
_template_query = text("""
    SELECT EMailMessageTemplate FROM dbo.tblEMailMessageTemplate WHERE EventName = :event
""")
_latest_note_query = text("""
    SELECT CONVERT(varchar, CreatedTimestamp, 0) AS NoteDate, UpdateBy AS Author, TaskNote
    FROM dbo.qryLatestServiceNote WHERE ServiceTicketID = :ticket_id
""")
_note_query = text("SELECT TaskNote FROM dbo.qryServiceTicketNotes WHERE ID = :note_id")
_sender_query = text("""
    SELECT FullName FROM dbo.tblUser WHERE EmployeeNumber = :user_id AND IsActive = 1
""")


def _replace(template: str, values: dict[str, Any]) -> str:
    for token, value in values.items():
        if value is None:
            raise ValueError(f"Email value {token} is missing")
        template = template.replace(f"[{token}]", str(value))
    return template


class ServiceTicketEmail:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def template(self, event: str) -> str:
        value = self.connection.execute(_template_query, {"event": event}).scalar_one_or_none()
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Email template {event!r} is missing or empty")
        return value

    def ticket(self, ticket_id: int) -> dict[str, Any]:
        row = self.connection.execute(_ticket_query, {"ticket_id": ticket_id}).mappings().one_or_none()
        if row is None:
            raise ValueError(f"Service ticket {ticket_id!r} not found")
        return dict(row)

    def common(self, ticket_id: int, ticket: dict[str, Any]) -> dict[str, Any]:
        values = {
            "SiteName": ticket["SiteName"], "TicketNumber": ticket["TicketNumber"],
            "TicketName": ticket["TicketName"], "TicketType": ticket["ServiceType"],
            "DueDate": ticket["DueDate"], "InitiatorName": ticket["InitiatorFullName"],
            "TicketDescription": ticket["TicketDetails"], "Department": ticket["DepartmentName"],
            "TicketID": ticket_id,
        }
        if ticket["SiteID"] in (1, 2):
            values["SITECODE"] = {1: "CR", 2: "ANK"}[ticket["SiteID"]]
        return values

    def machine_rows(self, ticket: dict[str, Any], enabled: bool) -> str:
        template = self.template("NEW_SERVICE_TICKET_ROWS")
        if not enabled:
            return ""
        return _replace(template, {
            "PartNumber": ticket["CMMDownPartNumber"], "CMM": ticket["MetrologyMachineName"],
            "Probe": ticket["ProbeName"], "OperatorID": ticket["CMMDownOperatorID"],
            "OperatorName": ticket["CMMDownOperatorName"],
        })

    def updated_values(self, ticket: dict[str, Any]) -> dict[str, Any]:
        return {
            "UpdateDate": ticket["UpdateDate"], "UpdateBy": ticket["LastUpdatedByFullName"],
            "Status": ticket["ServiceStatus"], "Assignee": ticket["AssignedToName"],
        }


class NewServiceTicketEmail(ServiceTicketEmail):
    def render(self, *, ticket_id: int) -> str:
        template = self.template("NEW_SERVICE_TICKET")
        ticket = self.ticket(ticket_id)
        values = self.common(ticket_id, ticket)
        values["CreateDate"] = ticket["CreateDate"]
        values["CMMDownRows"] = self.machine_rows(ticket, ticket["TicketTypeID"] in (1, 7, 8))
        return _replace(template, values)


class UpdatedServiceTicketEmail(ServiceTicketEmail):
    def render(self, *, ticket_id: int) -> str:
        template = self.template("UPDATE_SERVICE_TICKET")
        ticket = self.ticket(ticket_id)
        values = self.common(ticket_id, ticket)
        values.update(self.updated_values(ticket))
        values["CMMDownRows"] = self.machine_rows(ticket, ticket["TicketTypeID"] in (1, 7, 8))
        note = self.connection.execute(_latest_note_query, {"ticket_id": ticket_id}).mappings().one_or_none()
        values["LatestNote"] = "" if note is None else _replace(
            self.template("UPDATE_SERVICE_NOTE"),
            {"AuthorName": note["Author"], "NoteDate": note["NoteDate"], "NoteText": note["TaskNote"]},
        )
        return _replace(template, values)


class AddedServiceNoteEmail(ServiceTicketEmail):
    def render(self, *, ticket_id: int, note_id: int) -> str:
        template = self.template("ADD_SERVICE_NOTE")
        ticket = self.ticket(ticket_id)
        values = self.common(ticket_id, ticket)
        values.update(self.updated_values(ticket))
        values["CMMDownRows"] = self.machine_rows(ticket, ticket["TicketTypeID"] == 1)
        values["NoteText"] = self.connection.execute(
            _note_query, {"note_id": note_id},
        ).scalar_one_or_none()
        return _replace(template, values)


class PesterServiceAssigneeEmail(ServiceTicketEmail):
    def render(self, *, ticket_id: int, user_id: str, user_message_text: str = "") -> str:
        template = self.template("PESTER_SERVICE_ASSIGNEE")
        ticket = self.ticket(ticket_id)
        values = self.common(ticket_id, ticket)
        values["Status"] = ticket["ServiceStatus"]
        values["Assignee"] = ticket["AssignedToName"]
        values["SenderName"] = self.connection.execute(
            _sender_query, {"user_id": user_id},
        ).scalar_one_or_none()
        values["TicketUpdateRequest"] = user_message_text
        values["MachineDownRows"] = self.machine_rows(ticket, ticket["TicketTypeID"] == 1)
        return _replace(template, values)


SERVICE_TICKET_EMAILS = {
    "NEW_SERVICE_TICKET": NewServiceTicketEmail,
    "UPDATE_SERVICE_TICKET": UpdatedServiceTicketEmail,
    "ADD_SERVICE_NOTE": AddedServiceNoteEmail,
    "PESTER_SERVICE_ASSIGNEE": PesterServiceAssigneeEmail,
}
