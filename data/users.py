"""User data access and user and user-type lookup models."""

import os
from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum
from typing import Any, Mapping

from sqlalchemy import select

from data import schema
from data.base import ListableRepository, NameOption, PaginatedList, _procedure
from data.user_types import UserTypes


class UserTypeId(IntEnum):
    METROLOGY_PROGRAMMER = 1
    METROLOGY_CALIBRATION_TECHNICIAN = 2
    QUALITY_ENGINEER = 3
    MANUFACTURING_ENGINEER = 4
    CELL_LEAD = 5


@dataclass(frozen=True)
class UserEmailOption:
    id: int
    name: str | None
    email_address: str | None


class Users(ListableRepository):
    table = schema.users
    add_procedure = _procedure("spUSER_AddNew",
        "site_id first_name last_name user_type_id department_id employee_number email "
        "network_username is_admin update_user_employee_number")
    update_procedure = _procedure("spUSER_Update",
        "user_id is_active first_name last_name employee_number email network_username "
        "is_admin update_user_employee_number", returns_id=False)


class UserList(PaginatedList):
    table = schema.users

    def get_active_email_users(self) -> list[UserEmailOption]:
        statement = (
            select(self.table.c.ID, self.table.c.DisplayName, self.table.c.EMailAddress)
            .where(self.table.c.IsActive == 1)
            .order_by(self.table.c.DisplayName, self.table.c.ID)
        )
        with self.engine.connect() as connection:
            return [UserEmailOption(row[0], row[1], row[2]) for row in connection.execute(statement)]

    def get_active_users_for_site(self, site_id: int) -> list[NameOption]:
        return self._name_options(
            self.table.c.DisplayName, self.table.c.SiteID == site_id, self.table.c.IsActive == 1,
        )

    def get_active_service_ticket_submitters(self, site_id: int) -> list[NameOption]:
        submitters = schema.active_service_ticket_submitters
        statement = (select(submitters.c.ID, submitters.c.DisplayName)
                     .where(submitters.c.SiteID == site_id)
                     .order_by(submitters.c.DisplayName, submitters.c.ID))
        with self.engine.connect() as connection:
            return [NameOption(row[0], row[1]) for row in connection.execute(statement)]

    def get_active_metrology_users(self) -> list[NameOption]:
        return self._name_options(
            self.table.c.DisplayName,
            self.table.c.IsActive == 1,
            self.table.c.UserTypeID.in_((int(UserTypeId.METROLOGY_PROGRAMMER),
                                        int(UserTypeId.METROLOGY_CALIBRATION_TECHNICIAN))),
        )

    def get_active_metrology_programmers(self) -> list[NameOption]:
        return self._active_users_by_type(UserTypeId.METROLOGY_PROGRAMMER)

    def get_active_quality_engineers_by_department(self, department_id: int) -> list[NameOption]:
        return self._active_users_by_department(UserTypeId.QUALITY_ENGINEER, department_id)

    def get_active_cell_leads_by_department(self, department_id: int) -> list[NameOption]:
        return self._active_users_by_department(UserTypeId.CELL_LEAD, department_id)

    def get_active_manufacturing_engineers_by_department(self, department_id: int) -> list[NameOption]:
        return self._active_users_by_department(UserTypeId.MANUFACTURING_ENGINEER, department_id)

    def _active_users_by_department(self, user_type: UserTypeId,
                                    department_id: int) -> list[NameOption]:
        if not isinstance(department_id, int) or isinstance(department_id, bool) or department_id < 1:
            raise ValueError("Department ID must be positive")
        return self._active_users_by_type(user_type, department_id)

    def _active_users_by_type(self, user_type: UserTypeId,
                              department_id: int | None = None) -> list[NameOption]:
        conditions = [self.table.c.IsActive == 1, self.table.c.UserTypeID == int(user_type)]
        if department_id is not None:
            conditions.append(self.table.c.DepartmentID == department_id)
        return self._name_options(self.table.c.DisplayName, *conditions)


@dataclass(frozen=True)
class User:
    id: int
    site_id: int | None
    department_id: int | None
    user_type_id: int | None
    is_active: int | None
    first_name: str | None
    last_name: str | None
    employee_number: str | None
    email_address: str | None
    network_user_name: str | None
    is_admin: int | None
    created_timestamp: datetime | None
    updated_timestamp: datetime | None
    update_user_id: str | None
    full_name: str | None
    short_name: str | None
    display_name: str | None
    is_active_display: str | None
    is_admin_display: str | None

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> "User":
        return cls(
            id=record["ID"], site_id=record["SiteID"],
            department_id=record["DepartmentID"], user_type_id=record["UserTypeID"],
            is_active=record["IsActive"], first_name=record["FName"],
            last_name=record["LName"], employee_number=record["EmployeeNumber"],
            email_address=record["EMailAddress"], network_user_name=record["NetworkUserName"],
            is_admin=record["IsAdmin"], created_timestamp=record["CreatedTimestamp"],
            updated_timestamp=record["UpdatedTimestamp"], update_user_id=record["UpdateUserID"],
            full_name=record["FullName"], short_name=record["ShortName"],
            display_name=record["DisplayName"], is_active_display=record["IsActiveDisplay"],
            is_admin_display=record["IsAdminDisplay"],
        )


@dataclass(frozen=True)
class UserType:
    id: int
    user_type: str | None

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> "UserType":
        return cls(id=record["ID"], user_type=record["UserType"])


def get_user_by_id(user_id: int) -> User | None:
    record = Users().get(user_id)
    return User.from_record(record) if record is not None else None


def get_user_by_network_name(network_user_name: str) -> User | None:
    """Find one user, rejecting ambiguous database matches rather than choosing one."""
    if not network_user_name or not network_user_name.strip():
        raise ValueError("Network user name must not be empty")
    records = Users().list(NetworkUserName=network_user_name)
    if len(records) > 1:
        raise ValueError("Multiple users match the network user name")
    return User.from_record(records[0]) if records else None


def get_current_network_user_name() -> str:
    """Return the OS account name, without a Windows domain prefix."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        name = ctypes.create_unicode_buffer(257)
        size = wintypes.DWORD(len(name))
        get_user_name = ctypes.WinDLL("advapi32", use_last_error=True).GetUserNameW
        get_user_name.argtypes = (wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
        get_user_name.restype = wintypes.BOOL
        if not get_user_name(name, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        return name.value

    import pwd

    return pwd.getpwuid(os.getuid()).pw_name


def get_current_user() -> User | None:
    return get_user_by_network_name(get_current_network_user_name())


def get_user_type_by_id(user_type_id: int) -> UserType | None:
    record = UserTypes().get(user_type_id)
    return UserType.from_record(record) if record is not None else None


def get_user_types() -> list[UserType]:
    records = UserTypes().list()
    return [UserType.from_record(record) for record in records]

