"""SQLAlchemy connections for the configured MPM database."""

from sqlalchemy import URL, create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.pool import NullPool

from lib.db import DatabaseConnection

_engine: Engine | None = None
_settings: tuple[str, str, str, str] | None = None


def get_engine() -> Engine:
    global _engine, _settings
    settings = (
        DatabaseConnection.DB_SERVER,
        DatabaseConnection.DB_NAME,
        DatabaseConnection.DB_USER,
        DatabaseConnection.DB_PASSWORD,
    )
    if _engine is None or settings != _settings:
        if _engine is not None:
            _engine.dispose()
        server, database, user, password = settings
        url = URL.create(
            "mssql+pymssql", username=user, password=password,
            host=server, database=database,
        )
        _engine = create_engine(url, poolclass=NullPool)
        _settings = settings
    return _engine
