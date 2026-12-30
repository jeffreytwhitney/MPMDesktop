from datetime import date
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse
from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QLabel
from sqlalchemy import create_engine
from sqlalchemy.dialects import mssql

from data import schema
from data.base import NameOption, Page
from data.task_notes import TaskNotes
from data.tasks import TaskList
from ui.dialogs import programming_tasks as dialogs
from ui.pages import tasks as task_ui
from lib import settings


@pytest.fixture
def engine():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.connection.driver_connection.create_collation(
            "Latin1_General_100_CI_AS", lambda a, b: (a.lower() > b.lower()) - (a.lower() < b.lower()))
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS dbo")
        for table in (schema.task_list, schema.task_summary):
            columns = ", ".join(f'"{column.name}" ' +
                                ("INTEGER" if column.name in {
                                    "ID", "ProjectID", "SiteID", "StatusID", "TaskTypeID", "AssignedToID",
                                    "DepartmentID", "InitiatorEmployeeID", "IsCompleteOrCancelled",
                                    "CurrentlyRunning", "NotStartedCount", "StartedCount", "WaitingCount",
                                    "NotScheduledCount", "UnassignedCount", "TotalByType",
                                } else "TEXT") for column in table.columns)
            connection.exec_driver_sql(f'CREATE TABLE dbo."{table.name}" ({columns})')
        connection.exec_driver_sql("CREATE TABLE dbo.tblTask (ID INTEGER PRIMARY KEY, DueDate TEXT, DateStarted TEXT)")
        connection.exec_driver_sql(
            "CREATE TABLE dbo.tblTaskNotes (TaskID INTEGER, TaskNote TEXT, IsNoteAutomated INTEGER, UpdateUserID TEXT)")
        connection.exec_driver_sql(
            "INSERT INTO dbo.tblTask VALUES (1, '2026-02-01', NULL), (2, '2026-01-01', NULL), "
            "(3, '2026-01-01', NULL), (4, '2026-01-01', NULL), (5, '2026-01-01', NULL)")
        connection.exec_driver_sql("""
            INSERT INTO dbo.qryTaskList
              (ID, ProjectID, SiteID, StatusID, TaskTypeID, DepartmentID, InitiatorEmployeeID,
               AssignedToID, IsCompleteOrCancelled, CurrentlyRunning, TaskName, TaskNameSearch,
               ProjectName, ProjectNameSearch, ProjectTicketNumber, DueDate, ScheduledDueDate, DueDateSort)
            VALUES
              (1, 101, 1, 1, 1, 10, 11, 42, 0, 1, 'PART-A', 'PART-A', 'Alpha', 'Alpha', 'P-1', '02/01/26', '02/02/26', '26-02-01'),
              (2, 102, 1, 3, 1, 10, 11, NULL, 0, 1, 'PART-B', 'PART-B', 'Beta', 'Beta', 'P-2', '01/01/26', '01/01/26', '26-01-01'),
              (3, 103, 1, 7, 2, 20, 12, 42, 0, 0, 'PART-C', 'PART-C', 'Gamma', 'Gamma', 'P-3', '01/01/26', '01/02/26', '26-01-01'),
              (4, 104, 1, 4, 2, 20, 12, 42, 1, 0, 'PART-D', 'PART-D', 'Delta', 'Delta', 'P-4', '01/01/26', '01/02/26', '26-01-01'),
              (5, 105, 2, 1, 1, 10, 11, 42, 0, 1, 'PART-E', 'PART-E', 'Other', 'Other', 'P-5', '01/01/26', '01/02/26', '26-01-01')
        """)
        connection.exec_driver_sql("""
            INSERT INTO dbo.qryTaskSummary
            (SiteID, TaskType, NotStartedCount, StartedCount, WaitingCount, NotScheduledCount, UnassignedCount, TotalByType)
            VALUES (1, 'CMM', 1, 2, 3, 4, 5, 10), (2, 'CMM', 9, 0, 0, 0, 0, 9)
        """)
    yield engine
    engine.dispose()


def ids(page):
    return [record["ID"] for record in page.records]


