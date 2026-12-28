import logging
import os
import sys
from pathlib import Path

from dotenv import set_key


def get_app_directory() -> Path:
    """Return the script/executable directory for source and frozen builds."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_bundle_directory() -> Path:
    """Return the PyInstaller resource directory, or the application directory."""
    bundle_dir = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and bundle_dir:
        return Path(bundle_dir)
    return get_app_directory()


def get_site_id() -> int:
    """Return the configured site ID, defaulting to 1 if missing or invalid."""
    try:
        return int(os.getenv("MPMD_SITE_ID", "1"))
    except (TypeError, ValueError):
        return 1


def set_site_id(site_id: int) -> None:
    """Persist a selected site ID to the .env file and current process environment."""
    env_file = get_app_directory() / ".env"
    env_file.touch(exist_ok=True)
    set_key(str(env_file), "MPMD_SITE_ID", str(site_id), quote_mode="never")
    os.environ["MPMD_SITE_ID"] = str(site_id)


def configure_logging() -> Path:
    """Configure file and console logging and return the log file path."""
    log_file = get_app_directory() / "MPMDesktop.log"
    level = os.getenv("MPMD_LOG_LEVEL", "INFO").upper()
    if level not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
        level = "INFO"

    logging.basicConfig(
        level=getattr(logging, level),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
        force=True,
    )

    return log_file


def handle_uncaught_exception(exc_type, exc_value, traceback) -> None:
    """Log uncaught exceptions instead of only displaying a traceback."""
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, traceback)
        return

    logging.getLogger("MPMDesktop").critical(
        "Uncaught exception",
        exc_info=(exc_type, exc_value, traceback),
    )