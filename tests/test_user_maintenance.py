from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects import mssql

from data.base import NameOption, Page
from data.users import UserList, Users
from ui.dialogs.admin import users as user_ui
from ui.pagination import PaginationWidget


@pytest.fixture
def engine():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS dbo")
        connection.exec_driver_sql('''
            CREATE TABLE dbo.tblUser (
                ID INTEGER PRIMARY KEY, SiteID INTEGER, DepartmentID INTEGER, UserTypeID INTEGER,
                IsActive INTEGER, FName TEXT, LName TEXT, EmployeeNumber TEXT, EMailAddress TEXT,
                NetworkUserName TEXT, IsAdmin INTEGER, UpdateUserID TEXT, DisplayName TEXT
            )
        ''')
        connection.exec_driver_sql('CREATE TABLE dbo.tblDepartment (ID INTEGER, SiteID INTEGER, DepartmentName TEXT)')
        connection.exec_driver_sql('CREATE TABLE dbo.tblUserType (ID INTEGER, UserType TEXT)')
        connection.exec_driver_sql("INSERT INTO dbo.tblDepartment VALUES (1, 1, 'Weld'), (2, 2, 'Other')")
        connection.exec_driver_sql("INSERT INTO dbo.tblUserType VALUES (1, 'Engineer'), (2, 'Lead')")
        connection.exec_driver_sql("""
            INSERT INTO dbo.tblUser VALUES
            (1, 1, 1, 1, 1, 'Ada', 'Able', '100', 'ada@example.test', 'ADA', 0, '9', 'Able, Ada'),
            (2, 1, 1, 2, 0, 'Bob', 'Baker', '200', 'bob@example.test', 'BOB', 1, '9', 'Baker, Bob'),
            (3, 2, 2, 1, 1, 'Cal', 'Clark', '300', 'cal@example.test', 'CAL', 0, '9', 'Clark, Cal')
        """)
    yield engine
    engine.dispose()


def update_values(**overrides):
    values = dict(user_id=1, is_active=1, first_name="Ada", last_name="Able",
                  employee_number="100", email="ada@example.test", network_username="ada",
                  is_admin=1, update_user_employee_number="9")
    values.update(overrides)
    return values


def test_list_filters_joins_sorts_and_paginates(engine):
    users = UserList(engine)
    first = users.maintenance_page(site_id=1, include_inactive=True, page=1, page_size=1)
    assert (first.total_rows, first.total_pages, first.records[0]["UserType"]) == (2, 2, "Engineer")
    last = users.maintenance_page(site_id=1, include_inactive=True, page=10, page_size=1)
    assert (last.page, last.records[0]["ID"]) == (2, 2)
    assert users.maintenance_page(site_id=1, user_type_id=2).total_rows == 0
    assert users.maintenance_page(site_id=1, include_inactive=True, user_type_id=2,
                                  department_id=1).records[0]["ID"] == 2
    assert users.maintenance_page(site_id=2, department_id=1).total_rows == 0
    descending = users.maintenance_page(site_id=1, include_inactive=True, sort_column=1, descending=True)
    assert [row["ID"] for row in descending.records] == [2, 1]


@pytest.mark.parametrize(("field", "value", "message"), [
    ("employee_number", " 200 ", "Employee Number"),
    ("network_username", " bob ", "Network Username"),
])
def test_update_rejects_duplicate_values_across_inactive_users(engine, field, value, message):
    with pytest.raises(ValueError, match=message):
        Users(engine).update(**update_values(**{field: value}))
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT IsAdmin FROM dbo.tblUser WHERE ID=1").scalar_one() == 0


@pytest.mark.parametrize(("employee", "username", "message"), [
    ("300", "NEW", "Employee Number"),
    ("999", "cal", "Network Username"),
])
def test_add_rejects_duplicates_from_another_site(engine, employee, username, message):
    with pytest.raises(ValueError, match=message):
        Users(engine).add(site_id=1, first_name="New", last_name="User", user_type_id=1,
                          department_id=1, employee_number=employee, email="new@example.test",
                          network_username=username, is_admin=0, update_user_employee_number="9")


def test_update_allows_own_values_and_deactivation_clears_identifiers(engine):
    users = Users(engine)
    users.update(**update_values())
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT NetworkUserName, IsAdmin FROM dbo.tblUser WHERE ID=1").one() == ("ADA", 1)
    users.update(**update_values(is_active=0, is_admin=0))
    with engine.connect() as connection:
        assert connection.exec_driver_sql(
            "SELECT IsActive, EmployeeNumber, NetworkUserName, IsAdmin FROM dbo.tblUser WHERE ID=1"
        ).one() == (0, None, None, 1)