def test_task_query_default_sort_pagination_filters_and_summary(engine):
    tasks = TaskList(engine)
    assert ids(tasks.filtered_page(site_id=1)) == [2, 1]
    assert ids(tasks.filtered_page(site_id=1, include_not_scheduled=True)) == [2, 1, 3]
    assert ids(tasks.filtered_page(site_id=1, exclude_waiting=True)) == [1]
    assert ids(tasks.filtered_page(site_id=1, exclude_same_date=True)) == [1]
    assert ids(tasks.filtered_page(site_id=1, show_completed=True)) == [4]
    assert ids(tasks.filtered_page(site_id=1, assignee_id=-1)) == [2]
    assert ids(tasks.filtered_page(site_id=1, assignee_id=42, department_id=10, submitter_id=11)) == [1]
    assert ids(tasks.filtered_page(site_id=1, ticket_name="bet", part_number="part-b", ticket_number="P-2")) == [2]
    assert ids(tasks.filtered_page(site_id=1, part_number="%")) == []
    assert ids(tasks.filtered_page(site_id=1, sort_column=3, descending=True)) == [2, 1]
    page = tasks.filtered_page(site_id=1, page=8, page_size=1)
    assert (page.page, page.total_rows, page.total_pages, ids(page)) == (2, 2, 2, [1])
    assert tasks.summary(1)[0]["WaitingCount"] == 3
    with pytest.raises(ValueError):
        tasks.filtered_page(site_id=1, sort_column=0)


def test_task_note_direct_write_validates_and_records_audit(engine):
    notes = TaskNotes(engine)
    notes.add_programming_note(1, "  A note  ", "42")
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT * FROM dbo.tblTaskNotes").one() == (1, "A note", 0, "42")
    with pytest.raises(ValueError):
        notes.add_programming_note(99, "Note", "42")
    with pytest.raises(ValueError):
        notes.add_programming_note(1, "  ", "42")


def test_task_query_compiles_parameterized_for_sql_server():
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    count = MagicMock()
    count.scalar_one.return_value = 30
    rows = MagicMock()
    rows.mappings.return_value = []
    connection.execute.side_effect = [count, rows]
    page = TaskList(engine).filtered_page(site_id=3, page=2, part_number="O'Brian%")
    assert (page.total_rows, page.total_pages, page.page) == (30, 2, 2)
    dialect = mssql.dialect()
    dialect._supports_offset_fetch = True
    statement = connection.execute.call_args_list[1].args[0].compile(dialect=dialect)
    sql = str(statement)
    assert "qryTaskList" in sql and "[tblTask]" in sql
    assert "[CurrentlyRunning] DESC" in sql and "[DueDateSort] ASC" in sql
    assert "O'Brian" not in sql
    assert any("O'Brian" in str(value) for value in statement.params.values())
    assert "EXEC " not in sql


@pytest.mark.parametrize(("record", "expected"), [
    ({"DueDateValue": date(2026, 3, 30), "StatusID": 3}, "#e02020"),
    ({"DueDateValue": date(2026, 3, 31), "StatusID": 3, "DateStartedValue": date(2026, 1, 1)}, "#1671d9"),
    ({"StatusID": 2, "DateStartedValue": date(2026, 2, 27)}, "#d16b00"),
    ({"StatusID": 2, "DateStartedValue": date(2026, 2, 28)}, "#168322"),
    ({"StatusID": 1}, None),
])
def test_task_color_precedence_and_calendar_month(record, expected):
    assert task_ui.task_color(record, date(2026, 3, 31)) == expected


def test_preferences_roundtrip_without_overwriting_other_settings(monkeypatch, tmp_path):
    monkeypatch.setattr("lib.settings.get_app_directory", lambda: tmp_path)
    monkeypatch.delenv("MPMD_TASKS_ASSIGNED_TO_DEFAULT", raising=False)
    monkeypatch.delenv("MPMD_TASKS_EXCLUDE_WAITING", raising=False)
    (tmp_path / ".env").write_text("OTHER_SETTING=keep\n", encoding="utf-8")
    assert settings.get_task_preferences() == (None, False)
    settings.save_task_assignee(-1)
    settings.save_task_exclude_waiting(True)
    assert settings.get_task_preferences() == (-1, True)
    assert "OTHER_SETTING=keep" in (tmp_path / ".env").read_text(encoding="utf-8")
    settings.save_task_assignee(None)
    assert settings.get_task_preferences() == (None, True)


