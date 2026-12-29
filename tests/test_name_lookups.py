import pytest
from sqlalchemy import create_engine

from data.base import NameOption
from data.departments import DepartmentList
from data.metrology_equipment import MetrologyMachineList, MetrologyProbeList
from data.service_statuses import ServiceStatusList
from data.service_types import ServiceTypeList
from data.sites import SiteList, Sites
from data.task_statuses import TaskStatusList
from data.task_types import TaskTypeList
from data.user_types import UserTypeList
from data.users import UserEmailOption, UserList


@pytest.fixture
def engine():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS dbo")
        for table, columns in (
            ("tblDepartment", '"ID" INTEGER, "DepartmentName" TEXT'),
            ("tblServiceStatus", '"ID" INTEGER, "ServiceStatus" TEXT, "IsActive" INTEGER'),
            ("tblTaskType", '"ID" INTEGER, "TaskType" TEXT, "IsActive" INTEGER'),
            ("tblUserType", '"ID" INTEGER, "UserType" TEXT'),
            ("tblStatus", '"ID" INTEGER, "Status" TEXT'),
            ("tblSite", '"ID" INTEGER, "SiteName" TEXT'),
            ("tblUser", '"ID" INTEGER, "DisplayName" TEXT, "UserTypeID" INTEGER, '
                        '"IsActive" INTEGER, "DepartmentID" INTEGER'),
        ):
            connection.exec_driver_sql(f'CREATE TABLE dbo."{table}" ({columns})')
        for table, rows in (
            ("tblDepartment", [(4, "Weld"), (2, "Assembly"), (1, "Assembly"), (3, None)]),
            ("tblServiceStatus", [(1, "Open", 1), (2, "Closed", 0), (3, "Open", 1)]),
            ("tblTaskType", [(1, "Program", 1), (2, "Calibration", 0), (3, "Test", None)]),
            ("tblUserType", [(1, "Programmer"), (2, "Engineer")]),
            ("tblStatus", [(1, "Waiting"), (2, "Active")]),
            ("tblSite", [(1, "West"), (2, "East")]),
            ("tblUser", [
                (1, "Zulu, Amy", 1, 1, 10),
                (2, "Alpha, Bea", 2, 1, 10),
                (3, "Hidden, Cal", 1, 0, 10),
                (4, "Quality, Dee", 3, 1, 10),
                (5, "Quality, Dee", 3, 1, 10),
                (6, "Other, Eve", 3, 1, 20),
                (7, "Lead, Fay", 5, 1, 10),
                (8, "Maker, Gil", 4, 1, 10),
                (9, "Inactive, Hal", 4, 0, 10),
                (10, "Unknown, Ian", 3, None, 10),
                (11, None, 3, 1, 10),
            ]),
        ):
            placeholders = ", ".join("?" for _ in rows[0])
            connection.exec_driver_sql(f'INSERT INTO dbo."{table}" VALUES ({placeholders})', rows)
    yield engine
    engine.dispose()


def test_all_lookup_lists_return_only_sorted_ids_and_names(engine):
    assert DepartmentList(engine).get_all_departments() == [
        NameOption(3, None), NameOption(1, "Assembly"), NameOption(2, "Assembly"), NameOption(4, "Weld")
    ]
    assert UserTypeList(engine).get_all_user_types() == [(2, "Engineer"), (1, "Programmer")]
    assert TaskStatusList(engine).get_all_task_statuses() == [(2, "Active"), (1, "Waiting")]
    assert SiteList(engine).get_all_sites() == [(2, "East"), (1, "West")]
    assert not hasattr(DepartmentList(engine), "get_active_departments")


def test_active_service_statuses_and_task_types_exclude_inactive_and_null(engine):
    statuses = ServiceStatusList(engine)
    assert statuses.get_all_service_statuses() == [(2, "Closed"), (1, "Open"), (3, "Open")]
    assert statuses.get_active_service_statuses() == [(1, "Open"), (3, "Open")]
    types = TaskTypeList(engine)
    assert types.get_all_task_types() == [(2, "Calibration"), (1, "Program"), (3, "Test")]
    assert types.get_active_task_types() == [(1, "Program")]


