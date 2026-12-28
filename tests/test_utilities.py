import logging
import os
from pathlib import Path
from unittest.mock import Mock

import pytest
from dotenv import dotenv_values

from lib import utilities


def test_source_app_directory(monkeypatch):
    monkeypatch.delattr(utilities.sys, "frozen", raising=False)
    assert utilities.__file__ is not None
    assert utilities.get_app_directory() == Path(utilities.__file__).resolve().parent.parent


def test_frozen_app_directory(monkeypatch, tmp_path):
    monkeypatch.setattr(utilities.sys, "frozen", True, raising=False)
    monkeypatch.setattr(utilities.sys, "executable", str(tmp_path / "MPMDesktop.exe"))
    assert utilities.get_app_directory() == tmp_path


def test_bundle_directory_uses_pyinstaller_resource_path(monkeypatch, tmp_path):
    executable_dir = tmp_path / "application"
    bundle_dir = tmp_path / "bundle"
    monkeypatch.setattr(utilities.sys, "frozen", True, raising=False)
    monkeypatch.setattr(utilities.sys, "executable", str(executable_dir / "MPMDesktop.exe"))
    monkeypatch.setattr(utilities.sys, "_MEIPASS", str(bundle_dir), raising=False)
    assert utilities.get_app_directory() == executable_dir
    assert utilities.get_bundle_directory() == bundle_dir


@pytest.mark.parametrize("value,expected", [("42", 42), ("0", 0), ("bad", 1), ("", 1)])
def test_get_site_id(monkeypatch, value, expected):
    monkeypatch.setenv("MPMD_SITE_ID", value)
    assert utilities.get_site_id() == expected


def test_missing_site_id_defaults_to_one(monkeypatch):
    monkeypatch.delenv("MPMD_SITE_ID", raising=False)
    assert utilities.get_site_id() == 1


@pytest.mark.parametrize("existing_file", [True, False])
def test_set_site_id_persists_to_local_env(monkeypatch, tmp_path, existing_file):
    monkeypatch.setattr(utilities, "get_app_directory", lambda: tmp_path)
    monkeypatch.setenv("MPMD_SITE_ID", "1")
    env_file = tmp_path / ".env"
    if existing_file:
        env_file.write_text("OTHER_SETTING=keep\nMPMD_SITE_ID=1\n", encoding="utf-8")
    utilities.set_site_id(5)
    assert dotenv_values(env_file)["MPMD_SITE_ID"] == "5"
    assert os.environ["MPMD_SITE_ID"] == "5"
    if existing_file:
        assert dotenv_values(env_file)["OTHER_SETTING"] == "keep"


def test_failed_site_write_does_not_change_environment(monkeypatch, tmp_path):
    monkeypatch.setattr(utilities, "get_app_directory", lambda: tmp_path)
    monkeypatch.setenv("MPMD_SITE_ID", "1")
    monkeypatch.setattr(utilities, "set_key", Mock(side_effect=OSError("read-only")))
    with pytest.raises(OSError, match="read-only"):
        utilities.set_site_id(5)
    assert os.environ["MPMD_SITE_ID"] == "1"


def test_configure_logging_targets_local_file(monkeypatch, tmp_path):
    monkeypatch.setattr(utilities, "get_app_directory", lambda: tmp_path)
    monkeypatch.delenv("MPMD_LOG_LEVEL", raising=False)
    configure = Mock()
    monkeypatch.setattr(utilities.logging, "basicConfig", configure)
    path = utilities.configure_logging()
    assert path == tmp_path / "MPMDesktop.log"
    handlers = configure.call_args.kwargs["handlers"]
    try:
        assert isinstance(handlers[0], logging.FileHandler)
        assert Path(handlers[0].baseFilename) == path
        assert configure.call_args.kwargs["level"] == logging.INFO
    finally:
        for handler in handlers:
            handler.close()


@pytest.mark.parametrize("level,expected", [("DEBUG", logging.DEBUG), ("ERROR", logging.ERROR), ("invalid", logging.INFO)])
def test_configure_logging_uses_saved_level(monkeypatch, tmp_path, level, expected):
    monkeypatch.setattr(utilities, "get_app_directory", lambda: tmp_path)
    monkeypatch.setenv("MPMD_LOG_LEVEL", level)
    configure = Mock()
    monkeypatch.setattr(utilities.logging, "basicConfig", configure)
    utilities.configure_logging()
    try:
        assert configure.call_args.kwargs["level"] == expected
    finally:
        for handler in configure.call_args.kwargs["handlers"]:
            handler.close()


def test_uncaught_exception_is_logged(caplog):
    try:
        raise ValueError("test exception")
    except ValueError as exc:
        utilities.handle_uncaught_exception(type(exc), exc, exc.__traceback__)
    assert "Uncaught exception" in caplog.text
    assert "test exception" in caplog.text


def test_keyboard_interrupt_uses_original_hook(monkeypatch):
    hook = Mock()
    monkeypatch.setattr(utilities.sys, "__excepthook__", hook)
    exc = KeyboardInterrupt()
    utilities.handle_uncaught_exception(KeyboardInterrupt, exc, None)
    hook.assert_called_once_with(KeyboardInterrupt, exc, None)

