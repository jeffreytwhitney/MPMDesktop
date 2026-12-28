from datetime import datetime
from unittest.mock import Mock

import pytest

from data import users


@pytest.fixture
def user_record():
    return {
        "ID": 42, "SiteID": 3, "DepartmentID": None, "UserTypeID": 1,
        "IsActive": 1, "FName": "Ada", "LName": "Smith", "EmployeeNumber": "123",
        "EMailAddress": None, "NetworkUserName": "asmith", "IsAdmin": 0,
        "CreatedTimestamp": datetime(2026, 1, 2), "UpdatedTimestamp": None,
        "UpdateUserID": "jsmith", "FullName": "Ada Smith", "ShortName": "A. Smith",
        "DisplayName": "Smith, Ada", "IsActiveDisplay": "Yes", "IsAdminDisplay": "No",
    }


def test_user_mapping_preserves_all_table_fields(user_record):
    user = users.User.from_record(user_record)
    assert tuple(vars(user).values()) == tuple(user_record.values())
    assert user.user_type_id == users.UserTypeId.METROLOGY_PROGRAMMER


def test_get_user_by_id_uses_parameters(monkeypatch, user_record):
    repository = Mock()
    repository.get.return_value = user_record
    monkeypatch.setattr(users, "Users", lambda: repository)
    assert users.get_user_by_id(42) == users.User.from_record(user_record)
    repository.get.assert_called_once_with(42)


def test_lookup_current_user_uses_os_name_and_query_parameter(monkeypatch, user_record):
    repository = Mock()
    repository.list.return_value = [user_record]
    name = "a' OR 1=1 --"
    monkeypatch.setattr(users, "get_current_network_user_name", lambda: name)
    monkeypatch.setattr(users, "Users", lambda: repository)
    assert users.get_current_user() == users.User.from_record(user_record)
    repository.list.assert_called_once_with(NetworkUserName=name)


def test_current_network_user_name_is_available():
    assert users.get_current_network_user_name().strip()


def test_missing_user_and_user_type_return_none(monkeypatch):
    repository = Mock()
    repository.get.return_value = None
    repository.list.return_value = []
    monkeypatch.setattr(users, "Users", lambda: repository)
    monkeypatch.setattr(users, "UserTypes", lambda: repository)
    assert users.get_user_by_id(42) is None
    assert users.get_user_by_network_name("missing") is None
    assert users.get_user_type_by_id(1) is None


@pytest.mark.parametrize("name", ["", "   "])
def test_empty_network_name_rejected_before_query(monkeypatch, name):
    def unexpected_query(*args):
        pytest.fail("Empty names must not be queried")

    monkeypatch.setattr(users, "Users", unexpected_query)
    with pytest.raises(ValueError):
        users.get_user_by_network_name(name)


def test_duplicate_network_names_rejected(monkeypatch, user_record):
    repository = Mock()
    repository.list.return_value = [user_record, user_record]
    monkeypatch.setattr(users, "Users", lambda: repository)
    with pytest.raises(ValueError, match="Multiple users"):
        users.get_user_by_network_name("asmith")


def test_lookup_does_not_hide_inactive_or_null_user_fields(monkeypatch, user_record):
    user_record.update(IsActive=0, IsAdmin=None, FName=None, FullName=None)
    repository = Mock()
    repository.list.return_value = [user_record]
    monkeypatch.setattr(users, "Users", lambda: repository)
    user = users.get_user_by_network_name("asmith")
    assert user.is_active == 0
    assert user.is_admin is None
    assert user.first_name is None
    assert user.full_name is None


def test_get_user_types(monkeypatch):
    repository = Mock()
    repository.get.return_value = {"ID": 1, "UserType": "Metrology Programmer"}
    repository.list.return_value = [repository.get.return_value]
    monkeypatch.setattr(users, "UserTypes", lambda: repository)
    expected = users.UserType(id=1, user_type="Metrology Programmer")
    assert users.get_user_type_by_id(1) == expected
    repository.get.assert_called_once_with(1)
    assert users.get_user_types() == [expected]
    repository.list.assert_called_once_with()


def test_database_errors_propagate(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("database unavailable")

    repository = Mock()
    repository.list.side_effect = fail
    monkeypatch.setattr(users, "Users", lambda: repository)
    with pytest.raises(RuntimeError, match="database unavailable"):
        users.get_user_by_network_name("asmith")