def test_active_service_types_use_view_and_sort_by_name_and_id(engine):
    with engine.begin() as connection:
        connection.exec_driver_sql(
            'CREATE TABLE dbo."tblServiceType" ("ID" INTEGER, "ServiceType" TEXT, "IsActive" INTEGER)'
        )
        connection.exec_driver_sql(
            'INSERT INTO dbo."tblServiceType" VALUES (?, ?, ?)',
            [(4, "Weld", 1), (2, "Assembly", 1), (1, "Assembly", 1),
             (3, "Inactive", 0), (5, "Unknown", None)],
        )
        connection.exec_driver_sql(
            'CREATE VIEW dbo."qryActiveServiceTypes" AS '
            'SELECT "ID", "ServiceType" FROM "tblServiceType" WHERE "IsActive" = 1'
        )
    assert ServiceTypeList(engine).get_active_service_types() == [
        (1, "Assembly"), (2, "Assembly"), (4, "Weld"),
    ]


def test_active_metrology_users_and_programmers_are_sorted_and_role_filtered(engine):
    with engine.begin() as connection:
        connection.exec_driver_sql('ALTER TABLE dbo."tblUser" ADD COLUMN "SiteID" INTEGER')
        connection.exec_driver_sql('UPDATE dbo."tblUser" SET "SiteID" = "ID"')
    users = UserList(engine)
    assert users.get_active_metrology_users() == [(2, "Alpha, Bea"), (1, "Zulu, Amy")]
    assert users.get_active_metrology_programmers() == [(1, "Zulu, Amy")]


def test_active_contacts_include_all_roles_but_only_selected_site(engine):
    with engine.begin() as connection:
        connection.exec_driver_sql('ALTER TABLE dbo."tblUser" ADD COLUMN "SiteID" INTEGER')
        connection.exec_driver_sql('UPDATE dbo."tblUser" SET "SiteID" = 7 WHERE "ID" <= 4')
        connection.exec_driver_sql('UPDATE dbo."tblUser" SET "SiteID" = 8 WHERE "ID" > 4')
    assert UserList(engine).get_active_users_for_site(7) == [
        (2, "Alpha, Bea"), (4, "Quality, Dee"), (1, "Zulu, Amy"),
    ]
    assert UserList(engine).get_active_users_for_site(9) == []


def test_active_email_users_include_all_sites_and_missing_addresses(engine):
    with engine.begin() as connection:
        connection.exec_driver_sql('ALTER TABLE dbo."tblUser" ADD COLUMN "SiteID" INTEGER')
        connection.exec_driver_sql('ALTER TABLE dbo."tblUser" ADD COLUMN "EMailAddress" TEXT')
        connection.exec_driver_sql('UPDATE dbo."tblUser" SET "SiteID" = "ID", "IsActive" = 0')
        connection.exec_driver_sql(
            'UPDATE dbo."tblUser" SET "IsActive" = 1, "EMailAddress" = ? WHERE "ID" = ?',
            [("zulu@example.test", 1), (" alpha@example.test ", 2), (None, 4)],
        )
    assert UserList(engine).get_active_email_users() == [
        UserEmailOption(2, "Alpha, Bea", " alpha@example.test "),
        UserEmailOption(4, "Quality, Dee", None),
        UserEmailOption(1, "Zulu, Amy", "zulu@example.test"),
    ]


def test_site_metrology_email_lookup_uses_selected_site_and_trims_address(engine):
    with engine.begin() as connection:
        connection.exec_driver_sql('ALTER TABLE dbo."tblSite" ADD COLUMN "MetrologyEmailAddress" TEXT')
        connection.exec_driver_sql(
            'UPDATE dbo."tblSite" SET "MetrologyEmailAddress" = ? WHERE "ID" = ?',
            [(" west@example.test ", 1), ("east@example.test", 2)],
        )
    assert Sites(engine).get_metrology_email_by_site_id(1) == "west@example.test"
    assert Sites(engine).get_metrology_email_by_site_id(2) == "east@example.test"


@pytest.mark.parametrize("address", [None, "", "   "])
def test_site_metrology_email_lookup_rejects_missing_site_or_address(engine, address):
    with engine.begin() as connection:
        connection.exec_driver_sql('ALTER TABLE dbo."tblSite" ADD COLUMN "MetrologyEmailAddress" TEXT')
        connection.exec_driver_sql(
            'UPDATE dbo."tblSite" SET "MetrologyEmailAddress" = ? WHERE "ID" = 1', (address,),
        )
    for site_id in (1, 999):
        with pytest.raises(ValueError, match="does not have a metrology email address"):
            Sites(engine).get_metrology_email_by_site_id(site_id)


