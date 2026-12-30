from datetime import date
from unittest.mock import MagicMock, Mock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects import mssql

from data import database, repositories, schema
from data.email_messages import EmailMessages
from data.metrology_equipment import MetrologyProbes
from data.service_tickets import ServiceTicketList
from data.users import UserList
from lib.db import DatabaseConnection


def fake_engine():
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    transaction = engine.begin.return_value.__enter__.return_value
    return engine, connection, transaction


def compile_sql(statement):
    dialect = mssql.dialect()
    dialect._supports_offset_fetch = True
    return statement.compile(dialect=dialect, compile_kwargs={"render_postcompile": True})


def test_repository_queries_are_parameterized_and_validate_fields():
    engine, connection, _ = fake_engine()
    connection.execute.return_value.mappings.return_value = [{"ID": 3, "TaskName": "O'Reilly"}]
    result = UserList(engine).list(FName="O'Reilly", UserTypeID=5)
    assert result == [{"ID": 3, "TaskName": "O'Reilly"}]
    compiled = compile_sql(connection.execute.call_args.args[0])
    assert "O'Reilly" not in str(compiled)
    assert set(compiled.params.values()) == {"O'Reilly", 5}
    assert "dbo.[tblUser]" in str(compiled)
    with pytest.raises(ValueError, match="Unknown"):
        UserList(engine).list(**{"ID; DROP TABLE tblUser": 1})
    assert connection.execute.call_count == 1


def test_get_returns_none_for_missing_record():
    engine, connection, _ = fake_engine()
    connection.execute.return_value.mappings.return_value.one_or_none.return_value = None
    assert repositories.Tasks(engine).get(10) is None


def test_paginated_user_query_compiles_for_sql_server():
    engine, connection, _ = fake_engine()
    count = Mock()
    count.scalar_one.return_value = 10
    rows = Mock()
    rows.mappings.return_value = []
    connection.execute.side_effect = [count, rows]
    UserList(engine).page(page=2, page_size=3, sort_by="LName", UserTypeID=1)
    count_query = compile_sql(connection.execute.call_args_list[0].args[0])
    page_query = compile_sql(connection.execute.call_args_list[1].args[0])
    assert 1 in count_query.params.values()
    assert "[UserTypeID]" in str(page_query)
    assert "[LName] ASC" in str(page_query) and "[ID] ASC" in str(page_query)
    assert "OFFSET" in str(page_query) and 3 in page_query.params.values()


@pytest.mark.parametrize("repository_type", [
    repositories.Departments, repositories.ProgrammingTickets, repositories.Sites,
    repositories.Tasks, repositories.TaskNotes, repositories.TaskTimeEntries,
    repositories.TaskTypes,
    repositories.ServiceTypes,
])
def test_writes_use_the_named_procedure_and_bound_parameters(repository_type):
    engine, _, connection = fake_engine()
    connection.execute.return_value.scalar_one.return_value = 23
    repository = repository_type(engine)
    for action, spec in (("add", repository.add_procedure), ("update", repository.update_procedure)):
        if spec is None:
            continue
        values = {name: "value' OR 1=1 --" for name in spec.parameters}
        result = getattr(repository, action)(**values)
        statement, parameters = connection.execute.call_args.args
        sql = str(statement)
        assert f"EXEC [dbo].[{spec.name}]" in sql
        assert "value' OR 1=1 --" not in sql
        assert parameters == values
        assert all(f"@{name} = :{name}" in sql for name in spec.parameters)
        assert ("@ID = @output_id OUTPUT" in sql) == spec.output_id
        assert result == (23 if action == "add" and spec.returns_id else None)
    assert engine.begin.call_count >= 1


def test_service_ticket_insert_uses_bound_parameters_and_returns_identity():
    engine, _, connection = fake_engine()
    connection.execute.return_value.scalar_one.return_value = 23
    values = dict(
        SiteID=7, TicketName="O'Reilly", TicketDetails=None, InitiatorID=10,
        DepartmentID=11, TicketTypeID=1, CMMDownID=12, CMMDownPartNumber="part",
        CMMDownOperatorID="00123", CMMDownOperatorName="Operator",
        CMMDownBrokeProbeID=13, DueDate=date(2027, 1, 5), UpdatedBy="00123",
        CarbonCopyEmailList="a@example.test",
    )
    assert repositories.ServiceTickets(engine).add(**values) == 23
    statement, params = connection.execute.call_args.args
    sql = str(statement)
    assert params == values
    assert set(statement._bindparams) == set(values)
    assert "O'Reilly" not in sql
    assert "INSERT INTO dbo.tblServiceTicket" in sql
    assert "CMMDownBrokenProbeID" in sql
    assert "@CMMDownBrokeProbeID" in sql
    assert "SCOPE_IDENTITY()" in sql
    assert "EXEC " not in sql
    assert "OUTPUT INSERTED" not in sql.upper()


