"""Application and database settings persisted in separate environment files."""

import base64
import logging
import os
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values, set_key, unset_key

from lib.db import DatabaseConnection, _DB_SETTINGS
from lib.utilities import get_app_directory, get_bundle_directory


LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


@dataclass(frozen=True)
class Settings:
    log_level: str
    db_server: str
    db_name: str
    db_user: str
    db_password: str = field(repr=False)


def get_log_level() -> str:
    level = os.getenv("MPMD_LOG_LEVEL", "INFO").upper()
    return level if level in LOG_LEVELS else "INFO"


def get_dark_mode() -> bool:
    value = os.getenv("MPMD_DARK_MODE", "0").strip()
    if value not in ("0", "1"):
        logging.getLogger("MPMDesktop.Settings").warning(
            "Invalid MPMD_DARK_MODE value; using light theme"
        )
        return False
    return value == "1"


def get_task_preferences() -> tuple[int | None, bool]:
    raw_assignee = os.getenv("MPMD_TASKS_ASSIGNED_TO_DEFAULT", "").strip()
    try:
        assignee = int(raw_assignee) if raw_assignee else None
        if assignee == 0:
            assignee = None
        if assignee is not None and assignee < -1:
            raise ValueError
    except ValueError:
        logging.getLogger("MPMDesktop.Settings").warning("Invalid task assignee preference")
        assignee = None
    waiting = os.getenv("MPMD_TASKS_EXCLUDE_WAITING", "0").strip()
    if waiting not in ("0", "1"):
        logging.getLogger("MPMDesktop.Settings").warning("Invalid exclude-waiting preference")
        waiting = "0"
    return assignee, waiting == "1"


def save_task_assignee(assignee: int | None) -> None:
    if assignee is not None and (not isinstance(assignee, int) or assignee == 0 or assignee < -1):
        raise ValueError("Invalid task assignee preference")
    _save_app_settings({"MPMD_TASKS_ASSIGNED_TO_DEFAULT": str(assignee) if assignee is not None else ""})


def save_task_exclude_waiting(exclude: bool) -> None:
    if not isinstance(exclude, bool):
        raise ValueError("Invalid exclude-waiting preference")
    _save_app_settings({"MPMD_TASKS_EXCLUDE_WAITING": "1" if exclude else "0"})


def get_settings() -> Settings:
    return Settings(
        log_level=get_log_level(),
        db_server=DatabaseConnection.DB_SERVER,
        db_name=DatabaseConnection.DB_NAME,
        db_user=DatabaseConnection.DB_USER,
        db_password=DatabaseConnection.DB_PASSWORD,
    )


def _save_app_settings(values: dict[str, str]) -> None:
    app_dir = get_app_directory()
    env_file = app_dir / ".env"
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=app_dir, prefix=".mpmd-settings-", delete=False) as file:
            temporary_path = Path(file.name)
        if env_file.exists():
            shutil.copyfile(env_file, temporary_path)
        for key, value in values.items():
            success, _, _ = set_key(str(temporary_path), key, value, quote_mode="always")
            if not success:
                raise OSError("Unable to write .env")
        os.replace(temporary_path, env_file)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()

    os.environ.update(values)


def save_log_level(level: str) -> None:
    """Persist the logging level without changing database settings."""
    if level not in LOG_LEVELS:
        raise ValueError("Invalid logging level")
    _save_app_settings({"MPMD_LOG_LEVEL": level})
    logging.getLogger().setLevel(level)


def save_dark_mode(is_dark: bool) -> None:
    """Persist the selected theme without changing other settings."""
    if not isinstance(is_dark, bool):
        raise ValueError("Dark mode must be a boolean")
    _save_app_settings({"MPMD_DARK_MODE": "1" if is_dark else "0"})