def test_duplicate_check_uses_sql_server_lock_and_bound_values():
    connection = MagicMock()
    connection.execute.return_value = []
    Users()._check_duplicates(connection, {"employee_number": "1", "network_username": "O'BRIEN"}, None)
    sql = connection.execute.call_args.args[0].compile(dialect=mssql.dialect())
    assert "TABLOCKX, HOLDLOCK" in str(sql)
    assert "O'BRIEN" not in str(sql)
    assert "O'BRIEN" in sql.params.values()


def test_add_uses_direct_sql_and_normalizes_username():
    engine = MagicMock()
    connection = engine.begin.return_value.__enter__.return_value
    valid_option = MagicMock()
    valid_option.first.return_value = (1,)
    inserted = MagicMock()
    inserted.scalar_one.return_value = 42
    connection.execute.side_effect = [[], valid_option, valid_option, valid_option, inserted]
    new_id = Users(engine).add(site_id=1, first_name=" Ada ", last_name="Able", user_type_id=1,
                               department_id=1, employee_number="100", email="ada@example.test",
                               network_username="ada", is_admin=0, update_user_employee_number="9")
    assert new_id == 42
    statement, values = connection.execute.call_args.args
    assert "INSERT INTO dbo.tblUser" in str(statement)
    assert "EXEC " not in str(statement)
    assert values["network_username"] == "ADA"
    assert values["first_name"] == "Ada"


@pytest.mark.parametrize(("field", "value"), [
    ("first_name", " "), ("employee_number", ""), ("email", "invalid"),
    ("network_username", ""),
])
def test_required_and_invalid_values_are_rejected_before_writing(engine, field, value):
    with pytest.raises(ValueError):
        Users(engine).update(**update_values(**{field: value}))


@pytest.fixture
def ui_data(monkeypatch):
    state = SimpleNamespace(queries=[], writes=[], record={
        "ID": 1, "SiteID": 1, "DepartmentID": 10, "UserTypeID": 20,
        "IsActive": 1, "IsAdmin": 0, "FName": "Ada", "LName": "Able",
        "EmployeeNumber": "100", "EMailAddress": "ada@example.test", "NetworkUserName": "ADA",
    })

    class Sites:
        def get_all_sites(self):
            return [NameOption(1, "One"), NameOption(2, "Two")]

    class Departments:
        def get_departments_for_site(self, site_id):
            return [NameOption(10, "Weld")] if site_id == 1 else [NameOption(11, "Other")]

    class Types:
        def get_all_user_types(self):
            return [NameOption(20, "Engineer")]

    class List:
        def maintenance_page(self, **kwargs):
            state.queries.append(kwargs)
            return Page([{"ID": 1, "DisplayName": "Able, Ada", "DepartmentName": "Weld",
                          "UserType": "Engineer", "IsActive": 1, "IsAdmin": 0}], 60,
                        kwargs["page"], 3)

    class Repository:
        def get(self, user_id):
            return state.record if user_id == 1 else None

        def add(self, **values):
            state.writes.append(("add", values))

        def update(self, **values):
            state.writes.append(("update", values))

    monkeypatch.setattr("ui.dialogs.admin.users.SiteList", Sites)
    monkeypatch.setattr("ui.dialogs.admin.users.DepartmentList", Departments)
    monkeypatch.setattr("ui.dialogs.admin.users.UserTypeList", Types)
    monkeypatch.setattr("ui.dialogs.admin.users.UserList", List)
    monkeypatch.setattr("ui.dialogs.admin.users.Users", Repository)
    monkeypatch.setattr("ui.dialogs.admin.users.get_site_id", lambda: 1)
    monkeypatch.setattr("ui.dialogs.admin.users.get_current_user",
                        lambda: SimpleNamespace(is_active=1, employee_number="9"))
    return state


