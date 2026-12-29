import pytest
from sqlalchemy import create_engine

from data import schema
from data.departments import DepartmentList
from data.programming_tickets import ProgrammingTicketList, ProgrammingTickets
from data.service_statuses import ServiceStatusList
from data.service_tickets import ServiceTicketList, ServiceTickets
from data.task_statuses import TaskStatusList
from data.tasks import TaskList, Tasks
from data.users import UserList


@pytest.fixture
def engine():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS dbo")
        for table in (schema.users, schema.tasks, schema.programming_tickets, schema.departments):
            columns = ", ".join(
                f'"{column.name}" ' +
                ("INTEGER" if column.name in {"ID", "UserTypeID", "ProjectID", "SiteID"} else "TEXT")
                for column in table.columns
            )
            connection.exec_driver_sql(f'CREATE TABLE dbo."{table.name}" ({columns})')
        connection.exec_driver_sql('ALTER TABLE dbo."tblTask" ADD COLUMN "TicketNumber" TEXT')
        connection.exec_driver_sql(
            'INSERT INTO dbo."tblUser" ("ID", "UserTypeID", "FName") VALUES (?, ?, ?)',
            [(1, 1, "Ada"), (2, 1, "Ada"), (3, 1, "Zoe"), (4, 2, "Bob")],
        )
        connection.exec_driver_sql(
            'INSERT INTO dbo."tblTask" ("ID", "ProjectID", "TaskName", "TicketNumber") VALUES (?, ?, ?, ?)',
            [(1, 7, "First", "obsolete"), (2, 8, "Other", "obsolete"), (3, 7, "Second", "obsolete")],
        )
        connection.exec_driver_sql(
            'INSERT INTO dbo."tblProject" ("ID", "SiteID", "ProjectName") VALUES (?, ?, ?)',
            [(7, 1, "Ticket"), (8, 1, "Ticket"), (9, 2, "Other")],
        )
    yield engine
    engine.dispose()


def test_user_list_supports_unpaged_lookup_and_stable_pages(engine):
    users = UserList(engine)
    assert [row["ID"] for row in users.list(UserTypeID=1)] == [1, 2, 3]
    first = users.page(page=1, page_size=1, sort_by="FName", UserTypeID=1)
    second = users.page(page=2, page_size=1, sort_by="FName", UserTypeID=1)
    assert (first.total_rows, first.total_pages, first.page) == (3, 3, 1)
    assert first.records[0]["ID"] == 1
    assert second.records[0]["ID"] == 2
    last = users.page(page=99, page_size=2, sort_by="FName", descending=True, UserTypeID=1)
    assert (last.page, last.total_pages, last.records[0]["ID"]) == (2, 2, 1)


def test_tasks_support_paging_and_unpaged_lookup_by_programming_ticket_id(engine):
    tasks = TaskList(engine)
    page = tasks.page(page=1, page_size=1, ProjectID=7)
    assert page.total_rows == 2 and page.records[0]["ID"] == 1
    assert [row["ID"] for row in tasks.for_programming_ticket(7)] == [1, 3]
    assert "TicketNumber" not in tasks.for_programming_ticket(7)[0]
    assert tasks.for_programming_ticket(99) == []
    with pytest.raises(ValueError, match="positive"):
        tasks.for_programming_ticket(0)
    with pytest.raises(ValueError, match="sort field"):
        tasks.page(page=1, page_size=1, sort_by="TicketNumber")
    with pytest.raises(ValueError, match="Unknown"):
        tasks.page(page=1, page_size=1, TicketNumber="obsolete")


def test_ticket_lists_require_pagination_and_tasks_only_allow_specific_unpaged_lookup(engine):
    tickets = ProgrammingTicketList(engine)
    page = tickets.page(page=1, page_size=1, SiteID=1)
    assert page.total_rows == 2 and len(page.records) == 1
    for query in (tickets, ProgrammingTickets(engine), TaskList(engine), Tasks(engine),
                  ServiceTicketList(engine), ServiceTickets(engine)):
        assert not hasattr(query, "list")


def test_generic_list_validation_and_empty_page(engine):
    departments = DepartmentList(engine)
    empty = departments.page(page=50, page_size=10)
    assert (empty.records, empty.total_rows, empty.page, empty.total_pages) == ([], 0, 1, 1)
    for kwargs in ({"page": 0, "page_size": 1}, {"page": 1, "page_size": 0},
                   {"page": 1, "page_size": 1, "sort_by": "ID; DROP TABLE tblDepartment"},
                   {"page": 1, "page_size": 1, "unknown": 1}):
        with pytest.raises(ValueError):
            departments.page(**kwargs)


def test_department_options_are_scoped_to_site(engine):
    with engine.begin() as connection:
        connection.exec_driver_sql(
            'INSERT INTO dbo."tblDepartment" ("ID", "SiteID", "DepartmentName") VALUES (?, ?, ?)',
            [(1, 7, "Weld"), (2, 8, "Other"), (3, 7, "Assembly"), (4, 7, "Assembly")],
        )
    assert DepartmentList(engine).get_departments_for_site(7) == [
        (3, "Assembly"), (4, "Assembly"), (1, "Weld")
    ]


def test_status_lists_are_unpaged():
    assert not hasattr(ServiceStatusList(), "page")
    assert not hasattr(TaskStatusList(), "page")