def test_equipment_lookups_filter_site_active_and_service_type_without_duplicates(engine):
    with engine.begin() as connection:
        for table, columns in (
            ("tblMetrologyMachineType", '"ID" INTEGER, "ServiceTypeID" INTEGER'),
            ("tblMetrologyMachine", '"ID" INTEGER, "SiteID" INTEGER, "MetrologyMachineName" TEXT, '
                                   '"IsActive" INTEGER, "MetrologyMachineTypeID" INTEGER'),
            ("tblMetrologyProbes", '"ID" INTEGER, "SiteID" INTEGER, "ProbeName" TEXT, "IsActive" INTEGER'),
            ("tblMetrologyMachineTypeProbeXREF", '"SiteID" INTEGER, "MetrologyMachineTypeID" INTEGER, '
                                               '"MetrologyProbeID" INTEGER'),
        ):
            connection.exec_driver_sql(f'CREATE TABLE dbo."{table}" ({columns})')
        for table, rows in (
            ("tblMetrologyMachineType", [(1, 1), (2, 2), (3, 1)]),
            ("tblMetrologyMachine", [
                (1, 7, "Zulu CMM", 1, 1), (2, 7, "Alpha CMM", 1, 3),
                (3, 7, "Contracer", 1, 2), (4, 8, "Other site", 1, 1),
                (5, 7, "Inactive", 0, 1),
            ]),
            ("tblMetrologyProbes", [
                (10, 7, "Zulu probe", 1), (20, 7, "Alpha probe", 1), (30, 7, "Tip", 1),
                (40, 8, "Other site", 1), (50, 7, "Inactive", 0), (60, 7, "Unmapped", 1),
            ]),
            ("tblMetrologyMachineTypeProbeXREF", [
                (7, 1, 10), (7, 3, 10), (7, 3, 20), (7, 2, 30),
                (7, 1, 40), (7, 1, 50), (8, 1, 60),
            ]),
        ):
            placeholders = ", ".join("?" for _ in rows[0])
            connection.exec_driver_sql(f'INSERT INTO dbo."{table}" VALUES ({placeholders})', rows)
    machines = MetrologyMachineList(engine)
    probes = MetrologyProbeList(engine)
    assert machines.get_active_for_service_type(7, 1) == [(2, "Alpha CMM"), (1, "Zulu CMM")]
    assert machines.get_active_for_service_type(7, 2) == [(3, "Contracer")]
    assert probes.get_active_for_service_type(7, 1) == [(20, "Alpha probe"), (10, "Zulu probe")]
    assert probes.get_active_for_service_type(7, 2) == [(30, "Tip")]
    assert machines.get_active_for_service_type(7, 99) == []
    assert probes.get_active_for_service_type(7, 99) == []


def test_active_service_ticket_submitters_use_view_and_site(engine):
    with engine.begin() as connection:
        connection.exec_driver_sql(
            'CREATE TABLE dbo."tblServiceTicket" ("SiteID" INTEGER, "InitiatorID" INTEGER)'
        )
        connection.exec_driver_sql(
            'INSERT INTO dbo."tblServiceTicket" VALUES (?, ?)',
            [(7, 1), (7, 1), (7, 2), (7, 3), (8, 2), (8, 4)],
        )
        connection.exec_driver_sql(
            'CREATE VIEW dbo."qryActiveServiceTicketSubmittors" AS '
            'SELECT DISTINCT t."SiteID", u."ID", u."DisplayName" '
            'FROM "tblServiceTicket" t JOIN "tblUser" u ON t."InitiatorID" = u."ID" '
            'WHERE u."IsActive" = 1'
        )
    users = UserList(engine)
    assert users.get_active_service_ticket_submitters(7) == [(2, "Alpha, Bea"), (1, "Zulu, Amy")]
    assert users.get_active_service_ticket_submitters(8) == [(2, "Alpha, Bea"), (4, "Quality, Dee")]
    assert users.get_active_service_ticket_submitters(9) == []


def test_department_user_lookups_use_type_active_and_department(engine):
    users = UserList(engine)
    assert users.get_active_quality_engineers_by_department(10) == [
        (11, None), (4, "Quality, Dee"), (5, "Quality, Dee")
    ]
    assert users.get_active_quality_engineers_by_department(20) == [(6, "Other, Eve")]
    assert users.get_active_quality_engineers_by_department(30) == []
    assert users.get_active_cell_leads_by_department(10) == [(7, "Lead, Fay")]
    assert users.get_active_manufacturing_engineers_by_department(10) == [(8, "Maker, Gil")]


@pytest.mark.parametrize("department_id", [None, 0, -1, True])
@pytest.mark.parametrize("method", [
    "get_active_quality_engineers_by_department",
    "get_active_cell_leads_by_department",
    "get_active_manufacturing_engineers_by_department",
])
def test_department_user_lookups_reject_invalid_department(engine, method, department_id):
    with pytest.raises(ValueError, match="Department ID"):
        getattr(UserList(engine), method)(department_id)