def test_list_filters_pagination_site_and_double_click(qtbot, ui_data, monkeypatch):
    dialog = user_ui.UsersDialog()
    qtbot.addWidget(dialog)
    assert dialog.table.item(1, 0).text() == "Able, Ada"
    dialog.pagination.next_button.click()
    assert ui_data.queries[-1]["page"] == 2
    dialog.pagination.page_size_combo.setCurrentText("50")
    assert ui_data.queries[-1]["page"] == 1
    assert ui_data.queries[-1]["page_size"] == 50
    dialog.include_inactive.setChecked(True)
    dialog.type_filter.setCurrentIndex(1)
    dialog.department_filter.setCurrentIndex(1)
    assert ui_data.queries[-1]["include_inactive"]
    assert ui_data.queries[-1]["user_type_id"] == 20
    assert ui_data.queries[-1]["department_id"] == 10
    assert ui_data.queries[-1]["page"] == 1
    opened = []
    monkeypatch.setattr(dialog, "_open_editor", lambda user_id=None: opened.append(user_id))
    dialog._edit_user(0, 0)
    dialog._edit_user(1, 0)
    dialog.add_button.click()
    assert opened == [1, None]
    dialog.site_combo.setCurrentIndex(1)
    assert ui_data.queries[-1]["site_id"] == 2
    assert ui_data.queries[-1]["department_id"] is None


def test_user_list_initial_size_and_close_button(qtbot, ui_data):
    dialog = user_ui.UsersDialog()
    qtbot.addWidget(dialog)
    assert (dialog.width(), dialog.height()) == (1880, 1000)
    assert dialog.close_buttons.isHidden()


def test_editor_add_required_and_edit_deactivation(qtbot, ui_data, monkeypatch):
    messages = []
    monkeypatch.setattr(user_ui.QMessageBox, "warning", lambda parent, title, message: messages.append(message))
    add = user_ui.UserEditorDialog(1)
    qtbot.addWidget(add)
    add._save()
    assert "Department" in messages[-1]
    add.department_combo.setCurrentIndex(1)
    add.user_type_combo.setCurrentIndex(1)
    add.first_name.setText("Ada")
    add.last_name.setText("Able")
    add.employee_number.setText("100")
    add.email.setText("ada@example.test")
    add.network_username.setText("ADA")
    add._save()
    assert ui_data.writes[-1][0] == "add"
    edit = user_ui.UserEditorDialog(1, 1)
    qtbot.addWidget(edit)
    edit.active_no.setChecked(True)
    assert edit.employee_number.text() == "100"
    assert edit.network_username.text() == "ADA"
    edit._save()
    assert ui_data.writes[-1][1]["is_active"] == 0
    assert ui_data.writes[-1][1]["employee_number"] == "100"


@pytest.mark.parametrize("user_id", [None, 1])
def test_editor_initial_size(qtbot, ui_data, user_id):
    dialog = user_ui.UserEditorDialog(1, user_id)
    qtbot.addWidget(dialog)
    dialog.show()
    assert (dialog.width(), dialog.height()) == (400, 300)


def test_email_autofills_network_username_only_for_new_users(qtbot, ui_data):
    add = user_ui.UserEditorDialog(1)
    qtbot.addWidget(add)
    add.email.setText("ada.smith@example.test")
    assert add.network_username.text() == "ADA.SMITH"
    add.network_username.setText("CUSTOM")
    assert add.network_username.text() == "CUSTOM"
    add.email.clear()
    assert add.network_username.text() == ""

    edit = user_ui.UserEditorDialog(1, 1)
    qtbot.addWidget(edit)
    edit.email.setText("other@example.test")
    assert edit.network_username.text() == "ADA"


def test_editor_shows_duplicate_error_without_closing(qtbot, ui_data, monkeypatch):
    messages = []
    monkeypatch.setattr(user_ui.QMessageBox, "warning", lambda parent, title, message: messages.append(message))
    repository = user_ui.Users

    class DuplicateRepository(repository):
        def update(self, **values):
            raise ValueError("Network Username is already in use.")

    monkeypatch.setattr("ui.dialogs.admin.users.Users", DuplicateRepository)
    dialog = user_ui.UserEditorDialog(1, 1)
    qtbot.addWidget(dialog)
    dialog._save()
    assert messages == ["Network Username is already in use."]
    assert dialog.result() != dialog.DialogCode.Accepted


def test_shared_pagination_handles_many_pages_and_emits_requested_page(qtbot):
    widget = PaginationWidget()
    qtbot.addWidget(widget)
    assert [widget.page_size_combo.itemText(i) for i in range(widget.page_size_combo.count())] == [
        "25", "50", "100", "250",
    ]
    assert widget.page_size_combo.currentText() == "25"
    assert widget.page_size_combo.parentWidget() is widget
    widget.update_page(6, 10, 250, 25)
    assert [button.text() for button in widget.page_buttons] == ["4", "5", "6", "7", "8"]
    assert widget.summary_label.text() == "Showing 126-150 of 250"
    with qtbot.waitSignal(widget.page_requested) as emitted:
        widget.last_button.click()
    assert emitted.args == [10]
