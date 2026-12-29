"""Generate email HTML using the existing database procedures and templates."""

from dataclasses import dataclass
from inspect import signature
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from data.database import get_engine
from data.email_probes import ReorderProbeEmail
from data.email_service_tickets import SERVICE_TICKET_EMAILS

_LOCAL_EMAILS = {**SERVICE_TICKET_EMAILS, "REORDER_PROBE": ReorderProbeEmail}


@dataclass(frozen=True)
class _EmailProcedure:
    name: str
    required: tuple[str, ...] = ()
    defaults: tuple[tuple[str, Any], ...] = ()
    fixed: tuple[tuple[str, Any], ...] = ()
    has_output: bool = True


_TASK_EVENTS = (
    "TASK_ASSIGNMENT", "TASK_COMPLETION", "TASK_CANCELLATION",
    "TASK_UPDATE_REQUESTED", "NOTE_ADDED", "TASK_WAITING",
)
_PROCEDURES = {
    event: _EmailProcedure(
        "spEMAIL_GetEmailMessageByTaskIDAndEMailType",
        ("task_id", "user_id"),
        (("user_message_text", ""), ("include_notes", 0)),
        (("email_event_type", event),),
    )
    for event in _TASK_EVENTS
}
for _event, _row in (
    ("GROUP_TASK_ASSIGNMENT", "GROUP_TASK_ASSIGNMENT_ROW"),
    ("GROUP_TASK_COMPLETION", "GROUP_UPDATE_TASK_ROW"),
    ("GROUP_TASK_CANCELLATION", "GROUP_UPDATE_TASK_ROW"),
    ("GROUP_TASK_WAITING", "GROUP_UPDATE_TASK_ROW"),
):
    _PROCEDURES[_event] = _EmailProcedure(
        "spEMAIL_GetGroupUpdateEmail",
        ("project_id", "task_count", "task_id_list", "user_id"),
        (("include_notes", 0),),
        (("email_header_name", _event), ("email_details_name", _row)),
    )
_PROCEDURES.update({
    "CURRENT_TASKS_NOTIFICATION": _EmailProcedure("spEMAIL_GetTasksDueTodayEmailMessage", has_output=False),
    "AUTO_PESTER_ASSIGNEE_MESSAGE": _EmailProcedure("spEMAIL_GetAutoPesterAssigneeEMailMessage", ("assignee_id",)),
    "AUTO_PESTER_QE_MESSAGE": _EmailProcedure("spEMAIL_GetAutoPesterQEEMailMessage", ("qe_id",)),
    "NEW_PROGRAMMING_TICKET": _EmailProcedure("spEMAIL_GetNewProgrammingTicketEmailMessage", ("project_id",)),
    "ADD_PROGRAMMING_TASK": _EmailProcedure("spEMAIL_ProgrammingTicketAddTaskEmailMessage", ("project_id", "task_id")),
    "NEW_PROG_TICKET_MODEL_REQUEST": _EmailProcedure("spEMAIL_GetNewTicketModelRequestEmail", ("project_id",)),
    "ADD_PROG_TASK_MODEL_REQUEST": _EmailProcedure("spEMAIL_GetNewTaskModelRequestEmail", ("task_id",)),
    "SCHEDULE_UPDATE_MESSAGE": _EmailProcedure("spEMAIL_ScheduleUpdateEmailMessage", ("run_id",)),
    "SCHEDULE_CHANGE": _EmailProcedure("spEMAIL_ScheduleChangeNotification", ("schedule_change_id",)),
    "PURCHASE_ORDER_ADD": _EmailProcedure("spEMAIL_GetNewPurchaseOrderEMail", ("purchase_order_id", "user_id")),
    "PURCHASE_ORDER_UPDATE": _EmailProcedure(
        "spEMAIL_GetPurchaseOrderUpdateMail", ("purchase_order_id", "completion_note_id"),
        fixed=(("email_template_name", "PURCHASE_ORDER_UPDATE"),),
    ),
    "PURCHASE_ORDER_COMPLETION": _EmailProcedure(
        "spEMAIL_GetPurchaseOrderUpdateMail", ("purchase_order_id", "completion_note_id"),
        fixed=(("email_template_name", "PURCHASE_ORDER_COMPLETION"),),
    ),
    "PURCHASE_ORDER_ADD_NOTE": _EmailProcedure("spEMAIL_GetPurchaseOrderAddNoteEMail", ("purchase_order_note_id",)),
    "PURCHASE_ORDER_ADD_LINE_ITEM": _EmailProcedure(
        "spEMAIL_GetPurchaseOrderAddLineItemEMail", ("purchase_order_lineitem_id",),
    ),
    "PURCHASE_ORDER_LINE_ITEM_UPDATE": _EmailProcedure(
        "spEMAIL_GetPurchaseOrderLineItemUpdateEMail", ("purchase_order_lineitem_id",),
        (("cancellation_note_id", 0),),
    ),
    "STUCK_CURL_FILE": _EmailProcedure("spEMAIL_GetStuckCurlFileEMail"),
    "CMM_BAD_CAL": _EmailProcedure("spEMAIL_GetBadCMMCalEmailMessage"),
    "CMM_CAL_DUE": _EmailProcedure("spEMAIL_GetCMMCalsDueEmailMessage", ("site_id",)),
    "PM_ASSIGNMENT": _EmailProcedure("spEMAIL_PreventativeMaintenanceAssigneeEmailMessage", ("pm_id",)),
    "NEW_PM_RECORDS": _EmailProcedure("spEMAIL_GetNewPMRecordsEmailMessage", ("site_id",)),
    "GROUP_PM_ASSIGNMENT": _EmailProcedure("spEMAIL_GetPMGroupAssignEmail", ("pm_ids",)),
    "PM_DUE_SOON": _EmailProcedure("spEMAIL_GetPMDueSoonEmailMessage", ("assignee_id",)),
    "PM_OVERDUE": _EmailProcedure("spEMAIL_GetOverdueEmailMessage", ("assignee_id",)),
})


