import logging
import sys

from PyQt6.QtWidgets import QApplication

from app.main_window import MainWindow
from lib.utilities import configure_logging, handle_uncaught_exception


def main() -> int:
    configure_logging()
    sys.excepthook = handle_uncaught_exception

    logger = logging.getLogger("MPMDesktop")
    logger.info("Starting MPMDesktop")

    app = QApplication(sys.argv)
    app.setApplicationName("MPMDesktop")
    app.setOrganizationName("MPM")

    window = MainWindow()
    window.showMaximized()

    exit_code = app.exec()
    logger.info("MPMDesktop stopped")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
