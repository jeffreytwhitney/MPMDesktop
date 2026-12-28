"""Shared SQLAlchemy query and stored-procedure helpers."""

from dataclasses import dataclass
from typing import Any, ClassVar, NamedTuple

from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.schema import Table
from sqlalchemy.sql.elements import ColumnElement

from data.database import get_engine


@dataclass(frozen=True)
class Procedure:
    name: str
    parameters: tuple[str, ...]
    returns_id: bool = True
    output_id: bool = False


def _procedure(name: str, parameters: str, *, returns_id: bool = True,
               output_id: bool = False) -> Procedure:
    return Procedure(name, tuple(parameters.split()), returns_id, output_id)


@dataclass(frozen=True)
class Page:
    records: list[dict[str, Any]]
    total_rows: int
    page: int
    total_pages: int


class NameOption(NamedTuple):
    id: int
    name: str | None


class Query:
    table: ClassVar[Table]

    def __init__(self, engine: Engine | None = None) -> None:
        self._engine = engine

    @property
    def engine(self) -> Engine:
        return self._engine if self._engine is not None else get_engine()

    def _conditions(self, filters: dict[str, Any]) -> list[ColumnElement[bool]]:
        conditions: list[ColumnElement[bool]] = []
        for name, value in filters.items():
            if name not in self.table.c:
                raise ValueError(f"Unknown {self.table.name} field: {name}")
            conditions.append(self.table.c[name] == value)
        return conditions

    def _name_options(self, name: ColumnElement[Any],
                      *conditions: ColumnElement[bool]) -> list[NameOption]:
        statement = (select(self.table.c.ID, name).where(*conditions)
                     .order_by(name, self.table.c.ID))
        with self.engine.connect() as connection:
            return [NameOption(row[0], row[1]) for row in connection.execute(statement)]


class ListQuery(Query):
    def list(self, **filters: Any) -> list[dict[str, Any]]:
        statement = select(self.table).where(*self._conditions(filters)).order_by(self.table.c.ID)
        with self.engine.connect() as connection:
            return [dict(row) for row in connection.execute(statement).mappings()]


class PaginatedQuery(Query):
    def page(self, *, page: int, page_size: int, sort_by: str = "ID",
             descending: bool = False, **filters: Any) -> Page:
        if page < 1 or page_size < 1:
            raise ValueError("Page and page size must be positive")
        if sort_by not in self.table.c:
            raise ValueError(f"Unknown {self.table.name} sort field: {sort_by}")
        conditions = self._conditions(filters)
        sort_column = self.table.c[sort_by]
        sort = sort_column.desc() if descending else sort_column.asc()
        ordering = [sort]
        if sort_by != "ID":
            ordering.append(self.table.c.ID.desc() if descending else self.table.c.ID.asc())
        with self.engine.connect() as connection:
            total_rows = connection.execute(
                select(func.count()).select_from(self.table).where(*conditions)
            ).scalar_one()
            total_pages = max(1, (total_rows + page_size - 1) // page_size)
            page = min(page, total_pages)
            statement = (select(self.table).where(*conditions).order_by(*ordering)
                         .offset((page - 1) * page_size).limit(page_size))
            records = [dict(row) for row in connection.execute(statement).mappings()]
        return Page(records, total_rows, page, total_pages)


class PaginatedList(PaginatedQuery, ListQuery):
    pass


class Repository(Query):
    add_procedure: ClassVar[Procedure | None] = None
    update_procedure: ClassVar[Procedure | None] = None

    def get(self, record_id: int) -> dict[str, Any] | None:
        with self.engine.connect() as connection:
            row = connection.execute(
                select(self.table).where(self.table.c.ID == record_id)
            ).mappings().one_or_none()
            return dict(row) if row is not None else None

    def _execute(self, procedure: Procedure | None, values: dict[str, Any]) -> int | None:
        if procedure is None:
            raise NotImplementedError("This database does not provide this write operation")
        expected = set(procedure.parameters)
        actual = set(values)
        if actual != expected:
            missing, extra = sorted(expected - actual), sorted(actual - expected)
            raise TypeError(f"{procedure.name}: missing parameters {missing}; unexpected parameters {extra}")
        arguments = [f"@{name} = :{name}" for name in procedure.parameters]
        prefix = ""
        if procedure.output_id:
            prefix = "DECLARE @output_id int; "
            arguments.append("@ID = @output_id OUTPUT")
        statement = text(f"{prefix}EXEC [dbo].[{procedure.name}] " + ", ".join(arguments))
        with self.engine.begin() as connection:
            result = connection.execute(statement, values)
            if procedure.returns_id:
                new_id = result.scalar_one()
                if new_id is None:
                    raise ValueError(f"{procedure.name} did not return a new ID")
                return int(new_id)
            result.close()
        return None

    def add(self, **values: Any) -> int | None:
        return self._execute(self.add_procedure, values)

    def update(self, **values: Any) -> None:
        self._execute(self.update_procedure, values)


class ListableRepository(Repository, ListQuery):
    pass