@pytest.fixture
def page_data(monkeypatch):
    state = SimpleNamespace(queries=[], saved=[], site=1, opened=[])

    class FakeTasks:
        @staticmethod
        def submitters(_site):
            return [NameOption(11, "Submitter")]

        @staticmethod
        def summary(_site):
            return [{"TaskType": "TOTAL", "NotStartedCount": 1, "StartedCount": 2,
                     "WaitingCount": 3, "NotScheduledCount": 4, "TotalByType": 10, "UnassignedCount": 5}]

        @staticmethod
        def filtered_page(**params):
            state.queries.append(params)
            record = {"ID": 50, "ProjectID": 60, "ProjectTicketNumber": "P-60",
                      "ProjectName": "Project", "TaskName": "PART+A", "TaskNameSearch": "PART+A",
                      "CurrentlyRunningDisplay": "Yes", "Status": "Started", "StatusID": 2,
                      "IsInSchedule": "Yes", "ManualDueDate": 0}
            return Page([record], 60, params["page"], 3)

    class Options:
        @staticmethod
        def get_departments_for_site(_site):
            return [NameOption(10, "Department")]

        @staticmethod
        def get_all_task_statuses():
            return [NameOption(2, "Started")]

        @staticmethod
        def get_all_task_types():
            return [NameOption(1, "CMM")]

        @staticmethod
        def get_active_metrology_users():
            return [NameOption(42, "Programmer")]

    monkeypatch.setattr("ui.pages.tasks.TaskList", FakeTasks)
    monkeypatch.setattr("ui.pages.tasks.DepartmentList", Options)
    monkeypatch.setattr("ui.pages.tasks.TaskStatusList", Options)
    monkeypatch.setattr("ui.pages.tasks.TaskTypeList", Options)
    monkeypatch.setattr("ui.pages.tasks.UserList", Options)
    monkeypatch.setattr("ui.pages.tasks.get_site_id", lambda: state.site)
    monkeypatch.setattr("ui.pages.tasks.get_task_preferences", lambda: (42, True))
    monkeypatch.setattr("ui.pages.tasks.save_task_assignee", lambda value: state.saved.append(("assignee", value)))
    monkeypatch.setattr("ui.pages.tasks.save_task_exclude_waiting", lambda value: state.saved.append(("waiting", value)))
    return state


def test_page_filters_navigation_summary_and_links(qtbot, page_data, monkeypatch):
    page = task_ui.TasksPage()
    qtbot.addWidget(page)
    page.reload()
    assert page_data.queries[-1]["assignee_id"] == 42
    assert page_data.queries[-1]["exclude_waiting"]
    assert page_data.queries[-1]["sort_column"] is None
    assert page.summary.item(0, 3).text() == "3"
    assert page.table.item(1, 10).text() == "Yes"
    page.pagination.next_button.click()
    assert page_data.queries[-1]["page"] == 2
    page._sort_changed(15)
    page.refresh_data()
    assert page_data.queries[-1]["descending"]
    page.assignee_filter.setCurrentIndex(page.assignee_filter.findData(-1))
    page.exclude_waiting.setChecked(False)
    assert page_data.saved == [("assignee", -1), ("waiting", False)]
    page.refresh_data()
    assert page_data.queries[-1]["page"] == 1
    assert page_data.queries[-1]["assignee_id"] == -1
    monkeypatch.setattr(page, "_open_dialog", lambda dialog, identifier: page_data.opened.append((dialog, identifier)))
    page.table.cellWidget(1, 3).linkActivated.emit("open")
    page.table.cellWidget(1, 4).linkActivated.emit("open")
    page.table.cellWidget(1, 5).linkActivated.emit("open")
    page.table.cellWidget(1, 0).click()
    page.table.cellWidget(1, 1).click()
    assert page_data.opened == [
        (task_ui.EditProgrammingTicketDialog, 60), (task_ui.EditProgrammingTicketDialog, 60),
        (task_ui.EditProgrammingTaskDialog, 50), (task_ui.AddProgrammingNoteDialog, 50),
        (task_ui.AddProgrammingTimeDialog, 50),
    ]
    urls = []
    monkeypatch.setattr(task_ui.QDesktopServices, "openUrl", lambda url: urls.append(url.toString()) or True)
    page.table.cellWidget(1, 2).click()
    assert parse_qs(urlparse(urls[0]).query) == {"f3": ["0"], "search": ["PART+A"]}
    page_data.site = 2
    page.reload()
    assert page_data.queries[-1]["site_id"] == 2


