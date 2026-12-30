"""User data access and user and user-type lookup models."""

import os
from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum
from typing import Any, Mapping

import re

from sqlalchemy import case, func, or_, select, text

from data import schema
from data.base import ListableRepository, NameOption, Page, PaginatedList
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

    # noinspection PyMethodOverriding
    def add(self, *, site_id: int, first_name: str, last_name: str, user_type_id: int,
            department_id: int, employee_number: str, email: str, network_username: str,
            is_admin: int, update_user_employee_number: str) -> int:
        values = self._validated_values(first_name, last_name, employee_number, email,
                                        network_username, is_admin, update_user_employee_number)
        values.update(site_id=site_id, user_type_id=user_type_id, department_id=department_id)
        with self.engine.begin() as connection:
            self._check_duplicates(connection, values, None)
            for table, condition, message in (
                (schema.sites, schema.sites.c.ID == site_id, "Invalid site."),
                (schema.departments, (schema.departments.c.ID == department_id) &
                 (schema.departments.c.SiteID == site_id), "Invalid department for this site."),
                (schema.user_types, schema.user_types.c.ID == user_type_id, "Invalid user type."),
            ):
                if connection.execute(select(table.c.ID).where(condition)).first() is None:
                    raise ValueError(message)
            result = connection.execute(text("""
                SET NOCOUNT ON;
                INSERT INTO dbo.tblUser
                    (SiteID, FName, LName, UserTypeID, DepartmentID, EmployeeNumber,
                     EMailAddress, NetworkUserName, IsAdmin, IsActive, UpdateUserID)
                VALUES (:site_id, :first_name, :last_name, :user_type_id, :department_id,
                    :employee_number, :email, :network_username, :is_admin, 1,
                    :update_user_employee_number);
                SELECT CAST(SCOPE_IDENTITY() AS int);
            """), values).scalar_one()
            if result is None:
                raise ValueError("User insert did not return an ID.")
            return int(result)

    # noinspection PyMethodOverriding
    def update(self, *, user_id: int, is_active: int, first_name: str, last_name: str,
               employee_number: str, email: str, network_username: str, is_admin: int,
               update_user_employee_number: str) -> None:
        values = self._validated_values(first_name, last_name, employee_number, email,
                                        network_username, is_admin, update_user_employee_number)
        if is_active not in (0, 1):
            raise ValueError("Invalid active status.")
        values.update(user_id=user_id, is_active=is_active)
        with self.engine.begin() as connection:
            self._check_duplicates(connection, values, user_id)
            result = connection.execute(
                self.table.update().where(self.table.c.ID == user_id).values(
                    IsActive=is_active, FName=values["first_name"], LName=values["last_name"],
                    EmployeeNumber=values["employee_number"] if is_active else None,
                    EMailAddress=values["email"],
                    NetworkUserName=values["network_username"] if is_active else None,
                    IsAdmin=is_admin if is_active else self.table.c.IsAdmin,
                    UpdateUserID=values["update_user_employee_number"],
                )
            )
            if result.rowcount != 1:
                raise ValueError("User no longer exists.")

    @staticmethod
    def _validated_values(first_name, last_name, employee_number, email, network_username,
                          is_admin, update_user_employee_number):
        values = {
            "first_name": first_name, "last_name": last_name, "employee_number": employee_number,
            "email": email, "network_username": network_username,
            "update_user_employee_number": update_user_employee_number,
        }
        for key, value in values.items():
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{key.replace('_', ' ').capitalize()} is required.")
            values[key] = value.strip()
        if len(values["employee_number"]) > 10 or len(values["update_user_employee_number"]) > 10:
            raise ValueError("Employee number must be at most 10 characters.")
        if any(len(values[key]) > 255 for key in ("first_name", "last_name", "email", "network_username")):
            raise ValueError("A field exceeds 255 characters.")
        if not re.fullmatch(r"[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+", values["email"]):
            raise ValueError("Invalid email address.")
        if is_admin not in (0, 1):
            raise ValueError("Invalid administrator status.")
        values["network_username"] = values["network_username"].upper()
        values["is_admin"] = is_admin
        return values

    def _check_duplicates(self, connection, values, user_id):
        table = self.table
        employee_match = func.upper(func.trim(table.c.EmployeeNumber)) == values["employee_number"].upper()
        username_match = func.upper(func.trim(table.c.NetworkUserName)) == values["network_username"]
        statement = (select(case((employee_match, 1), else_=0), case((username_match, 1), else_=0))
                     .where(or_(employee_match, username_match))
                     .with_hint(table, "WITH (TABLOCKX, HOLDLOCK)", dialect_name="mssql"))
        if user_id is not None:
            statement = statement.where(table.c.ID != user_id)
        for employee, username in connection.execute(statement):
            if employee:
                raise ValueError("Employee Number is already in use.")
            if username:
                raise ValueError("Network Username is already in use.")


class UserList(PaginatedList):
    table = schema.users

    def maintenance_page(self, *, site_id: int, include_inactive: bool = False,
                         user_type_id: int | None = None, department_id: int | None = None,
                         sort_column: int = 0, descending: bool = False,
                         page: int = 1, page_size: int = 25) -> Page:
        users, types, departments = self.table, schema.user_types, schema.departments
        columns = (users.c.DisplayName, types.c.UserType, departments.c.DepartmentName,
                   users.c.IsActive, users.c.IsAdmin)
        if page < 1 or page_size < 1 or not 0 <= sort_column < len(columns):
            raise ValueError("Invalid pagination or sort column.")
        source = (users.outerjoin(types, users.c.UserTypeID == types.c.ID)
                  .outerjoin(departments, users.c.DepartmentID == departments.c.ID))
        conditions = [users.c.SiteID == site_id]
        if not include_inactive:
            conditions.append(users.c.IsActive == 1)
        if user_type_id is not None:
            conditions.append(users.c.UserTypeID == user_type_id)
        if department_id is not None:
            conditions.append(users.c.DepartmentID == department_id)
        sort = columns[sort_column].desc() if descending else columns[sort_column].asc()
        with self.engine.connect() as connection:
            count = connection.execute(select(func.count()).select_from(source).where(*conditions)).scalar_one()
            total_pages = max(1, (count + page_size - 1) // page_size)
            page = min(page, total_pages)
            statement = (select(users.c.ID, users.c.DisplayName, types.c.UserType,
                                departments.c.DepartmentName, users.c.IsActive, users.c.IsAdmin)
                         .select_from(source).where(*conditions).order_by(sort, users.c.ID.asc())
                         .offset((page - 1) * page_size).limit(page_size))
            records = [row._asdict() for row in connection.execute(statement)]
        return Page(records, count, page, total_pages)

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