def test_service_ticket_update_uses_bound_parameters():
    engine, _, connection = fake_engine()
    values = dict(
        TicketID=42, TicketName="O'Reilly", TicketDetails=None, AssigneeID=0,
        StatusID=2, DueDate=date(2027, 1, 5), UpdatedBy="00123",
    )
    assert repositories.ServiceTickets(engine).update(**values) is None
    statement, params = connection.execute.call_args.args
    sql = str(statement)
    assert params == values
    assert set(statement._bindparams) == set(values)
    assert "O'Reilly" not in sql
    assert "UPDATE dbo.tblServiceTicket" in sql
    assert "IF @AssigneeID = 0 SET @AssigneeID = NULL" in sql
    assert "UpdateTimestamp = CURRENT_TIMESTAMP" in sql
    assert "WHERE ID = @TicketID" in sql
    assert "EXEC " not in sql
    assert "Only metrology users can change status or assignee." in sql
    assert "EmployeeNumber = @UpdatedBy AND IsActive = 1 AND UserTypeID IN (1, 2)" in sql


def test_service_ticket_notes_use_straight_sql_with_bound_parameters():
    engine, _, connection = fake_engine()
    connection.execute.return_value.scalar_one.return_value = 23
    values = dict(ticket_id=42, task_note="O'Reilly", update_employee_number="00123")
    assert repositories.ServiceTicketNotes(engine).add(**values) == 23
    statement, params = connection.execute.call_args.args
    assert params == values
    assert set(statement._bindparams) == set(values)
    assert "INSERT INTO dbo.tblServiceNotes" in str(statement)
    assert "EXEC " not in str(statement)
    assert "EmployeeNumber = @update_employee_number AND IsActive = 1" in str(statement)
    assert "UserTypeID" not in str(statement)

    repositories.ServiceTickets(engine).update(
        TicketID=42, TicketName="Name", TicketDetails=None, AssigneeID=1,
        StatusID=5, DueDate=date(2027, 1, 5), UpdatedBy="00123", StatusNote="O'Reilly",
    )
    statement, params = connection.execute.call_args.args
    assert params == values
    assert set(statement._bindparams) == set(values)
    assert "INSERT INTO dbo.tblServiceNotes" in str(statement)
    assert "EXEC " not in str(statement)


def test_probe_reorder_check_and_email_body():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS dbo")
        connection.exec_driver_sql(
            'CREATE TABLE dbo."tblMetrologyProbes" '
            "(ID INTEGER, SiteID INTEGER, ProbeName TEXT, CurrentQuantity INTEGER, "
            "ReorderQuantity INTEGER, IsOrdered INTEGER)"
        )
        connection.exec_driver_sql(
            'INSERT INTO dbo."tblMetrologyProbes" VALUES (?, ?, ?, ?, ?, ?)',
            [(1, 2, "Low", 2, 3, 0), (2, 2, "Equal", 3, 3, 0), (3, 2, "Plenty", 4, 3, 0),
             (4, 2, "Ordered", 0, 3, 1), (5, 2, "Unstocked", 0, 0, 0), (6, 1, "Other site", 0, 3, 0)],
        )
        connection.exec_driver_sql(
            'CREATE TABLE dbo."tblEMailMessageTemplate" (EventName TEXT, EMailMessageTemplate TEXT)'
        )
        connection.exec_driver_sql(
            'INSERT INTO dbo."tblEMailMessageTemplate" VALUES (?, ?)',
            [("REORDER_PROBE", "[CountOfProbes] [SITECODE] [ProbeRows]"),
             ("REORDER_PROBE_ROW", "<[ProbeName]:[CurrentStock]/[ReorderThreshold]>")],
        )
    probes = MetrologyProbes(engine)
    assert probes.any_need_reorder([1]) and probes.any_need_reorder([3, 2])
    assert not probes.any_need_reorder([3, 4, 5])
    assert EmailMessages(engine).render("REORDER_PROBE", site_id=2) == "2 ANK <Equal:3/3><Low:2/3>"
    engine.dispose()