class EmailMessages:
    """Render a named event with the corresponding SQL Server procedure."""

    def __init__(self, engine: Engine | None = None) -> None:
        self._engine = engine

    def render(self, event: str, **parameters: Any) -> str:
        if event in _LOCAL_EMAILS:
            renderer = _LOCAL_EMAILS[event]
            signature(renderer.render).bind(None, **parameters)
            engine = self._engine if self._engine is not None else get_engine()
            with engine.connect() as connection:
                body = renderer(connection).render(**parameters)
            if not isinstance(body, str) or not body.strip():
                raise ValueError(f"Email renderer did not generate an email body for {event}")
            return body
        try:
            procedure = _PROCEDURES[event]
        except KeyError:
            raise ValueError(f"No email procedure mapped for {event!r}") from None

        defaults = dict(procedure.defaults)
        expected = set(procedure.required) | defaults.keys()
        missing = set(procedure.required) - parameters.keys()
        extra = parameters.keys() - expected
        if missing or extra:
            raise TypeError(f"{event}: missing parameters {sorted(missing)}; unexpected parameters {sorted(extra)}")
        arguments = {**defaults, **parameters, **dict(procedure.fixed)}
        assignments = [f"@{name} = :{name}" for name in arguments]
        if procedure.has_output:
            assignments.append("@email_message = @email_message OUTPUT")
        call = ", ".join(assignments)
        output = "@email_message" if procedure.has_output else "(SELECT body FROM @rendered)"
        statement = text(
            "SET NOCOUNT ON; DECLARE @email_message VARCHAR(MAX); "
            "DECLARE @rendered TABLE (body VARCHAR(MAX)); "
            f"INSERT INTO @rendered (body) EXEC [dbo].[{procedure.name}] {call}; "
            f"SELECT {output} AS body;"
        )
        engine = self._engine if self._engine is not None else get_engine()
        with engine.connect() as connection:
            body = connection.execute(statement, arguments).scalar_one()
        if not isinstance(body, str) or not body.strip():
            raise ValueError(f"{procedure.name} did not generate an email body for {event}")
        return body
