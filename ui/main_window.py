import logging

from PyQt6.QtCore import QSignalBlocker, QSize, Qt
from PyQt6.QtGui import QCloseEvent, QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ui.dialogs.admin import ADMIN_PAGES
from ui.pages.preventative_maintenance import PreventativeMaintenancePage
from ui.pages.purchase_orders import PurchaseOrdersPage
from ui.pages.service_tickets import ServiceTicketsPage
from ui.pages.tasks import TasksPage
from ui.pages.tickets import TicketsPage
from ui.settings_dialog import SettingsDialog
from ui.theme import ThemeController, refresh_icon, theme_icon, wrench_icon
from data.users import UserTypeId, get_current_user, get_user_type_by_id
from data.sites import Sites
from lib.settings import get_dark_mode, save_dark_mode
from lib.utilities import get_bundle_directory, get_site_id, set_site_id


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.logger = logging.getLogger("MPMDesktop.MainWindow")
        app = QApplication.instance()
        if not isinstance(app, QApplication):
            raise RuntimeError("A QApplication is required to create the main window.")
        self.theme = ThemeController(app, is_dark=get_dark_mode())

        self.setWindowTitle("MPMDesktop")
        icon = QIcon(str(get_bundle_directory() / "MPMDesktop.png"))
        if icon.isNull():
            self.logger.error("Unable to load MPMDesktop.png window icon")
        self.setWindowIcon(icon)
        self.resize(1100, 700)
        self.setMinimumSize(800, 500)

        container = QWidget()
        container_layout = QVBoxLayout(container)
        container_layout.setContentsMargins(8, 8, 8, 0)
        container_layout.setSpacing(2)

        site_layout = QHBoxLayout()
        site_layout.addWidget(QLabel("Site:"))
        self.site_combo = QComboBox()
        self.site_combo.setMinimumWidth(140)
        self.site_combo.setMaximumWidth(160)
        site_layout.addWidget(self.site_combo)
        self.refresh_button = QToolButton()
        self.refresh_button.setIcon(refresh_icon())
        self.refresh_button.setIconSize(QSize(20, 20))
        self.refresh_button.setToolTip("Refresh")
        self.refresh_button.setAccessibleName("Refresh")
        self.refresh_button.clicked.connect(lambda: self._refresh_current_page())
        site_layout.addWidget(self.refresh_button)
        site_layout.addStretch()
        self.user_details_label = QLabel("Unknown, Unknown")
        self.user_details_label.setTextFormat(Qt.TextFormat.PlainText)
        site_layout.addWidget(self.user_details_label)
        container_layout.addLayout(site_layout)
        container_layout.addSpacing(4)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabPosition(QTabWidget.TabPosition.North)
        self.tabs.setMovable(False)

        self.service_tickets_page = ServiceTicketsPage()
        self.tabs.addTab(self.service_tickets_page, "Service Tickets")
        self.tasks_page = TasksPage()
        self.tabs.addTab(self.tasks_page, "Tasks")
        self.tabs.addTab(TicketsPage(), "Tickets")
        self.tabs.addTab(PurchaseOrdersPage(), "PO's")
        self.tabs.addTab(PreventativeMaintenancePage(), "PM's")

        container_layout.addWidget(self.tabs)
        actions = QHBoxLayout()
        actions.addStretch()
        self._create_admin_button()
        actions.addWidget(self.admin_button)
        self.theme_button = QToolButton()
        self.theme_button.setFixedSize(28, 28)
        self.theme_button.setIcon(theme_icon())
        self.theme_button.setIconSize(QSize(20, 20))
        self.theme_button.setAccessibleName("Toggle light and dark theme")
        self.theme_button.clicked.connect(self._toggle_theme)
        self._update_theme_tooltip()
        actions.addWidget(self.theme_button)
        self.settings_button = QToolButton()
        self.settings_button.setFixedSize(28, 28)
        self.settings_button.setText("⚙")
        self.settings_button.setToolTip("Settings")
        self.settings_button.setAccessibleName("Settings")
        self.settings_button.clicked.connect(self._open_settings)
        actions.addWidget(self.settings_button)
        container_layout.addLayout(actions)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.setCentralWidget(container)

        self.statusBar().showMessage("Ready")
        self._load_current_user()
        self._load_sites()
        self.site_combo.currentIndexChanged.connect(self._on_site_changed)
        self._was_deactivated = False
        app.applicationStateChanged.connect(self._on_application_state_changed)

    def closeEvent(self, event: QCloseEvent | None) -> None:
        super().closeEvent(event)
        if event is not None and event.isAccepted():
            QApplication.exit(0)

    def _create_admin_button(self) -> None:
        self.admin_button = QToolButton()
        self.admin_button.setFixedSize(28, 28)
        self.admin_button.setIcon(wrench_icon())
        self.admin_button.setIconSize(QSize(20, 20))
        self.admin_button.setToolTip("Administration")
        self.admin_button.setAccessibleName("Administration")
        self.admin_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.admin_button.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        menu = QMenu(self.admin_button)
        self.admin_only_actions = []
        for dialog_class, admin_only in ADMIN_PAGES:
            action = menu.addAction(dialog_class.title, lambda _checked=False, page=dialog_class: page(self).exec())
            if action is None:
                raise RuntimeError(f"Unable to create the {dialog_class.title} action.")
            if admin_only:
                action.setEnabled(False)
                self.admin_only_actions.append(action)
        self.admin_button.setMenu(menu)
        self.admin_button.hide()

    def _on_application_state_changed(self, state: Qt.ApplicationState) -> None:
        if state != Qt.ApplicationState.ApplicationActive:
            self._was_deactivated = True
        elif self._was_deactivated:
            self._was_deactivated = False
            self._refresh_current_page()

    def _refresh_current_page(self) -> None:
        if any(isinstance(widget, QDialog) and widget.isVisible()
               for widget in QApplication.topLevelWidgets()):
            return
        self.tabs.currentWidget().reload()

    def _toggle_theme(self) -> None:
        try:
            save_dark_mode(not self.theme.is_dark)
        except Exception:
            self.logger.exception("Unable to save theme setting")
            QMessageBox.warning(self, "Theme", "Unable to save theme setting. Check the log for details.")
            return
        self.theme.toggle()
        self._update_theme_tooltip()

    def _update_theme_tooltip(self) -> None:
        self.theme_button.setToolTip("Switch to light theme" if self.theme.is_dark else "Switch to dark theme")

    def _open_settings(self) -> None:
        if SettingsDialog(self).exec() == QDialog.DialogCode.Accepted:
            self.theme.set_dark(get_dark_mode())
            self._update_theme_tooltip()

    def _load_current_user(self) -> None:
        self.user_details_label.setText("Unknown, Unknown")
        self.admin_button.hide()
        for action in self.admin_only_actions:
            action.setEnabled(False)
        try:
            user = get_current_user()
        except Exception:
            self.logger.exception("Unable to load current user")
            self.user_details_label.setText("Unavailable, Unavailable")
            return

        if user is None:
            self.user_details_label.setText("Not found, Unknown")
            return

        self.admin_button.setVisible(user.user_type_id in (
            UserTypeId.METROLOGY_PROGRAMMER, UserTypeId.METROLOGY_CALIBRATION_TECHNICIAN,
        ))
        for action in self.admin_only_actions:
            action.setEnabled(user.is_admin == 1)

        name = (user.full_name or "").strip()
        if not name:
            name = " ".join(part.strip() for part in (user.first_name, user.last_name) if part and part.strip())
        name = name or "Unknown"
        self.user_details_label.setText(f"{name}, Unknown")

        if user.user_type_id is not None:
            try:
                user_type = get_user_type_by_id(user.user_type_id)
            except Exception:
                self.logger.exception("Unable to load current user type")
                self.user_details_label.setText(f"{name}, Unavailable")
                return
            if user_type and user_type.user_type and user_type.user_type.strip():
                self.user_details_label.setText(f"{name}, {user_type.user_type.strip()}")

    def _load_sites(self) -> None:
        blocker = QSignalBlocker(self.site_combo)
        self.site_combo.clear()
        try:
            sites = Sites().list_by_name()

            selected_site_id = get_site_id()
            selected_index = 0
            for site in sites:
                site_id = int(site["ID"])
                site_name = str(site["SiteName"])
                index = self.site_combo.count()
                self.site_combo.addItem(site_name, site_id)
                if site_id == selected_site_id:
                    selected_index = index

            self.site_combo.setCurrentIndex(selected_index)
            if sites and self.site_combo.currentData() != selected_site_id:
                set_site_id(int(self.site_combo.currentData()))
        except Exception:
            self.logger.exception("Unable to load sites")
            self.statusBar().showMessage("Unable to load sites")
        finally:
            del blocker

    def _on_site_changed(self, index: int) -> None:
        if index < 0:
            return
        site_id = int(self.site_combo.itemData(index))
        set_site_id(site_id)
        self.statusBar().showMessage(f"Site: {self.site_combo.currentText()}")
        self.logger.info("Selected site ID: %s", site_id)
        self.service_tickets_page.current_page = 1
        self.service_tickets_page.refresh_data()
        if self.tabs.currentWidget() is self.tasks_page:
            self.tasks_page.reload()

    def _on_tab_changed(self, index: int) -> None:
        tab_name = self.tabs.tabText(index) if index >= 0 else "None"
        self.statusBar().showMessage(tab_name)
        self.logger.info("Selected tab: %s", tab_name)
        self._refresh_current_page()