def test_task_page_size_selection_resets_page_and_refreshes(qtbot, page_data):
    page = task_ui.TasksPage()
    qtbot.addWidget(page)
    page.reload()
    page.pagination.next_button.click()
    assert page_data.queries[-1]["page"] == 2
    page.pagination.page_size_combo.setCurrentText("50")
    assert page.current_page == 1
    qtbot.waitUntil(lambda: page_data.queries[-1]["page_size"] == 50, timeout=1500)
    assert page_data.queries[-1]["page"] == 1


def test_compact_task_grid_and_summary(qtbot, page_data):
    page = task_ui.TasksPage()
    qtbot.addWidget(page)
    page.resize(1880, 850)
    page.show()
    page.reload()
    records = [
        {"TaskType": f"Type {number}", "NotStartedCount": 1, "TotalByType": 1}
        for number in range(5)
    ]
    records.append({"TaskType": "TOTAL", "NotStartedCount": 5, "TotalByType": 5})
    page._populate_summary(records)
    page._populate_table([{
        "ID": number, "ProjectID": 60, "ProjectTicketNumber": "P-60",
        "ProjectName": "Project", "TaskName": "Part",
    } for number in range(1, 26)])
    qtbot.waitExposed(page)

    assert all(label.text() != "Metrology Programming Tasks" for label in page.findChildren(QLabel))
    assert page.summary.width() < 500
    assert page.summary.viewport().height() == sum(page.summary.rowHeight(i) for i in range(6))
    for row in range(6):
        assert page.summary.item(row, 5).background().color().name() == "#505050"
    for column in range(7):
        assert page.summary.item(5, column).background().color().name() == "#505050"
        assert page.summary.item(5, column).foreground().color().name() == "#ffffff"
    assert page.summary.horizontalHeaderItem(5).background().color().name() == "#505050"
    for column in (0, 1, 2):
        button = page.table.cellWidget(1, column)
        assert not button.icon().isNull()
        assert not button.text()
        assert button.toolTip()
    for column in (3, 4, 5):
        assert page.table.item(1, column).text() == ""
        assert page.table.cellWidget(1, column).text()
    assert page.table.rowHeight(1) == 20
    assert page.table.rowViewportPosition(25) + page.table.rowHeight(25) <= page.table.viewport().height()
    page._populate_summary([])
    assert page.summary.viewport().height() == 0


def test_filter_preference_save_failure_restores_selection(qtbot, page_data, monkeypatch):
    page = task_ui.TasksPage()
    qtbot.addWidget(page)
    page.reload()
    warnings = []
    monkeypatch.setattr(task_ui.QMessageBox, "warning", lambda parent, title, text: warnings.append(text))

    def fail(_):
        raise OSError("read only")

    monkeypatch.setattr("ui.pages.tasks.save_task_assignee", fail)
    monkeypatch.setattr("ui.pages.tasks.save_task_exclude_waiting", fail)
    page.assignee_filter.setCurrentIndex(page.assignee_filter.findData(-1))
    page.exclude_waiting.setChecked(False)
    assert page.assignee_filter.currentData() == 42
    assert page.exclude_waiting.isChecked()
    assert len(warnings) == 2


def test_dialogs_and_note_validation(qtbot, monkeypatch):
    ticket = dialogs.EditProgrammingTicketDialog(60)
    qtbot.addWidget(ticket)
    assert (ticket.width(), ticket.height()) == (1800, 1000)
    saved, warnings = [], []
    monkeypatch.setattr("ui.dialogs.programming_tasks.get_current_user",
                        lambda: SimpleNamespace(is_active=1, employee_number="42"))
    monkeypatch.setattr(dialogs.QMessageBox, "warning", lambda parent, title, text: warnings.append(text))
    monkeypatch.setattr("ui.dialogs.programming_tasks.TaskNotes", lambda: SimpleNamespace(
        add_programming_note=lambda *args: saved.append(args)))
    note = dialogs.AddProgrammingNoteDialog(50)
    qtbot.addWidget(note)
    note._save()
    assert warnings == ["A note is required."]
    note.note.setPlainText(" New note ")
    note._save()
    assert saved == [(50, "New note", "42")]
