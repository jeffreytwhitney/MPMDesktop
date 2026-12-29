import base64
from unittest.mock import Mock

import pytest
from dotenv import dotenv_values, load_dotenv
from PyQt6.QtWidgets import QDialog, QGroupBox, QLineEdit

from ui import settings_dialog
from lib import db, settings
from lib.db import DatabaseConnection


@pytest.fixture
def settings_environment(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "get_app_directory", lambda: tmp_path)
    monkeypatch.setattr(settings, "get_bundle_directory", lambda: tmp_path)
    for key in ("MPMD_LOG_LEVEL", "MPMD_DARK_MODE", "MPMD_DB_SERVER", "MPMD_DB_NAME",
                "MPMD_DB_USER", "MPMD_DB_PASSWORD"):
        monkeypatch.setenv(key, "original")
    for name in ("DB_SERVER", "DB_NAME", "DB_USER", "DB_PASSWORD"):
        monkeypatch.setattr(DatabaseConnection, name, "original")
    set_level = Mock()
    monkeypatch.setattr(settings.logging.getLogger(), "setLevel", set_level)
    return tmp_path, set_level


def test_save_settings_persists_atomically_and_updates_connections(settings_environment, monkeypatch):
    directory, set_level = settings_environment
    env_file = directory / ".env"
    env_file.write_text(
        "# keep comment\nMPMD_SITE_ID=4\nOTHER=keep\nMPMD_DB_SERVER=b2xk\nSDR_DB_SERVER=c2Ry\n",
        encoding="utf-8",
    )
    new = settings.Settings("DEBUG", "server", "database", "user", "secret ü")
    settings.save_settings(new)
    values = dotenv_values(env_file)
    assert values["OTHER"] == "keep"
    assert values["MPMD_SITE_ID"] == "4"
    assert "# keep comment" in env_file.read_text(encoding="utf-8")
    assert values["MPMD_LOG_LEVEL"] == "DEBUG"
    assert "MPMD_DB_SERVER" not in values
    assert "SDR_DB_SERVER" not in values
    db_values = dotenv_values(directory / "db.env")
    assert db_values["SDR_DB_SERVER"] == "c2Ry"
    encoded_password = db_values["MPMD_DB_PASSWORD"]
    assert encoded_password is not None
    assert base64.b64decode(encoded_password).decode("utf-8") == "secret ü"
    assert "secret ü" not in (directory / "db.env").read_text(encoding="utf-8")
    assert "secret ü" not in repr(new)
    assert settings.get_settings() == new
    set_level.assert_called_once_with("DEBUG")

    connection = Mock()
    connect = Mock(return_value=connection)
    monkeypatch.setattr(db.pymssql, "connect", connect)
    with DatabaseConnection():
        pass
    connect.assert_called_once_with(server="server", database="database", user="user", password="secret ü", as_dict=True)


def test_failed_settings_write_leaves_file_and_runtime_unchanged(settings_environment, monkeypatch):
    directory, set_level = settings_environment
    env_file = directory / ".env"
    original = "OTHER=keep\n"
    env_file.write_text(original, encoding="utf-8")
    monkeypatch.setattr(settings, "set_key", Mock(side_effect=OSError("read-only")))
    with pytest.raises(OSError):
        settings.save_settings(settings.Settings("DEBUG", "server", "db", "user", "password"))
    assert env_file.read_text(encoding="utf-8") == original
    assert not (directory / "db.env").exists()
    assert settings.DatabaseConnection.DB_SERVER == "original"
    assert not list(directory.glob(".mpmd-settings-*"))
    set_level.assert_not_called()