def test_probe_decrement_floors_at_zero_and_joins_ticket_update():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS dbo")
        connection.exec_driver_sql('CREATE TABLE dbo."tblMetrologyProbes" (ID INTEGER, CurrentQuantity INTEGER)')
        connection.exec_driver_sql('INSERT INTO dbo."tblMetrologyProbes" VALUES (1, 5), (2, 5)')
    MetrologyProbes(engine).decrement_current_quantity(1, 2)
    MetrologyProbes(engine).decrement_current_quantity(2, 9)
    with engine.connect() as connection:
        rows = connection.exec_driver_sql('SELECT CurrentQuantity FROM dbo."tblMetrologyProbes" ORDER BY ID')
        assert [row[0] for row in rows] == [3, 0]
    engine.dispose()

    engine, _, connection = fake_engine()
    repositories.ServiceTickets(engine).update(
        TicketID=42, TicketName="Name", TicketDetails=None, AssigneeID=1, StatusID=5,
        DueDate=date(2027, 1, 5), UpdatedBy="00123", BrokenProbes=[(7, 2)],
    )
    assert engine.begin.call_count == 1
    assert connection.execute.call_args.args[1] == {"probe_id": 7, "quantity": 2}


def test_service_ticket_insert_rolls_back_without_identity():
    engine, _, connection = fake_engine()
    connection.execute.return_value.scalar_one.return_value = None
    with pytest.raises(ValueError, match="did not return"):
        repositories.ServiceTickets(engine).add(
            SiteID=7, TicketName="Example", TicketDetails=None, InitiatorID=10,
            DepartmentID=11, TicketTypeID=3, CMMDownID=None, CMMDownPartNumber=None,
            CMMDownOperatorID=None, CMMDownOperatorName=None, CMMDownBrokeProbeID=None,
            DueDate=date(2027, 1, 5), UpdatedBy="00123", CarbonCopyEmailList=None,
        )
    assert engine.begin.return_value.__exit__.call_args.args[0] is ValueError


def test_bad_procedure_arguments_and_unsupported_writes_fail_before_connecting():
    engine, _, _ = fake_engine()
    with pytest.raises(TypeError, match="missing parameters"):
        repositories.Tasks(engine).add(task_name="Example")
    with pytest.raises(NotImplementedError):
        repositories.TaskNotes(engine).update(ID=1)
    with pytest.raises(NotImplementedError):
        repositories.ServiceStatuses(engine).add(ServiceStatus="Open")
    engine.begin.assert_not_called()


def test_write_errors_propagate_and_leave_transaction_context():
    engine, _, connection = fake_engine()
    connection.execute.side_effect = RuntimeError("procedure failed")
    with pytest.raises(RuntimeError, match="procedure failed"):
        repositories.ServiceTypes(engine).add(ticket_type="Example")
    exit_args = engine.begin.return_value.__exit__.call_args.args
    assert exit_args[0] is RuntimeError


def test_null_identity_rolls_back():
    engine, _, connection = fake_engine()
    connection.execute.return_value.scalar_one.return_value = None
    with pytest.raises(ValueError, match="did not return"):
        repositories.ServiceTypes(engine).add(ticket_type="Example")
    assert engine.begin.return_value.__exit__.call_args.args[0] is ValueError


def test_service_ticket_page_filters_sorting_and_clamping():
    engine, connection, _ = fake_engine()
    count = Mock()
    count.scalar_one.return_value = 26
    rows = Mock()
    rows.mappings.return_value = [{"TicketName": "Ticket"}]
    connection.execute.side_effect = [count, rows]
    result = ServiceTicketList(engine).page(
        site_id=7, show_completed=False, ticket_number="12%_[\\",
        ticket_name="O'Reilly", department_id=123, sort_column=2, descending=False, page=8, page_size=25,
    )
    assert (result.total_rows, result.page, result.total_pages) == (26, 2, 2)
    assert result.records == [{"TicketName": "Ticket"}]
    count_sql = compile_sql(connection.execute.call_args_list[0].args[0])
    page_sql = compile_sql(connection.execute.call_args_list[1].args[0])
    assert "dbo.[qryServiceTicketList]" in str(count_sql)
    assert "COLLATE Latin1_General_100_CI_AS" in str(count_sql)
    assert str(count_sql).count(" LIKE ") == 2
    assert "%12\\%\\_\\[\\\\%" in count_sql.params.values()
    assert "%O'Reilly%" in count_sql.params.values()
    assert "O'Reilly" not in str(count_sql)
    for sql in (count_sql, page_sql):
        assert "dbo.[tblServiceTicket]" in str(sql)
        assert "[DepartmentID]" in str(sql)
        assert 123 in sql.params.values()
    assert "coalesce(nullif(" in str(page_sql).lower()
    assert "OFFSET" in str(page_sql) and "FETCH FIRST" in str(page_sql)
    assert 25 in page_sql.params.values()