def save_application_preferences(log_level: str, is_dark: bool) -> None:
    """Persist logging and theme settings together."""
    if log_level not in LOG_LEVELS:
        raise ValueError("Invalid logging level")
    if not isinstance(is_dark, bool):
        raise ValueError("Dark mode must be a boolean")
    _save_app_settings({
        "MPMD_LOG_LEVEL": log_level,
        "MPMD_DARK_MODE": "1" if is_dark else "0",
    })
    logging.getLogger().setLevel(log_level)


def save_settings(settings: Settings) -> None:
    """Persist settings and use the new values for future connections."""
    if settings.log_level not in LOG_LEVELS:
        raise ValueError("Invalid logging level")

    def encode(value: str) -> str:
        return base64.b64encode(value.encode("utf-8")).decode("ascii")

    db_values = {
        "MPMD_DB_SERVER": encode(settings.db_server),
        "MPMD_DB_NAME": encode(settings.db_name),
        "MPMD_DB_USER": encode(settings.db_user),
        "MPMD_DB_PASSWORD": encode(settings.db_password),
    }
    app_dir = get_app_directory()
    env_file = app_dir / ".env"
    db_file = app_dir / "db.env"
    legacy = dotenv_values(env_file, interpolate=False)
    external = dotenv_values(db_file, interpolate=False)
    bundled = dotenv_values(get_bundle_directory() / "db.env", interpolate=False)
    legacy_sdr = legacy.get("SDR_DB_SERVER")
    if ("SDR_DB_SERVER" not in external and "SDR_DB_SERVER" not in bundled
            and legacy_sdr is not None):
        db_values["SDR_DB_SERVER"] = legacy_sdr

    temporary_paths: list[Path] = []
    prepared: list[tuple[Path, Path, Path | None]] = []
    replaced: list[tuple[Path, Path | None]] = []
    retained_backups: set[Path] = set()

    def temporary_file() -> Path:
        with tempfile.NamedTemporaryFile(dir=app_dir, prefix=".mpmd-settings-", delete=False) as file:
            path = Path(file.name)
        temporary_paths.append(path)
        return path

    try:
        for target, values, remove in (
            (db_file, db_values, ()),
            (env_file, {"MPMD_LOG_LEVEL": settings.log_level}, _DB_SETTINGS),
        ):
            staged = temporary_file()
            backup = None
            if target.exists():
                shutil.copyfile(target, staged)
                backup = temporary_file()
                shutil.copyfile(target, backup)
            for key, value in values.items():
                success, _, _ = set_key(str(staged), key, value, quote_mode="always")
                if not success:
                    raise OSError(f"Unable to write {target.name}")
            present = dotenv_values(staged, interpolate=False)
            for key in remove:
                if key in present:
                    success, _ = unset_key(str(staged), key)
                    if not success:
                        raise OSError(f"Unable to remove old database setting from {target.name}")
            prepared.append((target, staged, backup))

        try:
            for target, staged, backup in prepared:
                os.replace(staged, target)
                replaced.append((target, backup))
        except Exception as error:
            failures = []
            for target, backup in reversed(replaced):
                try:
                    if backup is None:
                        target.unlink()
                    else:
                        os.replace(backup, target)
                except OSError as rollback_error:
                    if backup is not None:
                        retained_backups.add(backup)
                    failures.append(f"{target.name}: {rollback_error}")
            if failures:
                raise OSError(
                    "Unable to save settings and restore previous files: "
                    + "; ".join(failures)
                    + f"; retained backups: {', '.join(map(str, retained_backups)) or 'none'}"
                ) from error
            raise
    finally:
        for path in temporary_paths:
            if path not in retained_backups and path.exists():
                path.unlink()

    os.environ.update({key: value for key, value in db_values.items() if key != "SDR_DB_SERVER"})
    os.environ["MPMD_LOG_LEVEL"] = settings.log_level
    DatabaseConnection.DB_SERVER = settings.db_server
    DatabaseConnection.DB_NAME = settings.db_name
    DatabaseConnection.DB_USER = settings.db_user
    DatabaseConnection.DB_PASSWORD = settings.db_password
    logging.getLogger().setLevel(settings.log_level)