def test_second_file_failure_restores_database_file(settings_environment, monkeypatch):
    directory, set_level = settings_environment
    env_file = directory / ".env"
    db_file = directory / "db.env"
    env_file.write_text("MPMD_LOG_LEVEL=INFO\n", encoding="utf-8")
    db_file.write_text("MPMD_DB_SERVER=b2xk\n", encoding="utf-8")
    original_replace = settings.os.replace

    def replace(source, target):
        if target == env_file:
            raise OSError("read-only")
        return original_replace(source, target)

    monkeypatch.setattr(settings.os, "replace", replace)
    with pytest.raises(OSError, match="read-only"):
        settings.save_settings(settings.Settings("DEBUG", "server", "db", "user", "password"))
    assert env_file.read_text(encoding="utf-8") == "MPMD_LOG_LEVEL=INFO\n"
    assert db_file.read_text(encoding="utf-8") == "MPMD_DB_SERVER=b2xk\n"
    assert DatabaseConnection.DB_SERVER == "original"
    assert not list(directory.glob(".mpmd-settings-*"))
    set_level.assert_not_called()


def test_failed_rollback_retains_database_backup(settings_environment, monkeypatch):
    directory, _ = settings_environment
    env_file = directory / ".env"
    db_file = directory / "db.env"
    env_file.write_text("MPMD_LOG_LEVEL=INFO\n", encoding="utf-8")
    db_file.write_text("MPMD_DB_SERVER=b2xk\n", encoding="utf-8")
    original_replace = settings.os.replace
    db_replacements = 0

    def replace(source, target):
        nonlocal db_replacements
        if target == env_file:
            raise OSError("second write failed")
        if target == db_file:
            db_replacements += 1
            if db_replacements == 2:
                raise OSError("restore failed")
        return original_replace(source, target)

    monkeypatch.setattr(settings.os, "replace", replace)
    with pytest.raises(OSError, match="retained backups"):
        settings.save_settings(settings.Settings("DEBUG", "server", "db", "user", "password"))
    backups = list(directory.glob(".mpmd-settings-*"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == "MPMD_DB_SERVER=b2xk\n"


def test_migrating_legacy_sdr_does_not_change_process_override(settings_environment, monkeypatch):
    directory, _ = settings_environment
    (directory / ".env").write_text("SDR_DB_SERVER=bGVnYWN5\n", encoding="utf-8")
    monkeypatch.setenv("SDR_DB_SERVER", "cHJvY2Vzcw==")
    settings.save_settings(settings.Settings("INFO", "server", "db", "user", "password"))
    assert dotenv_values(directory / "db.env")["SDR_DB_SERVER"] == "bGVnYWN5"
    assert db.os.environ["SDR_DB_SERVER"] == "cHJvY2Vzcw=="


def test_legacy_sdr_does_not_override_bundled_default(settings_environment, monkeypatch):
    directory, _ = settings_environment
    bundle = directory / "bundle"
    bundle.mkdir()
    monkeypatch.setattr(settings, "get_bundle_directory", lambda: bundle)
    (directory / ".env").write_text("SDR_DB_SERVER=b2xk\n", encoding="utf-8")
    (bundle / "db.env").write_text("SDR_DB_SERVER=bmV3\n", encoding="utf-8")
    settings.save_settings(settings.Settings("INFO", "server", "db", "user", "password"))
    assert "SDR_DB_SERVER" not in dotenv_values(directory / "db.env")
    assert "SDR_DB_SERVER" not in dotenv_values(directory / ".env")


def test_saved_database_override_wins_after_restart(settings_environment, monkeypatch):
    directory, _ = settings_environment
    bundle = directory / "bundle"
    bundle.mkdir()
    monkeypatch.setattr(settings, "get_bundle_directory", lambda: bundle)
    (bundle / "db.env").write_text("MPMD_DB_SERVER=YnVuZGxl\nMPMD_DB_NAME=ZGVmYXVsdA==\n", encoding="utf-8")
    settings.save_settings(settings.Settings("DEBUG", "chosen-server", "chosen-db", "user", "password"))
    for key in db._DB_SETTINGS | {"MPMD_LOG_LEVEL"}:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(db, "load_dotenv", load_dotenv)
    db._load_configuration(directory, bundle)
    assert db._decode_db_setting("MPMD_DB_SERVER") == "chosen-server"
    assert db._decode_db_setting("MPMD_DB_NAME") == "chosen-db"
    assert db.os.environ["MPMD_LOG_LEVEL"] == "DEBUG"


def test_invalid_log_level_is_rejected(settings_environment):
    with pytest.raises(ValueError):
        settings.save_settings(settings.Settings("INVALID", "", "", "", ""))
    assert not (settings_environment[0] / ".env").exists()


@pytest.mark.parametrize("existing_database_file", [False, True])
def test_saving_log_level_leaves_database_settings_untouched(settings_environment, existing_database_file):
    directory, set_level = settings_environment
    env_file = directory / ".env"
    env_file.write_text("OTHER=keep\nMPMD_DB_SERVER=bGVnYWN5\n", encoding="utf-8")
    db_file = directory / "db.env"
    if existing_database_file:
        db_file.write_text("MPMD_DB_SERVER=b3ZlcnJpZGU=\n", encoding="utf-8")

    settings.save_log_level("DEBUG")
    assert dotenv_values(env_file)["MPMD_LOG_LEVEL"] == "DEBUG"
    assert dotenv_values(env_file)["MPMD_DB_SERVER"] == "bGVnYWN5"
    assert dotenv_values(env_file)["OTHER"] == "keep"
    if existing_database_file:
        assert db_file.read_text(encoding="utf-8") == "MPMD_DB_SERVER=b3ZlcnJpZGU=\n"
    else:
        assert not db_file.exists()
    assert DatabaseConnection.DB_SERVER == "original"
    assert db.os.environ["MPMD_DB_SERVER"] == "original"
    assert db.os.environ["MPMD_LOG_LEVEL"] == "DEBUG"
    set_level.assert_called_once_with("DEBUG")


def test_failed_log_level_save_leaves_settings_unchanged(settings_environment, monkeypatch):
    directory, set_level = settings_environment
    env_file = directory / ".env"
    env_file.write_text("OTHER=keep\n", encoding="utf-8")
    monkeypatch.setattr(settings, "set_key", Mock(side_effect=OSError("read-only")))
    with pytest.raises(OSError, match="read-only"):
        settings.save_log_level("DEBUG")
    assert env_file.read_text(encoding="utf-8") == "OTHER=keep\n"
    assert db.os.environ["MPMD_LOG_LEVEL"] == "original"
    assert not (directory / "db.env").exists()
    assert not list(directory.glob(".mpmd-settings-*"))
    set_level.assert_not_called()


def test_saving_log_level_creates_only_application_settings(settings_environment):
    directory, _ = settings_environment
    settings.save_log_level("WARNING")
    assert dotenv_values(directory / ".env") == {"MPMD_LOG_LEVEL": "WARNING"}
    assert not (directory / "db.env").exists()


def test_invalid_log_level_save_is_rejected(settings_environment):
    with pytest.raises(ValueError, match="Invalid logging level"):
        settings.save_log_level("invalid")
    assert not (settings_environment[0] / ".env").exists()


@pytest.mark.parametrize(("value", "expected"), [("1", True), ("0", False), ("", False)])
def test_get_dark_mode(monkeypatch, value, expected):
    monkeypatch.setenv("MPMD_DARK_MODE", value)
    assert settings.get_dark_mode() is expected


def test_missing_dark_mode_defaults_to_light_and_invalid_value_warns(monkeypatch, caplog):
    monkeypatch.delenv("MPMD_DARK_MODE", raising=False)
    assert not settings.get_dark_mode()
    monkeypatch.setenv("MPMD_DARK_MODE", "invalid")
    assert not settings.get_dark_mode()
    assert "Invalid MPMD_DARK_MODE" in caplog.text


def test_dark_mode_persists_without_changing_other_settings(settings_environment, monkeypatch):
    directory, _ = settings_environment
    env_file = directory / ".env"
    env_file.write_text("# keep\nOTHER=keep\nMPMD_LOG_LEVEL=INFO\n", encoding="utf-8")
    settings.save_dark_mode(True)
    assert dotenv_values(env_file) == {"OTHER": "keep", "MPMD_LOG_LEVEL": "INFO", "MPMD_DARK_MODE": "1"}
    assert "# keep" in env_file.read_text(encoding="utf-8")
    assert settings.get_dark_mode()
    monkeypatch.delenv("MPMD_DARK_MODE")
    monkeypatch.setattr(db, "load_dotenv", load_dotenv)
    db._load_configuration(directory, directory)
    assert settings.get_dark_mode()
    settings.save_dark_mode(False)
    assert dotenv_values(env_file)["MPMD_DARK_MODE"] == "0"
    assert not settings.get_dark_mode()


def test_failed_dark_mode_save_preserves_file_and_environment(settings_environment, monkeypatch):
    directory, _ = settings_environment
    env_file = directory / ".env"
    env_file.write_text("OTHER=keep\n", encoding="utf-8")
    monkeypatch.setattr(settings, "set_key", Mock(side_effect=OSError("read-only")))
    with pytest.raises(OSError, match="read-only"):
        settings.save_dark_mode(True)
    assert env_file.read_text(encoding="utf-8") == "OTHER=keep\n"
    assert db.os.environ["MPMD_DARK_MODE"] == "original"
    assert not list(directory.glob(".mpmd-settings-*"))


def test_preferences_save_is_atomic(settings_environment, monkeypatch):
    directory, set_level = settings_environment
    env_file = directory / ".env"
    original = "OTHER=keep\nMPMD_LOG_LEVEL=INFO\nMPMD_DARK_MODE=0\n"
    env_file.write_text(original, encoding="utf-8")
    real_set_key = settings.set_key

    def fail_second(path, key, value, **kwargs):
        if key == "MPMD_DARK_MODE":
            raise OSError("read-only")
        return real_set_key(path, key, value, **kwargs)

    monkeypatch.setattr(settings, "set_key", fail_second)
    with pytest.raises(OSError, match="read-only"):
        settings.save_application_preferences("DEBUG", True)
    assert env_file.read_text(encoding="utf-8") == original
    assert db.os.environ["MPMD_LOG_LEVEL"] == "original"
    assert db.os.environ["MPMD_DARK_MODE"] == "original"
    set_level.assert_not_called()
    assert not list(directory.glob(".mpmd-settings-*"))


@pytest.fixture
def dialog(qtbot, monkeypatch):
    monkeypatch.setattr(settings_dialog, "get_log_level", lambda: "INFO")
    monkeypatch.setattr(settings_dialog, "get_dark_mode", lambda: True)
    save = Mock()
    monkeypatch.setattr(settings_dialog, "save_application_preferences", save)
    widget = settings_dialog.SettingsDialog()
    qtbot.addWidget(widget)
    return widget, save


def test_dialog_shows_and_saves_logging_and_appearance(dialog):
    widget, save = dialog
    assert [group.title() for group in widget.findChildren(QGroupBox)] == ["Logging", "Appearance"]
    assert not widget.findChildren(QLineEdit)
    assert widget.dark_mode_checkbox.isChecked()
    widget.log_level_combo.setCurrentText("WARNING")
    widget.dark_mode_checkbox.setChecked(False)
    widget._save()
    save.assert_called_once_with("WARNING", False)
    assert widget.result() == QDialog.DialogCode.Accepted


def test_dialog_cancel_does_not_save(dialog):
    widget, save = dialog
    widget.reject()
    save.assert_not_called()


def test_dialog_reports_save_failure_without_closing(dialog, monkeypatch):
    widget, save = dialog
    save.side_effect = OSError("read-only")
    warning = Mock()
    monkeypatch.setattr(settings_dialog.QMessageBox, "warning", warning)
    widget._save()
    warning.assert_called_once()
    assert widget.result() != QDialog.DialogCode.Accepted