@pytest.mark.parametrize("column", range(12))
def test_service_ticket_all_sort_columns_compile(column: int):
    engine, connection, _ = fake_engine()
    count = Mock()
    count.scalar_one.return_value = 1
    rows = Mock()
    rows.mappings.return_value = []
    connection.execute.side_effect = [count, rows]
    ServiceTicketList(engine).page(
        site_id=1, show_completed=True, ticket_number="", ticket_name="",
        sort_column=column, descending=True, page=1, page_size=25,
    )
    statement = compile_sql(connection.execute.call_args.args[0])
    assert " DESC" in str(statement)
    assert "[ID] DESC" in str(statement)
    assert 5 in statement.params.values() and 6 in statement.params.values()


def test_service_ticket_page_executes_and_preserves_filters():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS dbo")
        connection.connection.driver_connection.create_collation(
            "Latin1_General_100_CI_AS",
            lambda left, right: (left.casefold() > right.casefold()) - (left.casefold() < right.casefold()),
        )
        columns = ", ".join(
            f'"{column.name}" ' + ("INTEGER" if column.name in {"ID", "SiteID", "StatusID"} else "TEXT")
            for column in schema.service_ticket_list.columns
        )
        connection.exec_driver_sql(f'CREATE TABLE dbo."qryServiceTicketList" ({columns})')
        connection.exec_driver_sql(
            'INSERT INTO dbo."qryServiceTicketList" '
            '("ID", "SiteID", "StatusID", "TicketNumber", "TicketName") VALUES (?, ?, ?, ?, ?)',
            [(1, 7, 1, "1", "100% complete"), (2, 7, 2, "2", "normal"),
             (3, 7, 5, "3", "100% complete"), (4, 8, 1, "4", "100% complete")],
        )
        connection.exec_driver_sql(
            'CREATE TABLE dbo."tblServiceTicket" ("ID" INTEGER, "SiteID" INTEGER, "DepartmentID" INTEGER)'
        )
        connection.exec_driver_sql(
            'INSERT INTO dbo."tblServiceTicket" VALUES (?, ?, ?)',
            [(1, 7, 10), (2, 7, 20), (3, 7, 10), (4, 8, 10)],
        )
    tickets = ServiceTicketList(engine)
    options = dict(site_id=7, show_completed=False, ticket_number="", ticket_name="",
                   sort_column=0, descending=True, page=1, page_size=1)
    first = tickets.page(**options)
    assert first.total_rows == 2 and first.total_pages == 2
    assert first.records[0]["TicketNumber"] == "2"
    options.update(department_id=10)
    department = tickets.page(**options)
    assert department.total_rows == 1 and department.records[0]["TicketNumber"] == "1"
    options.update(department_id=99)
    assert tickets.page(**options).total_rows == 0
    options.update(department_id=10)
    options.update(page=99, ticket_name="%")
    filtered = tickets.page(**options)
    assert filtered.page == 1 and filtered.total_rows == 1
    assert filtered.records[0]["TicketNumber"] == "1"
    options.update(show_completed=True)
    completed = tickets.page(**options)
    assert completed.total_rows == 1 and completed.records[0]["TicketNumber"] == "3"
    engine.dispose()


