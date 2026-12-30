from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PyQt6.QtCore import QDate, QPoint, Qt
from PyQt6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QHeaderView, QLineEdit, QPushButton, QToolButton

from data.base import NameOption
from data.users import UserEmailOption
from lib.email_sender import EmailService
from ui.dialogs.add_service_ticket import AddServiceTicketDialog
from ui.pages.service_tickets import ServiceTicketsPage


def click_header(qtbot, page, index):
    header = page.table.horizontalHeader()
    x = header.sectionViewportPosition(index) + header.sectionSize(index) // 2
    qtbot.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(x, header.height() // 2))


@pytest.fixture
def add_ticket_dependencies(monkeypatch):
    from ui.dialogs import add_service_ticket as module

    state = SimpleNamespace(
        departments=Mock(), users=Mock(), types=Mock(), machines=Mock(), probes=Mock(),
        tickets=Mock(), sites=Mock(), email=Mock(), warning=Mock(),
    )
    state.departments.get_departments_for_site.return_value = [NameOption(10, "Assembly")]
    state.users.get_active_users_for_site.return_value = [
        NameOption(101, "Alice"), NameOption(102, "Bob"),
    ]
    state.users.get_active_email_users.return_value = [
        UserEmailOption(101, "Alice", " alice@example.test "),
        UserEmailOption(102, "Bob", "bob@example.test"),
        UserEmailOption(103, "No Email", None),
        UserEmailOption(104, "Same Address", "ALICE@example.test"),
    ]
    state.types.get_active_service_types.return_value = [
        NameOption(1, "CMM Down"), NameOption(2, "Contracer Down"), NameOption(3, "Gaging"),
    ]
    state.machines.get_active_for_service_type.side_effect = lambda site, kind: [
        NameOption(kind * 10, "CMM A" if kind == 1 else "Contracer A"),
    ]
    state.probes.get_active_for_service_type.side_effect = lambda site, kind: [
        NameOption(kind * 100, "Probe A" if kind == 1 else "Tip A"),
    ]
    state.tickets.add.return_value = 456
    state.tickets.get.return_value = {"TicketNumber": "ST-2026-0042", "TicketName": "Machine issue"}
    state.sites.get_metrology_email_by_site_id.return_value = "metrology@example.test"
    for name, instance in (
        ("DepartmentList", state.departments), ("UserList", state.users),
        ("ServiceTypeList", state.types), ("MetrologyMachineList", state.machines),
        ("MetrologyProbeList", state.probes), ("ServiceTickets", state.tickets),
        ("Sites", state.sites), ("EmailService", state.email),
    ):
        monkeypatch.setattr(module, name, Mock(return_value=instance))
    monkeypatch.setattr("ui.dialogs.add_service_ticket.get_site_id", lambda: 7)
    monkeypatch.setattr("ui.dialogs.add_service_ticket.get_current_user", lambda: SimpleNamespace(
        id=101, department_id=10, is_active=1, employee_number="00123",
    ))
    monkeypatch.setattr(module.QMessageBox, "warning", state.warning)
    return state


@pytest.fixture
def add_ticket_dialog(qtbot, add_ticket_dependencies):
    dialog = AddServiceTicketDialog()
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def test_add_ticket_base_form_and_conditional_equipment(add_ticket_dialog, add_ticket_dependencies):
    dialog = add_ticket_dialog
    assert dialog.isModal()
    assert dialog.department_combo.currentData() == 10
    assert dialog.contact_combo.currentData() == 101
    assert dialog.due_date.date() == QDate.currentDate()
    add_ticket_dependencies.users.get_active_users_for_site.assert_called_once_with(7)
    assert dialog.machine_combo.isHidden() and dialog.part_number.isHidden()
    dialog.ticket_type_combo.setCurrentText("CMM Down")
    assert not dialog.machine_combo.isHidden()
    assert not dialog.operator_employee_number.isHidden()
    assert dialog.machine_label.text() == "CMM:"
    add_ticket_dependencies.machines.get_active_for_service_type.assert_called_once_with(7, 1)
    dialog.machine_combo.setCurrentIndex(1)
    dialog.broken_probe_combo.setCurrentIndex(1)
    dialog.ticket_type_combo.setCurrentText("Contracer Down")
    assert not dialog.machine_combo.isHidden()
    assert dialog.machine_label.text() == "Contracer:"
    assert dialog.broken_probe_label.text() == "Broken Tip:"
    assert dialog.part_number.isHidden()
    assert dialog.operator_name.isHidden()
    assert dialog.operator_employee_number.isHidden()
    assert dialog.machine_combo.currentData() is None
    assert dialog.broken_probe_combo.currentData() is None
    assert dialog.machine_combo.itemData(1) == 20
    assert dialog.broken_probe_combo.itemData(1) == 200
    add_ticket_dependencies.probes.get_active_for_service_type.assert_called_with(7, 2)
    assert (dialog.form.getWidgetPosition(dialog.ticket_type_combo)[0]
            < dialog.form.getWidgetPosition(dialog.machine_combo)[0]
            < dialog.form.getWidgetPosition(dialog.subject)[0])
    dialog.ticket_type_combo.setCurrentText("Gaging")
    assert dialog.machine_combo.isHidden() and dialog.broken_probe_combo.isHidden()


@pytest.mark.parametrize("ticket_type", ["CMM Down", "Contracer Down", "Gaging"])
def test_add_ticket_saves_only_applicable_fields(
        qtbot, add_ticket_dialog, add_ticket_dependencies, ticket_type):
    dialog = add_ticket_dialog
    # Leave CMM-only text populated to ensure switching types cannot persist it.
    dialog.part_number.setText(" PN-123 ")
    dialog.operator_name.setText(" Dana ")
    dialog.operator_employee_number.setText(" 00456 ")
    dialog.ticket_type_combo.setCurrentText(ticket_type)
    if ticket_type != "Gaging":
        dialog.machine_combo.setCurrentIndex(1)
        dialog.broken_probe_combo.setCurrentIndex(1)
    dialog.subject.setText(" Machine issue ")
    dialog.details.setPlainText(" Details\nSecond line ")
    dialog.due_date.setDate(QDate(2027, 1, 5))
    qtbot.mouseClick(
        dialog.buttons.button(QDialogButtonBox.StandardButton.Save), Qt.MouseButton.LeftButton,
    )
    cmm = ticket_type == "CMM Down"
    equipment = ticket_type != "Gaging"
    kind = {"CMM Down": 1, "Contracer Down": 2, "Gaging": 3}[ticket_type]
    add_ticket_dependencies.tickets.add.assert_called_once_with(
        SiteID=7, TicketName="Machine issue", TicketDetails="Details\nSecond line",
        InitiatorID=101, DepartmentID=10, TicketTypeID=kind,
        CMMDownID=kind * 10 if equipment else None,
        CMMDownPartNumber="PN-123" if cmm else None,
        CMMDownOperatorID="00456" if cmm else None,
        CMMDownOperatorName="Dana" if cmm else None,
        CMMDownBrokeProbeID=kind * 100 if equipment else None,
        DueDate=QDate(2027, 1, 5).toPyDate(), UpdatedBy="00123", CarbonCopyEmailList=None,
    )
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.ticket_id == 456
    add_ticket_dependencies.sites.get_metrology_email_by_site_id.assert_called_once_with(7)
    add_ticket_dependencies.email.send.assert_called_once_with(
        "NEW_SERVICE_TICKET", ticket_id=456, to=["metrology@example.test"], cc=[],
        subject="New Service Ticket ST-2026-0042: 'Machine issue'",
    )


@pytest.mark.parametrize("ticket_type", ["CMM Down", "Contracer Down", "Gaging"])
def test_add_ticket_missing_required_fields_do_not_save(
        add_ticket_dialog, add_ticket_dependencies, ticket_type):
    dialog = add_ticket_dialog
    dialog.ticket_type_combo.setCurrentText(ticket_type)
    dialog._save()
    add_ticket_dependencies.tickets.add.assert_not_called()
    warning = add_ticket_dependencies.warning.call_args.args[2]
    assert "Ticket Subject" in warning
    if ticket_type == "CMM Down":
        assert "Operator Employee Number" in warning
        assert "Part Number" in warning
    if ticket_type == "Contracer Down":
        assert "Contracer" in warning
        assert "Operator" not in warning
    assert dialog.result() == QDialog.DialogCode.Rejected


def test_add_ticket_optional_probe_and_empty_details(add_ticket_dialog, add_ticket_dependencies):
    dialog = add_ticket_dialog
    dialog.ticket_type_combo.setCurrentText("Contracer Down")
    dialog.machine_combo.setCurrentIndex(1)
    dialog.subject.setText("Tip issue")
    dialog._save()
    values = add_ticket_dependencies.tickets.add.call_args.kwargs
    assert values["CMMDownBrokeProbeID"] is None
    assert values["TicketDetails"] is None
    assert dialog.result() == QDialog.DialogCode.Accepted


@pytest.mark.parametrize("ticket_type, field, label", [
    ("Gaging", "department_combo", "Department"),
    ("Gaging", "contact_combo", "Contact Name"),
    ("Gaging", "due_date", "Due Date"),
    ("Gaging", "ticket_type_combo", "Ticket Type"),
    ("Gaging", "subject", "Ticket Subject"),
    ("CMM Down", "machine_combo", "CMM"),
    ("CMM Down", "part_number", "Part Number"),
    ("CMM Down", "operator_name", "Operator"),
    ("CMM Down", "operator_employee_number", "Operator Employee Number"),
    ("Contracer Down", "machine_combo", "Contracer"),
])
def test_add_ticket_each_required_field_blocks_save(
        add_ticket_dialog, add_ticket_dependencies, ticket_type, field, label):
    dialog = add_ticket_dialog
    dialog.ticket_type_combo.setCurrentText(ticket_type)
    if ticket_type != "Gaging":
        dialog.machine_combo.setCurrentIndex(1)
    dialog.subject.setText("Machine issue")
    dialog.part_number.setText("PN-123")
    dialog.operator_name.setText("Dana")
    dialog.operator_employee_number.setText("00456")
    widget = getattr(dialog, field)
    if isinstance(widget, QComboBox):
        widget.setCurrentIndex(0)
    elif field == "due_date":
        widget.findChild(QLineEdit).setText("")
    else:
        widget.setText("   ")
    dialog._save()
    add_ticket_dependencies.tickets.add.assert_not_called()
    assert add_ticket_dependencies.warning.call_args.args[2] == "Required fields: " + label
    assert dialog.result() == QDialog.DialogCode.Rejected


@pytest.mark.parametrize("length, saved", [(2000, True), (2001, False)])
def test_add_ticket_details_limit(add_ticket_dialog, add_ticket_dependencies, length, saved):
    dialog = add_ticket_dialog
    dialog.ticket_type_combo.setCurrentText("Gaging")
    dialog.subject.setText("Issue")
    dialog.details.setPlainText("x" * length)
    dialog._save()
    assert add_ticket_dependencies.tickets.add.called is saved
    assert (dialog.result() == QDialog.DialogCode.Accepted) is saved
    if not saved:
        assert "2,000" in add_ticket_dependencies.warning.call_args.args[2]


def test_add_ticket_cancel_never_writes(qtbot, add_ticket_dialog, add_ticket_dependencies):
    qtbot.mouseClick(
        add_ticket_dialog.buttons.button(QDialogButtonBox.StandardButton.Cancel),
        Qt.MouseButton.LeftButton,
    )
    add_ticket_dependencies.tickets.add.assert_not_called()
    assert add_ticket_dialog.result() == QDialog.DialogCode.Rejected


def test_add_ticket_database_error_keeps_form_open(
        add_ticket_dialog, add_ticket_dependencies, caplog):
    dialog = add_ticket_dialog
    dialog.ticket_type_combo.setCurrentText("Gaging")
    dialog.subject.setText("Issue")
    add_ticket_dependencies.tickets.add.side_effect = RuntimeError("Database unavailable")
    dialog._save()
    assert dialog.result() == QDialog.DialogCode.Rejected
    assert dialog.isVisible()
    assert dialog.subject.text() == "Issue"
    assert dialog.buttons.isEnabled()
    assert dialog.ticket_id is None
    assert "Unable to add service ticket" in caplog.text
    add_ticket_dependencies.warning.assert_called_once()
    add_ticket_dependencies.email.send.assert_not_called()
    add_ticket_dependencies.sites.get_metrology_email_by_site_id.assert_not_called()


def test_cc_rows_start_blank_and_can_be_added_and_removed(
        qtbot, add_ticket_dialog, add_ticket_dependencies):
    dialog = add_ticket_dialog
    assert len(dialog.cc_combos) == 1
    assert dialog.cc_combos[0].currentData() is None
    assert [dialog.cc_combos[0].itemText(i) for i in range(dialog.cc_combos[0].count())] == [
        "", "Alice", "Bob", "No Email", "Same Address",
    ]
    add_ticket_dependencies.users.get_active_email_users.assert_called_once_with()
    qtbot.mouseClick(dialog.add_cc_button, Qt.MouseButton.LeftButton)
    assert len(dialog.cc_combos) == 2
    first, second = dialog.cc_combos
    first.setCurrentIndex(first.findData(101))
    second.setCurrentIndex(second.findData(102))
    qtbot.mouseClick(first.parentWidget().findChild(QPushButton), Qt.MouseButton.LeftButton)
    assert dialog.cc_combos == [second]
    qtbot.mouseClick(second.parentWidget().findChild(QPushButton), Qt.MouseButton.LeftButton)
    assert len(dialog.cc_combos) == 1
    assert second.currentData() is None


def test_cc_list_is_persisted_and_sent_after_creation(qtbot, add_ticket_dialog, add_ticket_dependencies):
    dialog = add_ticket_dialog
    dialog.ticket_type_combo.setCurrentText("Gaging")
    dialog.subject.setText("Machine issue")
    for index, user_id in enumerate([101, 102, 104, None]):
        if index:
            qtbot.mouseClick(dialog.add_cc_button, Qt.MouseButton.LeftButton)
        dialog.cc_combos[index].setCurrentIndex(dialog.cc_combos[index].findData(user_id))
    calls = Mock()
    calls.attach_mock(add_ticket_dependencies.tickets.add, "create")
    calls.attach_mock(add_ticket_dependencies.tickets.get, "retrieve")
    calls.attach_mock(add_ticket_dependencies.sites.get_metrology_email_by_site_id, "site_email")
    calls.attach_mock(add_ticket_dependencies.email.send, "email")
    dialog._save()
    assert [call[0] for call in calls.mock_calls] == ["create", "retrieve", "site_email", "email"]
    add_ticket_dependencies.tickets.get.assert_called_once_with(456)
    assert add_ticket_dependencies.tickets.add.call_args.kwargs["CarbonCopyEmailList"] == (
        "alice@example.test;bob@example.test"
    )
    assert add_ticket_dependencies.email.send.call_args.kwargs["cc"] == [
        "alice@example.test", "bob@example.test",
    ]
    assert dialog.result() == QDialog.DialogCode.Accepted


def test_cc_user_without_email_blocks_creation(add_ticket_dialog, add_ticket_dependencies):
    dialog = add_ticket_dialog
    dialog.ticket_type_combo.setCurrentText("Gaging")
    dialog.subject.setText("Machine issue")
    dialog.cc_combos[0].setCurrentIndex(dialog.cc_combos[0].findData(103))
    dialog._save()
    add_ticket_dependencies.tickets.add.assert_not_called()
    add_ticket_dependencies.email.send.assert_not_called()
    assert "No Email does not have an email address" in add_ticket_dependencies.warning.call_args.args[2]


@pytest.mark.parametrize("length, saved", [(2000, True), (2001, False)])
def test_cc_list_length_limit(qtbot, add_ticket_dependencies, length, saved):
    options = []
    for i in range(10):
        address_length = 199 if i < 9 else length - 9 * 199 - 9
        address = f"{i}@" + ".".join(["a" * 50, "b" * 50, "c" * 50, "d" * (address_length - 160)]) + ".test"
        options.append(UserEmailOption(i + 1, f"Person {i}", address))
    add_ticket_dependencies.users.get_active_email_users.return_value = options
    dialog = AddServiceTicketDialog()
    qtbot.addWidget(dialog)
    dialog.ticket_type_combo.setCurrentText("Gaging")
    dialog.subject.setText("Machine issue")
    for index in range(10):
        if index:
            dialog._add_cc_row()
        dialog.cc_combos[index].setCurrentIndex(index + 1)
    assert len(";".join(dialog._cc_addresses())) == length
    dialog._save()
    assert add_ticket_dependencies.tickets.add.called is saved
    assert add_ticket_dependencies.email.send.called is saved
    if not saved:
        assert "Carbon Copy List must be 2,000" in add_ticket_dependencies.warning.call_args.args[2]


@pytest.mark.parametrize("failure", ["site", "render", "send"])
def test_notification_failure_does_not_duplicate_saved_ticket(
        add_ticket_dialog, add_ticket_dependencies, caplog, failure):
    dialog = add_ticket_dialog
    dialog.ticket_type_combo.setCurrentText("Gaging")
    dialog.subject.setText("Machine issue")
    if failure == "site":
        add_ticket_dependencies.sites.get_metrology_email_by_site_id.side_effect = ValueError("No address")
    else:
        add_ticket_dependencies.email.send.side_effect = RuntimeError(f"{failure} failed")
    dialog._save()
    assert dialog.ticket_id == 456
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert "Ticket 456 was saved" in add_ticket_dependencies.warning.call_args.args[2]
    assert "email notification failed" in caplog.text
    dialog._save()
    add_ticket_dependencies.tickets.add.assert_called_once()
    assert add_ticket_dependencies.email.send.call_count == (0 if failure == "site" else 1)


def test_ticket_email_renders_new_ticket_message(
        add_ticket_dialog, add_ticket_dependencies, monkeypatch):
    messages = Mock()
    messages.render.return_value = "<p>New ticket</p>"
    sender = Mock()
    service = EmailService(messages=messages, sender=sender)
    monkeypatch.setattr("ui.dialogs.add_service_ticket.EmailService", lambda: service)
    dialog = add_ticket_dialog
    dialog.ticket_type_combo.setCurrentText("Gaging")
    dialog.subject.setText("Machine issue")
    dialog._save()
    messages.render.assert_called_once_with("NEW_SERVICE_TICKET", ticket_id=456)
    sender.send.assert_called_once_with(
        to=["metrology@example.test"], cc=[], bcc=(),
        subject="New Service Ticket ST-2026-0042: 'Machine issue'",
        html_body="<p>New ticket</p>",
    )


def test_ticket_email_subject_uses_saved_number_and_subject(add_ticket_dialog, add_ticket_dependencies):
    dialog = add_ticket_dialog
    dialog.ticket_type_combo.setCurrentText("Gaging")
    dialog.subject.setText("Form subject")
    add_ticket_dependencies.tickets.get.return_value = {
        "TicketNumber": "S-9876", "TicketName": "Operator's machine",
    }
    dialog._save()
    add_ticket_dependencies.tickets.get.assert_called_once_with(456)
    assert add_ticket_dependencies.email.send.call_args.kwargs["subject"] == (
        "New Service Ticket S-9876: 'Operator's machine'"
    )


@pytest.mark.parametrize("ticket", [
    None,
    {"TicketNumber": None, "TicketName": "Machine issue"},
    {"TicketNumber": " ", "TicketName": "Machine issue"},
    {"TicketNumber": "ST-42", "TicketName": None},
])
def test_missing_saved_ticket_subject_data_reports_notification_failure(
        add_ticket_dialog, add_ticket_dependencies, ticket):
    dialog = add_ticket_dialog
    dialog.ticket_type_combo.setCurrentText("Gaging")
    dialog.subject.setText("Machine issue")
    add_ticket_dependencies.tickets.get.return_value = ticket
    dialog._save()
    add_ticket_dependencies.email.send.assert_not_called()
    assert "Ticket 456 was saved" in add_ticket_dependencies.warning.call_args.args[2]
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog._save()
    add_ticket_dependencies.tickets.add.assert_called_once()


def test_add_ticket_equipment_failure_blocks_save_and_allows_retry(
        add_ticket_dialog, add_ticket_dependencies, caplog):
    dialog = add_ticket_dialog
    add_ticket_dependencies.probes.get_active_for_service_type.side_effect = RuntimeError("Unavailable")
    dialog.ticket_type_combo.setCurrentText("CMM Down")
    assert not dialog.buttons.button(QDialogButtonBox.StandardButton.Save).isEnabled()
    assert dialog.machine_combo.currentData() is None
    dialog._save()
    add_ticket_dependencies.tickets.add.assert_not_called()
    assert "Unable to load service-ticket equipment" in caplog.text
    dialog.ticket_type_combo.setCurrentText("Gaging")
    assert dialog.buttons.button(QDialogButtonBox.StandardButton.Save).isEnabled()
    add_ticket_dependencies.probes.get_active_for_service_type.side_effect = None
    add_ticket_dependencies.probes.get_active_for_service_type.return_value = [NameOption(100, "Probe")]
    dialog.ticket_type_combo.setCurrentText("CMM Down")
    assert dialog.buttons.button(QDialogButtonBox.StandardButton.Save).isEnabled()
    assert dialog.broken_probe_combo.itemData(1) == 100


@pytest.mark.parametrize("user", [
    None,
    SimpleNamespace(is_active=0, employee_number="00123"),
    SimpleNamespace(is_active=1, employee_number=""),
])
def test_add_ticket_requires_current_audit_user(add_ticket_dependencies, monkeypatch, user):
    monkeypatch.setattr("ui.dialogs.add_service_ticket.get_current_user", lambda: user)
    with pytest.raises(ValueError, match="active current user"):
        AddServiceTicketDialog()
    add_ticket_dependencies.tickets.add.assert_not_called()


@pytest.mark.parametrize("accepted", [True, False])
def test_add_ticket_button_opens_dialog_and_refreshes_only_after_save(
        qtbot, ticket_page, ticket_database, monkeypatch, accepted):
    page = ticket_page
    page.go_to_page(2)
    page.ticket_name_filter.setText("existing filter")
    page.refresh_data()
    before = len(ticket_database.queries)
    dialog = Mock()
    dialog.exec.return_value = QDialog.DialogCode.Accepted if accepted else QDialog.DialogCode.Rejected
    factory = Mock(return_value=dialog)
    monkeypatch.setattr("ui.pages.service_tickets.AddServiceTicketDialog", factory)
    assert not page.add_ticket_button.icon().isNull()
    assert page.add_ticket_button.geometry().right() < page.show_completed_checkbox.geometry().left()
    qtbot.mouseClick(page.add_ticket_button, Qt.MouseButton.LeftButton)
    factory.assert_called_once_with(page)
    dialog.exec.assert_called_once_with()
    assert len(ticket_database.queries) == before + int(accepted)
    assert page.ticket_name_filter.text() == "existing filter"
    if accepted:
        assert page.current_page == 1


def test_add_ticket_load_error_is_reported(ticket_page, monkeypatch, caplog):
    from ui.pages import service_tickets as module

    monkeypatch.setattr("ui.pages.service_tickets.AddServiceTicketDialog", Mock(side_effect=RuntimeError("Unavailable")))
    warning = Mock()
    monkeypatch.setattr(module.QMessageBox, "warning", warning)
    ticket_page._add_service_ticket()
    warning.assert_called_once()
    assert "Unable to open Add Service Ticket" in caplog.text


def test_initial_query_and_filter_row(ticket_page, ticket_database):
    page = ticket_page
    request = ticket_database.queries[0]
    assert page.table.columnCount() == 12
    assert page.table.rowCount() == 2
    assert page.table.cellWidget(0, 0) is page.ticket_number_filter
    assert page.table.cellWidget(0, 1) is page.ticket_name_filter
    assert page.table.cellWidget(0, 2) is page.submitter_filter
    assert page.table.cellWidget(0, 3) is page.ticket_type_filter
    assert page.table.cellWidget(0, 4) is page.department_filter
    assert page.table.cellWidget(0, 6) is page.assignee_filter
    assert page.table.item(1, 0).text() == "42"
    assert page.table.item(1, 1).text() == "Dave's ticket"
    assert "goldenrod" in page.ticket_name_filter.styleSheet()
    assert request == {
        "site_id": 7, "show_completed": False, "ticket_number": "", "ticket_name": "",
        "department_id": None, "submitter_id": None, "ticket_type_id": None,
        "assignee_id": None, "unassigned": False,
        "exclude_gaging": False, "sort_column": 0,
        "descending": True, "page": 1, "page_size": 25,
    }
    assert page.summary_label.text() == "Showing 1-25 of 63"
    assert page.table.horizontalHeader().sortIndicatorOrder() == Qt.SortOrder.DescendingOrder


def test_footer_centers_pagination(ticket_page, qtbot):
    page = ticket_page

    def check_layout():
        left = page.first_button.mapTo(page, page.first_button.rect().topLeft()).x()
        combo = page.pagination.page_size_combo
        right = combo.mapTo(page, combo.rect().topRight()).x()
        assert abs((left + right) / 2 - page.width() / 2) <= 3

    check_layout()
    page.resize(1400, 650)
    qtbot.wait(20)
    check_layout()
    page.pagination.page_size_combo.setCurrentText("100")
    qtbot.wait(20)
    check_layout()


@pytest.mark.parametrize("column", range(12))
def test_each_header_sorts_in_both_directions(qtbot, ticket_page, ticket_database, column):
    page = ticket_page
    click_header(qtbot, page, column)
    assert page.sort_order == Qt.SortOrder.AscendingOrder
    assert page.table.horizontalHeader().sortIndicatorSection() == column
    assert page.table.horizontalHeader().sortIndicatorOrder() == Qt.SortOrder.AscendingOrder
    assert ticket_database.queries[-1]["sort_column"] == column
    assert not ticket_database.queries[-1]["descending"]
    click_header(qtbot, page, column)
    assert page.sort_order == Qt.SortOrder.DescendingOrder
    assert ticket_database.queries[-1]["sort_column"] == column
    assert ticket_database.queries[-1]["descending"]


def test_switching_sort_columns_uses_defaults_and_resets_page(qtbot, ticket_page, ticket_database):
    ticket_page.go_to_page(2)
    click_header(qtbot, ticket_page, 1)
    assert ticket_page.current_page == 1
    assert ticket_page.sort_order == Qt.SortOrder.AscendingOrder
    assert ticket_database.queries[-1]["sort_column"] == 1
    assert ticket_database.queries[-1]["page"] == 1
    ticket_page.go_to_page(2)
    click_header(qtbot, ticket_page, 0)
    assert ticket_page.current_page == 1
    assert ticket_page.sort_order == Qt.SortOrder.DescendingOrder
    assert ticket_page.table.horizontalHeader().sortIndicatorSection() == 0
    assert ticket_page.table.horizontalHeader().sortIndicatorOrder() == Qt.SortOrder.DescendingOrder
    assert ticket_database.queries[-1]["sort_column"] == 0
    assert ticket_database.queries[-1]["descending"]
    assert ticket_database.queries[-1]["page"] == 1
    click_header(qtbot, ticket_page, 0)
    assert ticket_page.sort_order == Qt.SortOrder.AscendingOrder
    assert not ticket_database.queries[-1]["descending"]
    click_header(qtbot, ticket_page, 1)
    click_header(qtbot, ticket_page, 0)
    assert ticket_page.sort_order == Qt.SortOrder.DescendingOrder
    assert ticket_database.queries[-1]["descending"]


def test_filters_are_debounced_parameterized_and_survive_refresh(qtbot, ticket_page, ticket_database):
    page = ticket_page
    page.go_to_page(2)
    before = len(ticket_database.queries)
    page.ticket_number_filter.setText("12%_[\\")
    page.ticket_name_filter.setText("dAvE")
    assert page.current_page == 1
    qtbot.waitUntil(lambda: len(ticket_database.queries) == before + 1, timeout=1500)
    request = ticket_database.queries[-1]
    assert request["ticket_number"] == "12%_[\\"
    assert request["ticket_name"] == "dAvE"
    assert page.table.cellWidget(0, 1).text() == "dAvE"
    page.show_completed_checkbox.setChecked(True)
    assert ticket_database.queries[-1]["show_completed"]
    assert ticket_database.queries[-1]["ticket_number"] == request["ticket_number"]


def test_clearing_filter_removes_predicate(qtbot, ticket_page, ticket_database):
    page = ticket_page
    page.ticket_name_filter.setText("test")
    page.refresh_data()
    page.ticket_name_filter.clear()
    page.refresh_data()
    assert ticket_database.queries[-1]["ticket_name"] == ""


@pytest.mark.parametrize(("field_name", "query_name"), [
    ("ticket_number_filter", "ticket_number"),
    ("ticket_name_filter", "ticket_name"),
])
def test_filter_double_click_clears_and_refreshes(qtbot, ticket_page, ticket_database, field_name, query_name):
    field = getattr(ticket_page, field_name)
    other_name = "ticket_name" if query_name == "ticket_number" else "ticket_number"
    other_field = getattr(ticket_page, f"{other_name}_filter")
    other_field.setText("keep")
    field.setText("test")
    ticket_page.refresh_data()
    assert ticket_database.queries[-1][query_name] == "test"
    ticket_page.go_to_page(2)
    qtbot.mouseDClick(field, Qt.MouseButton.LeftButton)
    assert field.text() == ""
    assert other_field.text() == "keep"
    assert ticket_page.current_page == 1
    qtbot.waitUntil(lambda: ticket_database.queries[-1][query_name] == "", timeout=1500)
    assert ticket_database.queries[-1]["page"] == 1
    assert ticket_database.queries[-1][other_name] == "keep"


def test_exclude_gaging_refreshes_and_resets_page(ticket_page, ticket_database):
    page = ticket_page
    assert page.exclude_gaging_checkbox.text() == "Exclude Gaging"
    assert not page.exclude_gaging_checkbox.isChecked()
    page.go_to_page(2)
    page.exclude_gaging_checkbox.setChecked(True)
    assert page.current_page == 1
    assert ticket_database.queries[-1]["exclude_gaging"] is True
    page.show_completed_checkbox.setChecked(True)
    assert ticket_database.queries[-1]["exclude_gaging"] is True
    assert ticket_database.queries[-1]["show_completed"] is True
    page.exclude_gaging_checkbox.setChecked(False)
    assert ticket_database.queries[-1]["exclude_gaging"] is False


def test_ticket_type_filter_and_site_change(qtbot, ticket_page, ticket_database, monkeypatch):
    page = ticket_page
    assert [page.ticket_type_filter.itemText(i) for i in range(page.ticket_type_filter.count())] == [
        "", "CMM Down", "Gaging",
    ]
    page.go_to_page(2)
    page.ticket_type_filter.setCurrentIndex(2)
    assert page.current_page == 1
    qtbot.waitUntil(lambda: ticket_database.queries[-1]["ticket_type_id"] == 3, timeout=1500)
    page.exclude_gaging_checkbox.setChecked(True)
    assert ticket_database.queries[-1]["ticket_type_id"] == 3
    assert ticket_database.queries[-1]["exclude_gaging"] is True
    monkeypatch.setattr("ui.pages.service_tickets.get_site_id", lambda: 8)
    page.refresh_data()
    assert page.ticket_type_filter.currentData() == 3
    assert page.ticket_type_filter.count() == 3
    assert ticket_database.queries[-1]["ticket_type_id"] == 3
    page.ticket_type_filter.setCurrentIndex(0)
    page.refresh_data()
    assert ticket_database.queries[-1]["ticket_type_id"] is None


def test_submitter_filter_and_site_change(qtbot, ticket_page, ticket_database, monkeypatch):
    page = ticket_page
    assert [page.submitter_filter.itemText(i) for i in range(page.submitter_filter.count())] == [
        "", "Alice", "Bob",
    ]
    page.go_to_page(2)
    page.submitter_filter.setCurrentIndex(2)
    assert page.current_page == 1
    qtbot.waitUntil(lambda: ticket_database.queries[-1]["submitter_id"] == 102, timeout=1500)
    page.refresh_data()
    assert page.submitter_filter.currentData() == 102
    page.submitter_filter.setCurrentIndex(0)
    page.refresh_data()
    assert ticket_database.queries[-1]["submitter_id"] is None
    page.submitter_filter.setCurrentIndex(1)
    monkeypatch.setattr("ui.pages.service_tickets.get_site_id", lambda: 8)
    page.refresh_data()
    assert [page.submitter_filter.itemText(i) for i in range(page.submitter_filter.count())] == [
        "", "Carol",
    ]
    assert page.submitter_filter.currentData() is None
    assert ticket_database.queries[-1]["submitter_id"] is None
    assert ticket_database.queries[-1]["site_id"] == 8


def test_assignee_filter_and_site_change(qtbot, ticket_page, ticket_database, monkeypatch):
    page = ticket_page
    assert [page.assignee_filter.itemText(i) for i in range(page.assignee_filter.count())] == [
        "", "Unassigned", "Alpha, Bea", "Zulu, Amy",
    ]
    page.go_to_page(2)
    page.assignee_filter.setCurrentIndex(1)
    assert page.current_page == 1
    qtbot.waitUntil(lambda: ticket_database.queries[-1]["unassigned"], timeout=1500)
    assert ticket_database.queries[-1]["assignee_id"] is None
    page.assignee_filter.setCurrentIndex(3)
    page.refresh_data()
    assert ticket_database.queries[-1]["assignee_id"] == 200
    assert ticket_database.queries[-1]["unassigned"] is False
    monkeypatch.setattr("ui.pages.service_tickets.get_site_id", lambda: 8)
    page.refresh_data()
    assert page.assignee_filter.currentData() == 200
    assert page.assignee_filter.count() == 4
    assert ticket_database.queries[-1]["assignee_id"] == 200
    page.assignee_filter.setCurrentIndex(0)
    page.refresh_data()
    assert ticket_database.queries[-1]["assignee_id"] is None
    assert ticket_database.queries[-1]["unassigned"] is False


def test_department_filter_and_site_change(qtbot, ticket_page, ticket_database, monkeypatch):
    page = ticket_page
    assert [page.department_filter.itemText(i) for i in range(page.department_filter.count())] == [
        "", "Assembly", "Weld",
    ]
    page.go_to_page(2)
    page.department_filter.setCurrentIndex(2)
    assert page.current_page == 1
    qtbot.waitUntil(lambda: ticket_database.queries[-1]["department_id"] == 20, timeout=1500)
    page.refresh_data()
    assert page.department_filter.currentData() == 20
    page.department_filter.setCurrentIndex(0)
    page.refresh_data()
    assert page.department_filter.currentText() == ""
    assert ticket_database.queries[-1]["department_id"] is None
    page.department_filter.setCurrentIndex(1)
    monkeypatch.setattr("ui.pages.service_tickets.get_site_id", lambda: 8)
    page.refresh_data()
    assert page.department_filter.currentData() is None
    assert page.department_filter.currentText() == ""
    assert page.department_filter.itemText(1) == "Other"
    assert ticket_database.queries[-1]["site_id"] == 8
    assert ticket_database.queries[-1]["department_id"] is None


def test_pagination_boundaries_and_page_size(ticket_page, ticket_database):
    page = ticket_page
    assert [button.text() for button in page.page_buttons] == ["1", "2", "3"]
    assert not page.previous_button.isEnabled()
    page.next_button.click()
    assert page.current_page == 2
    assert ticket_database.queries[-1]["page"] == 2
    page.last_button.click()
    assert page.current_page == 3
    assert page.summary_label.text() == "Showing 51-63 of 63"
    assert not page.next_button.isEnabled()
    page.go_to_page(999)
    assert page.current_page == 3
    page.go_to_page(-5)
    assert page.current_page == 1
    page.next_button.click()
    page.pagination.page_size_combo.setCurrentText("50")
    assert page.current_page == 1
    assert ticket_database.queries[-1]["page"] == 1
    assert ticket_database.queries[-1]["page_size"] == 50
    assert [button.text() for button in page.page_buttons] == ["1", "2"]


def test_empty_results_and_page_clamping(ticket_page, ticket_database):
    page = ticket_page
    page.go_to_last_page()
    ticket_database.count = 0
    ticket_database.records = []
    page.refresh_data()
    assert page.current_page == 1
    assert page.table.rowCount() == 1
    assert page.summary_label.text() == "Showing 0-0 of 0"
    assert not page.next_button.isEnabled()
    assert not page.previous_button.isEnabled()


@pytest.fixture
def edit_ticket_dependencies(monkeypatch):
    from ui.dialogs import edit_service_ticket as module

    state = SimpleNamespace(tickets=Mock(), notes=Mock(), users=Mock(), statuses=Mock(), warning=Mock(),
                            email=Mock(), reorder=Mock())
    monkeypatch.setattr("ui.dialogs.edit_service_ticket.send_service_ticket_email", state.email)
    monkeypatch.setattr("ui.dialogs.edit_service_ticket.send_probe_reorder_email", state.reorder)
    state.ticket = {
        "ID": 42, "TicketNumber": "S-12345", "DepartmentName": "Metrology",
        "InitiatorFullName": "Jeff Whitney", "CarbonCopyEmailList": "jeff@example.test",
        "DueDate": datetime(2026, 12, 29).date(), "ServiceType": "Gaging",
        "TicketName": "Machine issue", "TicketDetails": "Details",
        "StatusID": 2, "ServiceStatus": "Work In Progress", "AssignedToID": 101,
        "AssignedToName": "Alice",
    }
    state.tickets.get_edit_record.return_value = state.ticket
    state.tickets.get_notes.return_value = []
    state.tickets.get_history.return_value = []
    state.users.get_active_metrology_users.return_value = [
        NameOption(101, "Alice"), NameOption(102, "Bob"),
    ]
    state.statuses.get_active_service_statuses.return_value = [
        NameOption(1, "Awaiting Dispatch"), NameOption(2, "Work In Progress"),
        NameOption(3, "Waiting"), NameOption(5, "Complete"), NameOption(6, "Cancelled"),
    ]
    monkeypatch.setattr("ui.dialogs.edit_service_ticket.ServiceTickets", Mock(return_value=state.tickets))
    monkeypatch.setattr("ui.dialogs.edit_service_ticket.ServiceTicketNotes", Mock(return_value=state.notes))
    monkeypatch.setattr("ui.dialogs.edit_service_ticket.UserList", Mock(return_value=state.users))
    monkeypatch.setattr("ui.dialogs.edit_service_ticket.ServiceStatusList", Mock(return_value=state.statuses))
    monkeypatch.setattr("ui.dialogs.edit_service_ticket.get_current_user", lambda: SimpleNamespace(
        is_active=1, employee_number="00123", user_type_id=1,
    ))
    monkeypatch.setattr(module.QMessageBox, "warning", state.warning)
    return state


@pytest.fixture
def edit_ticket_dialog(qtbot, edit_ticket_dependencies):
    from ui.dialogs.edit_service_ticket import EditServiceTicketDialog

    dialog = EditServiceTicketDialog(42)
    qtbot.addWidget(dialog)
    return dialog


def test_edit_ticket_history_sections_resize_dialog(qtbot, edit_ticket_dialog):
    dialog = edit_ticket_dialog
    dialog.show()
    qtbot.waitExposed(dialog)
    tables = (dialog.note_history, dialog.ticket_history)
    assert all(table.isHidden() for table in tables)
    collapsed = dialog.height()
    subject_top = dialog.subject.y()
    toggles = [
        button for button in dialog.findChildren(QToolButton)
        if isinstance(button, QToolButton) and button.isCheckable()
    ]
    for table, toggle in zip(tables, toggles, strict=True):
        before = dialog.height()
        toggle.click()
        assert not table.isHidden()
        assert dialog.height() - before >= table.height()
    assert dialog.subject.y() == subject_top
    for toggle in toggles:
        toggle.click()
    assert dialog.height() == collapsed


def test_edit_ticket_permissions_and_readonly_fields(edit_ticket_dialog):
    dialog = edit_ticket_dialog
    assert dialog.ticket_number.isReadOnly()
    assert dialog.department.isReadOnly()
    assert dialog.due_date.isReadOnly()
    assert dialog.subject.isReadOnly() is False
    assert dialog.details.isReadOnly() is False
    assert dialog.status_combo.isEnabled()
    assert dialog.assignee_combo.isEnabled()
    assert dialog.assignee_combo.findData(None) == -1
    assert dialog.status_combo.findData(1) == -1


@pytest.mark.parametrize("user_type_id", [3, None])
def test_edit_ticket_restricts_status_and_assignee_for_nonmetrology(
        qtbot, edit_ticket_dependencies, monkeypatch, user_type_id):
    from ui.dialogs import edit_service_ticket as module

    monkeypatch.setattr("ui.dialogs.edit_service_ticket.get_current_user", lambda: SimpleNamespace(
        is_active=1, employee_number="00123", user_type_id=user_type_id,
    ))
    dialog = module.EditServiceTicketDialog(42)
    qtbot.addWidget(dialog)
    assert not dialog.status_combo.isEnabled()
    assert not dialog.assignee_combo.isEnabled()
    assert dialog.add_note_button.isEnabled()
    assert not dialog.subject.isReadOnly()


@pytest.mark.parametrize("failure", [False, True])
def test_nonmetrology_user_can_add_notes_and_retry(
        qtbot, edit_ticket_dependencies, monkeypatch, failure):
    from ui.dialogs import edit_service_ticket as module

    monkeypatch.setattr("ui.dialogs.edit_service_ticket.get_current_user", lambda: SimpleNamespace(
        is_active=1, employee_number="00123", user_type_id=3,
    ))
    prompt = Mock()
    prompt.exec.return_value = QDialog.DialogCode.Accepted
    prompt.note.toPlainText.return_value = "New note"
    monkeypatch.setattr("ui.dialogs.edit_service_ticket.TicketTextDialog", Mock(return_value=prompt))
    if failure:
        edit_ticket_dependencies.notes.add.side_effect = RuntimeError("Save failed")
    dialog = module.EditServiceTicketDialog(42)
    qtbot.addWidget(dialog)
    dialog.add_note_button.click()
    edit_ticket_dependencies.notes.add.assert_called_once_with(
        ticket_id=42, task_note="New note", update_employee_number="00123",
    )
    assert dialog.add_note_button.isEnabled()
    if failure:
        edit_ticket_dependencies.warning.assert_called_once()
        edit_ticket_dependencies.email.assert_not_called()
    else:
        edit_ticket_dependencies.email.assert_called_once()


@pytest.mark.parametrize("field,new_id", [("status_combo", 3), ("assignee_combo", 102)])
def test_nonmetrology_user_cannot_save_changed_status_or_assignee(
        qtbot, edit_ticket_dependencies, monkeypatch, field, new_id):
    from ui.dialogs import edit_service_ticket as module

    monkeypatch.setattr("ui.dialogs.edit_service_ticket.get_current_user", lambda: SimpleNamespace(
        is_active=1, employee_number="00123", user_type_id=3,
    ))
    dialog = module.EditServiceTicketDialog(42)
    qtbot.addWidget(dialog)
    combo = getattr(dialog, field)
    combo.setCurrentIndex(combo.findData(new_id))
    dialog._save()
    edit_ticket_dependencies.tickets.update.assert_not_called()
    assert "Only metrology users" in edit_ticket_dependencies.warning.call_args.args[2]


def test_nonmetrology_user_can_save_subject_without_changing_status_or_assignee(
        qtbot, edit_ticket_dependencies, monkeypatch):
    from ui.dialogs import edit_service_ticket as module

    monkeypatch.setattr("ui.dialogs.edit_service_ticket.get_current_user", lambda: SimpleNamespace(
        is_active=1, employee_number="00123", user_type_id=3,
    ))
    dialog = module.EditServiceTicketDialog(42)
    qtbot.addWidget(dialog)
    dialog.subject.setText("Changed")
    dialog._save()
    values = edit_ticket_dependencies.tickets.update.call_args.kwargs
    assert values["TicketName"] == "Changed"
    assert values["StatusID"] == 2
    assert values["AssigneeID"] == 101


@pytest.mark.parametrize("user_type_id", [1, 2])
def test_metrology_user_can_change_status_and_assignee(
        qtbot, edit_ticket_dependencies, monkeypatch, user_type_id):
    from ui.dialogs import edit_service_ticket as module

    monkeypatch.setattr("ui.dialogs.edit_service_ticket.get_current_user", lambda: SimpleNamespace(
        is_active=1, employee_number="00123", user_type_id=user_type_id,
    ))
    dialog = module.EditServiceTicketDialog(42)
    qtbot.addWidget(dialog)
    dialog.status_combo.setCurrentIndex(dialog.status_combo.findData(3))
    dialog.assignee_combo.setCurrentIndex(dialog.assignee_combo.findData(102))
    dialog._save()
    values = edit_ticket_dependencies.tickets.update.call_args.kwargs
    assert values["StatusID"] == 3
    assert values["AssigneeID"] == 102


def test_edit_ticket_closed_status_disables_all_editing(qtbot, edit_ticket_dependencies):
    from ui.dialogs.edit_service_ticket import EditServiceTicketDialog

    edit_ticket_dependencies.ticket["ServiceStatus"] = "Cancelled"
    edit_ticket_dependencies.ticket["StatusID"] = 6
    dialog = EditServiceTicketDialog(42)
    qtbot.addWidget(dialog)
    assert dialog.subject.isReadOnly()
    assert dialog.details.isReadOnly()
    assert not dialog.status_combo.isEnabled()
    assert not dialog.assignee_combo.isEnabled()
    assert not dialog.add_note_button.isEnabled()
    assert not dialog.buttons.button(QDialogButtonBox.StandardButton.Save).isEnabled()


def test_edit_ticket_requires_assignee_when_changing_status(
        edit_ticket_dialog, edit_ticket_dependencies):
    dialog = edit_ticket_dialog
    dialog.status_combo.setCurrentIndex(dialog.status_combo.findData(3))
    dialog.assignee_combo.setCurrentIndex(-1)
    dialog._save()
    edit_ticket_dependencies.warning.assert_called_once()
    assert "assignee is required" in edit_ticket_dependencies.warning.call_args.args[2]
    edit_ticket_dependencies.tickets.update.assert_not_called()


def test_edit_ticket_add_note_refreshes_note_history(
        edit_ticket_dialog, edit_ticket_dependencies, monkeypatch):
    prompt = Mock()
    prompt.exec.return_value = QDialog.DialogCode.Accepted
    prompt.note.toPlainText.return_value = "New note"
    monkeypatch.setattr("ui.dialogs.edit_service_ticket.TicketTextDialog", Mock(return_value=prompt))
    edit_ticket_dependencies.tickets.get_notes.return_value = [{"TaskNote": "New note"}]
    edit_ticket_dialog.add_note_button.click()
    edit_ticket_dependencies.notes.add.assert_called_once_with(
        ticket_id=42, task_note="New note", update_employee_number="00123",
    )
    assert edit_ticket_dialog.note_history.item(0, 2).text() == "New note"
    edit_ticket_dependencies.email.assert_called_once_with(
        "ADD_SERVICE_NOTE", edit_ticket_dependencies.ticket,
        subject="Ticket S-12345 Updated. (New Note)",
        note_id=edit_ticket_dependencies.notes.add.return_value,
    )


@pytest.mark.parametrize("status_id,action", [
    (2, "has been updated"), (3, "has been set to 'Waiting'"),
    (5, "has been completed"), (6, "has been cancelled"),
])
def test_edit_ticket_save_emails_with_status_subject(
        edit_ticket_dialog, edit_ticket_dependencies, monkeypatch, status_id, action):
    prompt = Mock()
    prompt.exec.return_value = QDialog.DialogCode.Accepted
    prompt.note.toPlainText.return_value = "Reason"
    monkeypatch.setattr("ui.dialogs.edit_service_ticket.TicketTextDialog", Mock(return_value=prompt))
    edit_ticket_dialog.subject.setText("Changed")
    edit_ticket_dialog.status_combo.setCurrentIndex(edit_ticket_dialog.status_combo.findData(status_id))
    edit_ticket_dialog._save()
    edit_ticket_dependencies.email.assert_called_once_with(
        "UPDATE_SERVICE_TICKET", edit_ticket_dependencies.ticket,
        subject=f"Ticket 'S-12345' {action}.",
    )


@pytest.mark.parametrize("accepted", [True, False])
def test_edit_ticket_completion_records_replaced_probes(
        edit_ticket_dialog, edit_ticket_dependencies, monkeypatch, accepted):
    edit_ticket_dependencies.ticket.update(
        ServiceType="CMM Down", SiteID=1, TicketTypeID=1, CMMDownBrokenProbeID=8, ProbeName="Old tip",
    )
    probes = Mock()
    probes.get_active_for_service_type.return_value = [NameOption(7, "Ruby")]
    monkeypatch.setattr("ui.dialogs.edit_service_ticket.MetrologyProbeList", Mock(return_value=probes))

    def fill(prompt):
        assert [(c.currentData(), q.value()) for c, q in prompt.probe_rows] == [(8, 1)]
        for quantity in (2, 3):
            prompt.add_probe_link.linkActivated.emit("#add")
            combo, spin = prompt.probe_rows[-1]
            combo.setCurrentIndex(combo.findData(7))
            spin.setValue(quantity)
        prompt.add_probe_row()
        return QDialog.DialogCode.Accepted if accepted else QDialog.DialogCode.Rejected

    monkeypatch.setattr("ui.dialogs.edit_service_ticket.ProbeCompletionDialog.exec", fill)
    edit_ticket_dialog.status_combo.setCurrentIndex(edit_ticket_dialog.status_combo.findData(5))
    edit_ticket_dialog._save()
    update = edit_ticket_dependencies.tickets.update
    if accepted:
        assert update.call_args.kwargs["BrokenProbes"] == [(8, 1), (7, 5)]
        edit_ticket_dependencies.reorder.assert_called_once_with(1, [8, 7])
    else:
        update.assert_not_called()
        edit_ticket_dependencies.reorder.assert_not_called()


def test_edit_ticket_unchanged_save_sends_no_email(edit_ticket_dialog, edit_ticket_dependencies):
    edit_ticket_dialog._save()
    edit_ticket_dependencies.tickets.update.assert_called_once()
    edit_ticket_dependencies.email.assert_not_called()


@pytest.mark.parametrize("department,to", [
    ("Molding", ["met@x.test", "lead@x.test"]), ("Metrology", ["met@x.test"]),
])
def test_ticket_email_recipients(monkeypatch, department, to):
    from lib import ticket_notifications as module

    sites, departments, service = Mock(), Mock(), Mock()
    sites.get_metrology_email_by_site_id.return_value = "met@x.test"
    departments.get.return_value = {"DepartmentName": department, "CellLeadCCList": "lead@x.test; MET@x.test"}
    monkeypatch.setattr("lib.ticket_notifications.Sites", Mock(return_value=sites))
    monkeypatch.setattr("lib.ticket_notifications.Departments", Mock(return_value=departments))
    monkeypatch.setattr("lib.ticket_notifications.EmailService", Mock(return_value=service))
    module.send_service_ticket_email(
        "UPDATE_SERVICE_TICKET",
        {"ID": 42, "SiteID": 1, "DepartmentID": 3, "CarbonCopyEmailList": "cc@x.test;met@x.test"},
        subject="Subject",
    )
    service.send.assert_called_once_with(
        "UPDATE_SERVICE_TICKET", ticket_id=42, to=to, cc=["cc@x.test"], subject="Subject",
    )


def test_edit_ticket_prompts_optional_completion_note(
        edit_ticket_dialog, edit_ticket_dependencies, monkeypatch):
    prompt = Mock()
    prompt.exec.return_value = QDialog.DialogCode.Accepted
    prompt.note.toPlainText.return_value = "  "
    factory = Mock(return_value=prompt)
    monkeypatch.setattr("ui.dialogs.edit_service_ticket.TicketTextDialog", factory)
    edit_ticket_dialog.status_combo.setCurrentIndex(edit_ticket_dialog.status_combo.findData(5))
    edit_ticket_dialog._save()
    factory.assert_called_once_with("Add Completion Note", "Note:", required=False, parent=edit_ticket_dialog)
    assert edit_ticket_dependencies.tickets.update.call_args.kwargs["StatusNote"] is None
    assert edit_ticket_dialog.result() == QDialog.DialogCode.Accepted


def test_edit_ticket_cancellation_requires_reason(
        qtbot, edit_ticket_dependencies, monkeypatch):
    from ui.dialogs import edit_service_ticket as module

    dialog = module.TicketTextDialog("Add Cancellation Reason", "Reason:", required=True)
    qtbot.addWidget(dialog)
    monkeypatch.setattr(module.QMessageBox, "warning", edit_ticket_dependencies.warning)
    dialog._accept_if_valid()
    assert dialog.result() == QDialog.DialogCode.Rejected
    edit_ticket_dependencies.warning.assert_called_once()


def test_ticket_row_double_click_opens_edit_dialog(
        ticket_page, ticket_database, monkeypatch):
    dialog = Mock()
    dialog.exec.return_value = QDialog.DialogCode.Accepted
    factory = Mock(return_value=dialog)
    monkeypatch.setattr("ui.pages.service_tickets.EditServiceTicketDialog", factory)
    ticket_page.table.item(1, 0).setData(Qt.ItemDataRole.UserRole, 42)
    ticket_page.table.cellDoubleClicked.emit(1, 0)
    factory.assert_called_once_with(42, ticket_page)
    dialog.exec.assert_called_once_with()
    assert len(ticket_database.queries) == 2


def test_reload_keeps_page_and_selection(ticket_page, ticket_database):
    ticket_database.records = [{"ID": 42, "TicketNumber": 42}]
    ticket_page.go_to_page(2)
    ticket_page.table.selectRow(1)
    before = len(ticket_database.queries)
    ticket_page.reload()
    assert len(ticket_database.queries) == before + 1
    assert ticket_database.queries[-1]["page"] == 2
    assert [index.row() for index in ticket_page.table.selectionModel().selectedRows()] == [1]


def test_query_failure_keeps_filters_available(ticket_page, ticket_database, caplog):
    ticket_database.error = RuntimeError("database unavailable")
    ticket_page.ticket_name_filter.setText("Dave")
    ticket_page.refresh_data()
    assert ticket_page.summary_label.text() == "Unable to load data"
    assert ticket_page.table.rowCount() == 1
    assert ticket_page.ticket_name_filter.text() == "Dave"
    assert "Unable to load service tickets" in caplog.text


def test_display_fallbacks_dates_and_uniform_row_heights(ticket_page, qtbot):
    ticket_page._populate_table([
        {"InitiatorDisplayName": "Submitter", "LastUpdatedByDisplayName": "Updater",
         "DueDate": datetime(2026, 12, 28, 14, 30), "TicketName": "Long name " * 100},
        {"InitiatorFullName": "Full name", "LastUpdatedByFullName": "Full updater"},
    ])
    qtbot.wait(10)
    table = ticket_page.table
    assert table.item(1, 2).text() == "Submitter"
    assert table.item(1, 10).text() == "Updater"
    assert table.item(1, 8).text() == "12/28/2026 02:30 PM"
    assert table.item(2, 2).text() == "Full name"
    assert table.item(2, 10).text() == "Full updater"
    assert table.rowHeight(0) == table.rowHeight(1) == table.rowHeight(2)
    assert table.item(1, 1).toolTip() == "Long name " * 100


def test_columns_cannot_be_manually_resized_and_fit_viewport(ticket_page, qtbot):
    table = ticket_page.table
    header = table.horizontalHeader()
    qtbot.wait(20)
    assert all(header.sectionResizeMode(i) == QHeaderView.ResizeMode.Fixed for i in range(header.count()))
    before = header.sectionSize(0)
    boundary = header.sectionViewportPosition(0) + before
    qtbot.mousePress(header.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(boundary - 1, header.height() // 2))
    qtbot.mouseMove(header.viewport(), QPoint(boundary + 20, header.height() // 2))
    qtbot.mouseRelease(header.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(boundary + 20, header.height() // 2))
    assert header.sectionSize(0) == before
    assert sum(header.sectionSize(i) for i in range(header.count())) <= table.viewport().width()
    ticket_page.resize(800, 650)
    qtbot.wait(20)
    assert sum(header.sectionSize(i) for i in range(header.count())) <= table.viewport().width()
