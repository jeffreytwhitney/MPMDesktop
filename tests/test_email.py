import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from data.email_messages import EmailMessages
from lib.email_sender import EmailService, OutlookEmailSender


@pytest.fixture
def email_database():
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execute.return_value.scalar_one.return_value = "<p>Message</p>"
    return engine, connection


@pytest.mark.parametrize(("event", "procedure", "parameters"), [
    ("NEW_PROGRAMMING_TICKET", "spEMAIL_GetNewProgrammingTicketEmailMessage", {"project_id": 7}),
    ("ADD_PROGRAMMING_TASK", "spEMAIL_ProgrammingTicketAddTaskEmailMessage", {"project_id": 7, "task_id": 4}),
    ("PURCHASE_ORDER_ADD", "spEMAIL_GetNewPurchaseOrderEMail", {"purchase_order_id": 5, "user_id": "0012"}),
    ("CMM_CAL_DUE", "spEMAIL_GetCMMCalsDueEmailMessage", {"site_id": 2}),
    ("PM_ASSIGNMENT", "spEMAIL_PreventativeMaintenanceAssigneeEmailMessage", {"pm_id": 3}),
    ("CURRENT_TASKS_NOTIFICATION", "spEMAIL_GetTasksDueTodayEmailMessage", {}),
])
def test_email_render_uses_mapped_procedure_and_bound_parameters(email_database, event, procedure, parameters):
    engine, connection = email_database
    assert EmailMessages(engine).render(event, **parameters) == "<p>Message</p>"
    statement, values = connection.execute.call_args.args
    sql = str(statement)
    assert f"EXEC [dbo].[{procedure}]" in sql
    assert values == parameters
    for name in parameters:
        assert f"@{name} = :{name}" in sql
    if event == "CURRENT_TASKS_NOTIFICATION":
        assert "@email_message = @email_message OUTPUT" not in sql
        assert "SELECT (SELECT body FROM @rendered) AS body" in sql
    else:
        assert "@email_message = @email_message OUTPUT" in sql
        assert "SELECT @email_message AS body" in sql


def test_task_event_passes_template_and_employee_number(email_database):
    engine, connection = email_database
    EmailMessages(engine).render(
        "TASK_ASSIGNMENT", task_id=5, user_id="00123", user_message_text="Don't guess",
    )
    statement, values = connection.execute.call_args.args
    assert "spEMAIL_GetEmailMessageByTaskIDAndEMailType" in str(statement)
    assert "Don't guess" not in str(statement)
    assert values == {
        "task_id": 5, "user_id": "00123", "email_event_type": "TASK_ASSIGNMENT",
        "user_message_text": "Don't guess", "include_notes": 0,
    }


def test_group_and_purchase_order_events_pass_template_names(email_database):
    engine, connection = email_database
    messages = EmailMessages(engine)
    messages.render("GROUP_TASK_COMPLETION", project_id=1, task_count=2, task_id_list="3,4",
                    user_id=9, include_notes=1)
    assert connection.execute.call_args.args[1] == {
        "project_id": 1, "task_count": 2, "task_id_list": "3,4", "user_id": 9,
        "include_notes": 1, "email_header_name": "GROUP_TASK_COMPLETION",
        "email_details_name": "GROUP_UPDATE_TASK_ROW",
    }
    messages.render("PURCHASE_ORDER_COMPLETION", purchase_order_id=5, completion_note_id=None)
    assert connection.execute.call_args.args[1]["email_template_name"] == "PURCHASE_ORDER_COMPLETION"


def test_email_render_rejects_unknown_events_and_invalid_arguments(email_database):
    engine, connection = email_database
    messages = EmailMessages(engine)
    with pytest.raises(ValueError, match="No email procedure"):
        messages.render("NEW_SERVICE_TICKET_ROWS")
    with pytest.raises(ValueError, match="No email procedure"):
        messages.render("GROUP_UPDATE_REQUESTED")
    with pytest.raises(TypeError, match="missing a required keyword-only argument"):
        messages.render("NEW_SERVICE_TICKET")
    with pytest.raises(TypeError, match="unexpected keyword argument"):
        messages.render("NEW_SERVICE_TICKET", ticket_id=1, extra=2)
    connection.execute.assert_not_called()


@pytest.mark.parametrize("body", [None, "", "  "])
def test_email_render_rejects_empty_results(email_database, body):
    engine, connection = email_database
    connection.execute.return_value.scalar_one.return_value = body
    with pytest.raises(ValueError, match="template .*missing or empty"):
        EmailMessages(engine).render("NEW_SERVICE_TICKET", ticket_id=1)


def test_email_render_propagates_database_failure(email_database):
    engine, connection = email_database
    connection.execute.side_effect = RuntimeError("database failed")
    with pytest.raises(RuntimeError, match="database failed"):
        EmailMessages(engine).render("NEW_SERVICE_TICKET", ticket_id=1)


