"""User-type data access."""

from data import schema
from data.base import ListableRepository, NameOption, PaginatedList


class UserTypes(ListableRepository):
    table = schema.user_types


class UserTypeList(PaginatedList):
    table = schema.user_types

    def get_all_user_types(self) -> list[NameOption]:
        return self._name_options(self.table.c.UserType)
