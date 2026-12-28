import base64
from unittest.mock import MagicMock, Mock

import pytest
from dotenv import load_dotenv

from lib import db


@pytest.fixture
def connection(monkeypatch):
    conn = Mock()
    cursor = conn.cursor.return_value
    connect = Mock(return_value=conn)
    monkeypatch.setattr(db.pymssql, "connect", connect)
    monkeypatch.setattr(db.DatabaseConnection, "DB_SERVER", "test-server")
    monkeypatch.setattr(db.DatabaseConnection, "DB_USER", "test-user")
    monkeypatch.setattr(db.DatabaseConnection, "DB_PASSWORD", "test-password")
    monkeypatch.setattr(db.DatabaseConnection, "DB_NAME", "test-db")
    return conn, cursor, connect


@pytest.mark.parametrize("scalar", [False, True])
def test_database_context_uses_expected_mode_and_closes(connection, scalar):
    conn, cursor, connect = connection
    with db.DatabaseConnection(is_scalar=scalar) as context:
        assert context.cursor is cursor
    connect.assert_called_once_with(
        server="test-server", user="test-user", password="test-password",
        database="test-db", as_dict=not scalar,
    )
    cursor.close.assert_called_once_with()
    conn.close.assert_called_once_with()


def test_context_closes_after_exception(connection):
    conn, cursor, _ = connection
    with pytest.raises(RuntimeError, match="test"):
        with db.DatabaseConnection():
            raise RuntimeError("test")
    cursor.close.assert_called_once()
    conn.close.assert_called_once()


def test_fetch_records_and_scalar_use_parameters(connection):
    _, cursor, _ = connection
    cursor.fetchall.return_value = [{"ID": 5}]
    cursor.fetchone.return_value = (7,)
    with db.DatabaseConnection() as context:
        assert context.fetch_records("select %s", (5,)) == [{"ID": 5}]
        cursor.execute.assert_called_with("select %s", (5,))
        assert context.fetch_scalar("select %s", (7,)) == 7
        cursor.execute.assert_called_with("select %s", (7,))
        cursor.fetchone.return_value = None
        assert context.fetch_scalar("select 1") is None


def test_writes_commit_and_procedure_parameters(connection):
    conn, cursor, _ = connection
    with db.DatabaseConnection() as context:
        context.execute_statement("update t set x=%s", (3,))
        cursor.execute.assert_called_with("update t set x=%s", (3,))
        context.execute_stored_procedure("proc", (4,))
        cursor.callproc.assert_called_with("proc", (4,))
        context.execute_stored_procedure("proc")
        cursor.callproc.assert_called_with("proc", ())
    assert conn.commit.call_count == 3


@pytest.mark.parametrize("scalar", [False, True])
def test_windows_auth_connection(connection, monkeypatch, scalar):
    conn, cursor, connect = connection
    monkeypatch.setattr(db.WindowsAuthDatabaseConnection, "DB_SERVER", "windows-server")
    cursor.fetchall.return_value = [{"ID": 1}]
    cursor.fetchone.return_value = (9,)
    with db.WindowsAuthDatabaseConnection("windows-db", is_scalar=scalar) as context:
        assert context.fetch_records("select records") == [{"ID": 1}]
        assert context.fetch_scalar("select scalar") == 9
        context.execute_statement("update records")
        context.execute_stored_procedure("proc", (1,))
    connect.assert_called_once_with(server="windows-server", database="windows-db", as_dict=not scalar)
    cursor.callproc.assert_called_once_with("proc", (1,))
    assert conn.commit.call_count == 2
    cursor.close.assert_called_once()
    conn.close.assert_called_once()


@pytest.mark.parametrize("encoded", ["not base64!", "/w=="])
def test_invalid_database_setting_raises(monkeypatch, encoded):
    monkeypatch.setenv("TEST_SETTING", encoded)
    with pytest.raises(ValueError, match="TEST_SETTING must contain a Base64-encoded UTF-8 value"):
        db._decode_db_setting("TEST_SETTING")


def test_database_setting_decodes_utf8(monkeypatch):
    monkeypatch.setenv("TEST_SETTING", base64.b64encode("test ü".encode("utf-8")).decode("ascii"))
    assert db._decode_db_setting("TEST_SETTING") == "test ü"


def test_configuration_precedence_and_database_key_isolation(tmp_path, monkeypatch):
    app = tmp_path / "app"
    bundle = tmp_path / "bundle"
    app.mkdir()
    bundle.mkdir()
    (app / ".env").write_text(
        "MPMD_DB_SERVER=bGVnYWN5\nMPMD_DB_USER=bGVnYWN5\nMPMD_LOG_LEVEL=DEBUG\n",
        encoding="utf-8",
    )
    (app / "db.env").write_text(
        "MPMD_DB_SERVER=bG9jYWw=\nMPMD_DB_USER=bG9jYWw=\nMPMD_LOG_LEVEL=ERROR\n",
        encoding="utf-8",
    )
    (bundle / "db.env").write_text("MPMD_DB_NAME=YnVuZGxl\nMPMD_DB_USER=YnVuZGxl\n", encoding="utf-8")
    for key in db._DB_SETTINGS | {"MPMD_LOG_LEVEL"}:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("MPMD_DB_SERVER", "cHJvY2Vzcw==")
    monkeypatch.setattr(db, "load_dotenv", load_dotenv)
    db._load_configuration(app, bundle)
    assert db._decode_db_setting("MPMD_DB_SERVER") == "process"
    assert db._decode_db_setting("MPMD_DB_USER") == "local"
    assert db._decode_db_setting("MPMD_DB_NAME") == "bundle"
    assert db.os.environ["MPMD_LOG_LEVEL"] == "DEBUG"


def test_legacy_database_settings_remain_supported(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("MPMD_DB_SERVER=bGVnYWN5\n", encoding="utf-8")
    for key in db._DB_SETTINGS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(db, "load_dotenv", load_dotenv)
    db._load_configuration(tmp_path, tmp_path)
    assert db._decode_db_setting("MPMD_DB_SERVER") == "legacy"


def test_database_helpers_use_context_and_correct_modes(monkeypatch):
    factory = MagicMock()
    context = factory.return_value.__enter__.return_value
    context.fetch_records.return_value = [{"ID": 1}]
    context.fetch_scalar.return_value = 10
    monkeypatch.setattr(db, "DatabaseConnection", factory)
    assert db.get_sql_recordset("query", (1,)) == [{"ID": 1}]
    factory.assert_called_with(False)
    context.fetch_records.assert_called_once_with("query", (1,))
    assert db.get_sql_scalar("count") == 10
    factory.assert_called_with(True)
    db.execute_sql_statement("update", (2,))
    context.execute_statement.assert_called_once_with("update", (2,))
    db.execute_stored_procedure("proc", (3,))
    context.execute_stored_procedure.assert_called_once_with("proc", (3,))