@pytest.fixture
def service_email_database():
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    templates = {
        "NEW_SERVICE_TICKET": "[SiteName]|[SITECODE]|[TicketNumber]|[CreateDate]|[TicketName]|"
                              "[TicketType]|[DueDate]|[InitiatorName]|[TicketDescription]|"
                              "[Department]|[TicketID]|[CMMDownRows]",
        "NEW_SERVICE_TICKET_ROWS": "[PartNumber],[CMM],[Probe],[OperatorID],[OperatorName]",
        "UPDATE_SERVICE_TICKET": "[UpdateDate]|[UpdateBy]|[Status]|[Assignee]|[CMMDownRows]|[LatestNote]",
        "UPDATE_SERVICE_NOTE": "[AuthorName]:[NoteDate]:[NoteText]",
        "ADD_SERVICE_NOTE": "[NoteText]|[CMMDownRows]",
        "PESTER_SERVICE_ASSIGNEE": "[SenderName]|[TicketUpdateRequest]|[Status]|[MachineDownRows]",
    }
    ticket = {
        "SiteID": 1, "SiteName": "Site", "TicketNumber": "ST-42", "TicketName": "Issue",
        "ServiceType": "CMM Down", "DueDate": "01/05/27", "InitiatorFullName": "Alice",
        "TicketDetails": "Details", "DepartmentName": "Assembly", "CreateDate": "01/01/27",
        "TicketTypeID": 1, "CMMDownPartNumber": "PN", "MetrologyMachineName": "CMM",
        "ProbeName": "Probe", "CMMDownOperatorID": "001", "CMMDownOperatorName": "Dana",
        "UpdateDate": "01/02/27", "LastUpdatedByFullName": "Bob", "ServiceStatus": "Waiting",
        "AssignedToName": "Charlie",
    }
    note = {"Author": "Bob", "NoteDate": "Jan 2 2027", "TaskNote": "Work started"}

    def execute(statement, params):
        sql = str(statement)
        assert "EXEC " not in sql.upper()
        result = Mock()
        if "tblEMailMessageTemplate" in sql:
            result.scalar_one_or_none.return_value = templates.get(params["event"])
        elif "qryServiceTicketList" in sql:
            result.mappings.return_value.one_or_none.return_value = ticket
        elif "qryLatestServiceNote" in sql:
            result.mappings.return_value.one_or_none.return_value = note
        elif "qryServiceTicketNotes" in sql:
            result.scalar_one_or_none.return_value = "New note"
        elif "tblUser" in sql:
            result.scalar_one_or_none.return_value = "Sender"
        else:
            raise AssertionError(sql)
        return result

    connection.execute.side_effect = execute
    return engine, connection, ticket, templates, note


@pytest.mark.parametrize("kind", [1, 7, 8])
def test_new_service_email_renders_equipment_and_database_template(service_email_database, kind):
    engine, connection, ticket, _, _ = service_email_database
    ticket["TicketTypeID"] = kind
    body = EmailMessages(engine).render("NEW_SERVICE_TICKET", ticket_id=41)
    assert body == (
        "Site|CR|ST-42|01/01/27|Issue|CMM Down|01/05/27|Alice|Details|Assembly|41|"
        "PN,CMM,Probe,001,Dana"
    )
    assert any(call.args[1] == {"ticket_id": 41} for call in connection.execute.call_args_list)


def test_service_email_omits_equipment_and_renders_latest_note(service_email_database):
    engine, _, ticket, _, _ = service_email_database
    ticket["TicketTypeID"] = 3
    body = EmailMessages(engine).render("UPDATE_SERVICE_TICKET", ticket_id=41)
    assert body == "01/02/27|Bob|Waiting|Charlie||Bob:Jan 2 2027:Work started"


def test_service_email_without_notes_does_not_require_note_template(service_email_database):
    engine, connection, _, templates, _ = service_email_database
    del templates["UPDATE_SERVICE_NOTE"]
    original = connection.execute.side_effect

    def execute(statement, params):
        result = original(statement, params)
        if "qryLatestServiceNote" in str(statement):
            result.mappings.return_value.one_or_none.return_value = None
        return result

    connection.execute.side_effect = execute
    assert EmailMessages(engine).render("UPDATE_SERVICE_TICKET", ticket_id=41) == (
        "01/02/27|Bob|Waiting|Charlie|PN,CMM,Probe,001,Dana|"
    )


def test_service_note_and_pester_use_their_own_templates(service_email_database):
    engine, _, ticket, _, _ = service_email_database
    messages = EmailMessages(engine)
    assert messages.render("ADD_SERVICE_NOTE", ticket_id=41, note_id=9) == "New note|PN,CMM,Probe,001,Dana"
    assert messages.render(
        "PESTER_SERVICE_ASSIGNEE", ticket_id=41, user_id="123", user_message_text="Please update",
    ) == "Sender|Please update|Waiting|PN,CMM,Probe,001,Dana"
    ticket["TicketTypeID"] = 7
    assert messages.render("ADD_SERVICE_NOTE", ticket_id=41, note_id=9) == "New note|"