def test_service_ticket_exclude_gaging_filters_counts_and_departments():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS dbo")
        columns = ", ".join(
            f'"{column.name}" ' + ("INTEGER" if column.name in {"ID", "SiteID", "StatusID"} else "TEXT")
            for column in schema.service_ticket_list.columns
        )
        connection.exec_driver_sql(f'CREATE TABLE dbo."qryServiceTicketList" ({columns})')
        connection.exec_driver_sql(
            'INSERT INTO dbo."qryServiceTicketList" '
            '("ID", "SiteID", "StatusID", "TicketNumber") VALUES (?, ?, ?, ?)',
            [(i, 7, 5 if i == 7 else 1, str(i)) for i in range(1, 8)],
        )
        connection.exec_driver_sql(
            'CREATE TABLE dbo."tblServiceTicket" '
            '("ID" INTEGER, "SiteID" INTEGER, "DepartmentID" INTEGER, "TicketTypeID" INTEGER, '
            '"AssignedToID" INTEGER, "InitiatorID" INTEGER)'
        )
        connection.exec_driver_sql(
            'INSERT INTO dbo."tblServiceTicket" VALUES (?, ?, ?, ?, ?, ?)',
            [(1, 7, 10, 1, None, 101), (2, 7, 10, 2, 100, 102),
             (3, 7, 20, 7, 100, 101), (4, 7, 20, 8, 200, 102),
             (5, 7, 10, 3, None, 101), (6, 7, 10, None, 200, None),
             (7, 7, 10, 7, None, 101)],
        )
    tickets = ServiceTicketList(engine)
    options = dict(site_id=7, show_completed=False, ticket_number="", ticket_name="",
                   sort_column=0, descending=False, page=1, page_size=25)
    assert tickets.page(**options).total_rows == 6
    filtered = tickets.page(**options, exclude_gaging=True)
    assert filtered.total_rows == 4
    assert {row["TicketNumber"] for row in filtered.records} == {"1", "2", "3", "4"}
    department = tickets.page(**options, exclude_gaging=True, department_id=10)
    assert department.total_rows == 2
    assert {row["TicketNumber"] for row in department.records} == {"1", "2"}
    assignee = tickets.page(**options, assignee_id=100)
    assert assignee.total_rows == 2
    assert {row["TicketNumber"] for row in assignee.records} == {"2", "3"}
    unassigned = tickets.page(**options, unassigned=True)
    assert unassigned.total_rows == 2
    assert {row["TicketNumber"] for row in unassigned.records} == {"1", "5"}
    combined = tickets.page(**options, unassigned=True, exclude_gaging=True, department_id=10)
    assert combined.total_rows == 1 and combined.records[0]["TicketNumber"] == "1"
    submitter = tickets.page(**options, submitter_id=101)
    assert submitter.total_rows == 3
    assert {row["TicketNumber"] for row in submitter.records} == {"1", "3", "5"}
    combined = tickets.page(**options, submitter_id=101, unassigned=True, exclude_gaging=True)
    assert combined.total_rows == 1 and combined.records[0]["TicketNumber"] == "1"
    assert tickets.page(**options, submitter_id=102, department_id=20).records[0]["TicketNumber"] == "4"
    ticket_type = tickets.page(**options, ticket_type_id=3)
    assert ticket_type.total_rows == 1 and ticket_type.records[0]["TicketNumber"] == "5"
    assert tickets.page(**options, ticket_type_id=3, exclude_gaging=True).total_rows == 0
    type_and_submitter = tickets.page(**options, ticket_type_id=7, submitter_id=101, department_id=20)
    assert type_and_submitter.total_rows == 1 and type_and_submitter.records[0]["TicketNumber"] == "3"
    assert tickets.page(**options, ticket_type_id=7, submitter_id=102).total_rows == 0
    small_page = dict(options, page_size=1)
    assert tickets.page(**small_page, submitter_id=101).total_pages == 3
    assert tickets.page(**options, assignee_id=200, department_id=10, exclude_gaging=True).total_rows == 0
    with pytest.raises(ValueError, match="assignee"):
        tickets.page(**options, assignee_id=100, unassigned=True)
    options["show_completed"] = True
    completed = tickets.page(**options, exclude_gaging=True)
    assert completed.total_rows == 1 and completed.records[0]["TicketNumber"] == "7"
    assert tickets.page(**options, unassigned=True).total_rows == 1
    assert tickets.page(**options, submitter_id=101).records[0]["TicketNumber"] == "7"
    assert tickets.page(**options, ticket_type_id=7).records[0]["TicketNumber"] == "7"
    engine.dispose()


def test_engine_uses_new_settings_and_disposes_previous_engine(monkeypatch):
    created = []

    def create(url, **kwargs):
        engine = Mock()
        created.append((url, engine, kwargs))
        return engine

    monkeypatch.setattr(database, "_engine", None)
    monkeypatch.setattr(database, "_settings", None)
    monkeypatch.setattr("data.database.create_engine", create)
    for name, value in {
        "DB_SERVER": "server", "DB_NAME": "db", "DB_USER": "user", "DB_PASSWORD": "p@ss",
    }.items():
        monkeypatch.setattr(DatabaseConnection, name, value)
    first = database.get_engine()
    assert database.get_engine() is first
    assert created[0][0].password == "p@ss"
    monkeypatch.setattr(DatabaseConnection, "DB_NAME", "other")
    assert database.get_engine() is not first
    assert first is created[0][1]
    created[0][1].dispose.assert_called_once_with()
    assert created[-1][0].database == "other"