def test_service_email_missing_ticket_fails_without_sending(service_email_database):
    engine, connection, _, _, _ = service_email_database
    original = connection.execute.side_effect

    def execute(statement, params):
        result = original(statement, params)
        if "qryServiceTicketList" in str(statement):
            result.mappings.return_value.one_or_none.return_value = None
        return result

    connection.execute.side_effect = execute
    with pytest.raises(ValueError, match="not found"):
        EmailMessages(engine).render("NEW_SERVICE_TICKET", ticket_id=999)


@pytest.fixture
def outlook(monkeypatch):
    pythoncom = SimpleNamespace(
        COINIT_APARTMENTTHREADED=2, CoInitializeEx=Mock(), CoUninitialize=Mock(),
    )
    message = MagicMock()
    message.Recipients.ResolveAll.return_value = True
    app = Mock()
    app.CreateItem.return_value = message
    client = ModuleType("win32com.client")
    client.Dispatch = Mock(return_value=app)
    package = ModuleType("win32com")
    package.client = client
    monkeypatch.setitem(sys.modules, "pythoncom", pythoncom)
    monkeypatch.setitem(sys.modules, "win32com", package)
    monkeypatch.setitem(sys.modules, "win32com.client", client)
    return pythoncom, client, app, message


def test_outlook_sends_html_to_resolved_recipients(outlook):
    pythoncom, client, app, message = outlook
    OutlookEmailSender().send(to=[" one@example.test ", "two@example.test"], cc=["cc@example.test"],
                              bcc=["bcc@example.test"], subject="Subject", html_body="<p>HTML</p>")
    pythoncom.CoInitializeEx.assert_called_once_with(pythoncom.COINIT_APARTMENTTHREADED)
    client.Dispatch.assert_called_once_with("Outlook.Application")
    app.CreateItem.assert_called_once_with(0)
    assert message.To == "one@example.test; two@example.test"
    assert message.CC == "cc@example.test" and message.BCC == "bcc@example.test"
    assert message.Subject == "Subject" and message.HTMLBody == "<p>HTML</p>"
    message.Recipients.ResolveAll.assert_called_once_with()
    message.Send.assert_called_once_with()
    pythoncom.CoUninitialize.assert_called_once_with()


def test_outlook_rejects_unresolved_recipients_without_sending(outlook):
    pythoncom, _, _, message = outlook
    message.Recipients.ResolveAll.return_value = False
    with pytest.raises(ValueError, match="resolve"):
        OutlookEmailSender().send(to=["missing"], subject="Subject", html_body="<p>HTML</p>")
    message.Send.assert_not_called()
    pythoncom.CoUninitialize.assert_called_once_with()


def test_outlook_propagates_send_errors_and_uninitializes(outlook):
    pythoncom, _, _, message = outlook
    message.Send.side_effect = RuntimeError("Outlook failed")
    with pytest.raises(RuntimeError, match="Outlook failed"):
        OutlookEmailSender().send(to=["one@example.test"], subject="Subject", html_body="<p>HTML</p>")
    pythoncom.CoUninitialize.assert_called_once_with()


@pytest.mark.parametrize(("to", "subject", "body", "error"), [
    ([], "Subject", "body", ValueError),
    ([""], "Subject", "body", ValueError),
    ("one@example.test", "Subject", "body", TypeError),
    (["one@example.test"], "", "body", ValueError),
    (["one@example.test"], "Subject", "", ValueError),
])
def test_outlook_rejects_invalid_email_before_dispatch(outlook, to, subject, body, error):
    pythoncom, client, _, _ = outlook
    with pytest.raises(error):
        OutlookEmailSender().send(to=to, subject=subject, html_body=body)
    pythoncom.CoInitializeEx.assert_not_called()
    client.Dispatch.assert_not_called()


def test_email_service_renders_before_sending():
    messages = Mock()
    messages.render.return_value = "<b>Generated</b>"
    sender = Mock()
    EmailService(messages, sender).send(
        "NEW_SERVICE_TICKET", ticket_id=42, to=["to@example.test"], subject="New ticket",
    )
    messages.render.assert_called_once_with("NEW_SERVICE_TICKET", ticket_id=42)
    sender.send.assert_called_once_with(
        to=["to@example.test"], cc=(), bcc=(), subject="New ticket", html_body="<b>Generated</b>",
    )
    messages.render.side_effect = ValueError("No body")
    sender.reset_mock()
    with pytest.raises(ValueError, match="No body"):
        EmailService(messages, sender).send("NEW_SERVICE_TICKET", ticket_id=42, to=["to"], subject="s")
    sender.send.assert_not_called()
