import os
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QCheckBox, QDialog, QProxyStyle, QStyle, QStyleOptionButton

from ui import main_window
from ui.theme import ThemeController
from lib import settings


@pytest.fixture(autouse=True)
def restore_application_appearance(qapp):
    style = qapp.style().objectName()
    palette = QPalette(qapp.palette())
    style_sheet = qapp.styleSheet()
    yield
    qapp.setStyleSheet(style_sheet)
    qapp.setStyle(style)
    qapp.setPalette(palette)


@pytest.fixture(autouse=True)
def mock_current_user(monkeypatch):
    monkeypatch.setattr("ui.main_window.get_current_user", lambda: None)


@pytest.fixture(autouse=True)
def prevent_test_app_exit(monkeypatch):
    monkeypatch.setattr("PyQt6.QtWidgets.QApplication.exit", lambda code=0: None)


@pytest.fixture
def window(qtbot, monkeypatch, ticket_database, tmp_path):
    class SiteRepository:
        def list_by_name(self):
            return [{"ID": 1, "SiteName": "First"}, {"ID": 2, "SiteName": "Second"}]

    monkeypatch.setattr("ui.main_window.Sites", SiteRepository)
    monkeypatch.setattr("lib.settings.get_app_directory", lambda: tmp_path)
    monkeypatch.setenv("MPMD_DARK_MODE", "0")
    monkeypatch.setattr("ui.main_window.get_site_id", lambda: 2)
    user = SimpleNamespace(full_name="Ada Smith", first_name="Ada", last_name="Smith", user_type_id=1, is_admin=0)
    monkeypatch.setattr("ui.main_window.get_current_user", lambda: user)
    monkeypatch.setattr("ui.main_window.get_user_type_by_id", lambda user_type_id: SimpleNamespace(user_type="Metrology Programmer"))
    save_site = Mock()
    monkeypatch.setattr("ui.main_window.set_site_id", save_site)
    widget = main_window.MainWindow()
    qtbot.addWidget(widget)
    widget.show()
    qtbot.waitExposed(widget)
    return widget, save_site


def test_window_tabs_and_saved_site(window):
    widget, save_site = window
    assert widget.windowTitle() == "MPMDesktop"
    assert not widget.windowIcon().isNull()
    assert [widget.tabs.tabText(i) for i in range(widget.tabs.count())] == [
        "Service Tickets", "Tasks", "Tickets", "PO's", "PM's"
    ]
    assert widget.site_combo.currentText() == "Second"
    assert widget.site_combo.currentData() == 2
    assert 140 <= widget.site_combo.width() <= 160
    assert widget.user_details_label.text() == "Ada Smith, Metrology Programmer"
    assert widget.site_combo.x() < widget.user_details_label.x()
    assert widget.user_details_label.geometry().right() >= widget.centralWidget().width() - 12
    save_site.assert_not_called()


def test_closing_main_window_exits_even_with_another_window():
    script = """
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QMainWindow, QWidget
from ui.main_window import MainWindow

class Window(MainWindow):
    def __init__(self):
        QMainWindow.__init__(self)

app = QApplication([])
window = Window()
other = QWidget()
window.show()
other.show()
QTimer.singleShot(0, window.close)
QTimer.singleShot(2000, lambda: app.exit(7))
raise SystemExit(app.exec())
"""
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    result = subprocess.run([sys.executable, "-c", script], env=environment,
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr


def test_changing_site_saves_selection_and_refreshes(window, ticket_database):
    widget, save_site = window
    widget.service_tickets_page.current_page = 3
    before = len(ticket_database.queries)
    widget.site_combo.setCurrentIndex(0)
    save_site.assert_called_once_with(1)
    assert widget.service_tickets_page.current_page == 1
    assert len(ticket_database.queries) == before + 1
    assert widget.statusBar().currentMessage() == "Site: First"


def test_reloading_sites_keeps_one_signal_connection(window, ticket_database):
    widget, save_site = window
    before = len(ticket_database.queries)
    widget._load_sites()
    assert widget.site_combo.count() == 2
    assert widget.site_combo.currentData() == 2
    assert len(ticket_database.queries) == before
    save_site.assert_not_called()
    widget.site_combo.setCurrentIndex(0)
    save_site.assert_called_once_with(1)
    assert len(ticket_database.queries) == before + 1


def test_site_reload_selects_and_saves_available_fallback(window, monkeypatch):
    widget, save_site = window
    monkeypatch.setattr("ui.main_window.get_site_id", lambda: 999)
    widget._load_sites()
    assert widget.site_combo.currentData() == 1
    save_site.assert_called_once_with(1)


def test_selecting_tab_updates_status(window):
    widget, _ = window
    widget.tabs.setCurrentIndex(1)
    assert widget.statusBar().currentMessage() == "Tasks"


def test_global_actions_remain_visible_below_every_tab(window):
    widget, _ = window
    for index in range(widget.tabs.count()):
        widget.tabs.setCurrentIndex(index)
        assert widget.theme_button.isVisible()
        assert widget.settings_button.isVisible()
        assert widget.theme_button.y() > widget.tabs.geometry().bottom()
        assert widget.settings_button.x() > widget.theme_button.x()
        assert not widget.service_tickets_page.isAncestorOf(widget.theme_button)
        assert not widget.service_tickets_page.isAncestorOf(widget.settings_button)


@pytest.mark.parametrize("user_type_id, is_admin, visible", [
    (1, 0, True), (2, 1, True), (3, 1, False), (None, 1, False),
])
def test_admin_menu_depends_on_user_type_and_admin_flag(window, monkeypatch, user_type_id, is_admin, visible):
    widget, _ = window
    user = SimpleNamespace(full_name="Ada", user_type_id=user_type_id, is_admin=is_admin)
    monkeypatch.setattr("ui.main_window.get_current_user", lambda: user)
    widget._load_current_user()
    assert widget.admin_button.isVisible() == visible
    if visible:
        assert widget.admin_button.x() < widget.theme_button.x()
        enabled = [a.text() for a in widget.admin_button.menu().actions() if a.isEnabled()]
        assert len(enabled) == (11 if is_admin else 2)


def test_admin_pages_open_at_expected_size(window, qtbot):
    widget, _ = window
    widget.resize(1000, 650)
    for page, _ in main_window.ADMIN_PAGES:
        dialog = page(widget)
        qtbot.addWidget(dialog)
        dialog.show()
        expected = (1880, 1000) if page.title == "Users" else (800, 520)
        assert (dialog.width(), dialog.height()) == expected
        dialog.close()


def test_admin_action_opens_its_dialog(window, monkeypatch):
    widget, _ = window
    dialog_class = Mock()
    dialog_class.title = "Example"
    monkeypatch.setattr("ui.main_window.ADMIN_PAGES", ((dialog_class, False),))
    widget._create_admin_button()
    widget.admin_button.menu().actions()[0].trigger()
    dialog_class.assert_called_once_with(widget)
    dialog_class.return_value.exec.assert_called_once_with()


def test_footer_spacing_is_compact(window):
    widget, _ = window
    pagination = widget.service_tickets_page.first_button
    pagination_bottom = pagination.mapTo(widget, pagination.rect().bottomLeft()).y()
    actions_top = widget.theme_button.mapTo(widget, widget.theme_button.rect().topLeft()).y()
    actions_bottom = widget.theme_button.mapTo(widget, widget.theme_button.rect().bottomLeft()).y()
    status_top = widget.statusBar().mapTo(widget, widget.statusBar().rect().topLeft()).y()
    assert 0 <= actions_top - pagination_bottom - 1 <= 8
    assert 0 <= status_top - actions_bottom - 1 <= 2


def test_refresh_button_reloads_current_tab(window, ticket_database):
    widget, _ = window
    before = len(ticket_database.queries)
    widget.refresh_button.click()
    assert len(ticket_database.queries) == before + 1
    widget.tabs.setCurrentIndex(1)
    widget.refresh_button.click()
    assert len(ticket_database.queries) == before + 1


def test_returning_to_tab_or_application_refreshes_unless_dialog_open(window, qtbot, ticket_database):
    widget, _ = window
    active = main_window.Qt.ApplicationState.ApplicationActive
    inactive = main_window.Qt.ApplicationState.ApplicationInactive
    before = len(ticket_database.queries)
    widget._on_application_state_changed(active)
    widget.tabs.setCurrentIndex(1)
    widget._on_application_state_changed(inactive)
    widget._on_application_state_changed(active)
    assert len(ticket_database.queries) == before
    widget.tabs.setCurrentIndex(0)
    assert len(ticket_database.queries) == before + 1
    widget._on_application_state_changed(inactive)
    widget._on_application_state_changed(active)
    assert len(ticket_database.queries) == before + 2

    dialog = QDialog(widget)
    qtbot.addWidget(dialog)
    dialog.show()
    widget._on_application_state_changed(inactive)
    widget._on_application_state_changed(active)
    assert len(ticket_database.queries) == before + 2


def test_theme_starts_light_with_a_dark_system_palette(qapp):
    system_palette = QPalette(qapp.palette())
    system_palette.setColor(QPalette.ColorRole.Window, QColor("#1e1e1e"))
    system_palette.setColor(QPalette.ColorRole.Base, QColor("#2d2d2d"))
    qapp.setPalette(system_palette)

    theme = ThemeController(qapp)

    assert not theme.is_dark
    assert qapp.palette().color(QPalette.ColorRole.Window).name() == "#f6f7f9"
    assert qapp.palette().color(QPalette.ColorRole.Base).name() == "#ffffff"
    qapp.setStyleSheet("")  # A stylesheet wraps the base style and hides its name.
    assert isinstance(qapp.style(), QProxyStyle)
    assert qapp.style().baseStyle().objectName().lower() == "fusion"


def test_theme_text_colors_have_readable_contrast(qapp):
    def luminance(color):
        channels = color.getRgbF()[:3]
        linear = [channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4 for channel in channels]
        return sum(weight * channel for weight, channel in zip((0.2126, 0.7152, 0.0722), linear))

    theme = ThemeController(qapp)
    roles = QPalette.ColorRole
    for palette in (theme.light_palette, theme.dark_palette):
        for background, foreground in (
            (roles.Window, roles.WindowText),
            (roles.Base, roles.Text),
            (roles.Button, roles.ButtonText),
            (roles.Highlight, roles.HighlightedText),
            (roles.ToolTipBase, roles.ToolTipText),
        ):
            low, high = sorted((luminance(palette.color(background)), luminance(palette.color(foreground))))
            assert (high + 0.05) / (low + 0.05) >= 4.5


def test_theme_button_switches_application_palette_and_back(window, qapp, tmp_path):
    widget, _ = window
    widget.tabs.setCurrentIndex(1)
    button = widget.theme_button
    image = button.icon().pixmap(32, 32).toImage()
    assert button.text() == ""
    assert button.accessibleName() == "Toggle light and dark theme"
    assert image.pixelColor(8, 16).name() == "#252525"
    assert image.pixelColor(24, 16).name() == "#ffffff"
    assert image.pixelColor(0, 0).alpha() == 0
    icon_key = button.icon().cacheKey()

    assert widget.centralWidget().palette().color(QPalette.ColorRole.Window).name() == "#f6f7f9"
    assert widget.service_tickets_page.table.palette().color(QPalette.ColorRole.Base).name() == "#ffffff"
    assert button.toolTip() == "Switch to dark theme"
    button.click()
    qapp.processEvents()
    assert widget.theme.is_dark
    assert settings.get_dark_mode()
    assert "MPMD_DARK_MODE='1'" in (tmp_path / ".env").read_text(encoding="utf-8")
    assert qapp.palette().color(QPalette.ColorRole.Window).name() == "#252525"
    assert widget.centralWidget().palette().color(QPalette.ColorRole.Window).name() == "#252525"
    assert widget.service_tickets_page.table.palette().color(QPalette.ColorRole.Base).name() == "#1c1c1c"
    assert button.icon().cacheKey() == icon_key
    assert button.toolTip() == "Switch to light theme"
    button.click()
    qapp.processEvents()
    assert not widget.theme.is_dark
    assert not settings.get_dark_mode()
    assert "MPMD_DARK_MODE='0'" in (tmp_path / ".env").read_text(encoding="utf-8")
    assert qapp.palette().color(QPalette.ColorRole.Window).name() == "#f6f7f9"
    assert widget.service_tickets_page.table.palette().color(QPalette.ColorRole.Base).name() == "#ffffff"
    assert button.icon().cacheKey() == icon_key
    assert button.toolTip() == "Switch to dark theme"


def test_window_starts_with_saved_dark_theme(qtbot, monkeypatch, ticket_database, qapp):
    class SiteRepository:
        def list_by_name(self):
            return [{"ID": 1, "SiteName": "First"}]

    monkeypatch.setenv("MPMD_DARK_MODE", "1")
    monkeypatch.setattr("ui.main_window.Sites", SiteRepository)
    widget = main_window.MainWindow()
    qtbot.addWidget(widget)
    assert widget.theme.is_dark
    assert qapp.palette().color(QPalette.ColorRole.Window).name() == "#252525"
    assert widget.theme_button.toolTip() == "Switch to light theme"


def test_filter_dropdown_lists_follow_theme(window, qapp):
    widget, _ = window
    page = widget.service_tickets_page
    dropdowns = (page.submitter_filter, page.ticket_type_filter, page.department_filter, page.assignee_filter)
    for dark, text, base in ((True, "#f0f0f0", "#1c1c1c"), (False, "#1a1d21", "#ffffff")):
        widget.theme.set_dark(dark)
        qapp.processEvents()
        for dropdown in dropdowns:
            dropdown.showPopup()
            qapp.processEvents()
            palette = dropdown.view().palette()
            assert palette.color(QPalette.ColorRole.Text).name() == text
            assert palette.color(QPalette.ColorRole.Base).name() == base
            dropdown.hidePopup()


def test_light_checkbox_border_is_dark_without_changing_indicator_size(window, qapp, qtbot):
    widget, _ = window
    checkbox = QCheckBox("Example")
    qtbot.addWidget(checkbox)
    checkbox.show()
    qtbot.waitExposed(checkbox)

    def indicator(control):
        option = QStyleOptionButton()
        option.initFrom(control)
        rect = control.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, control)
        image = control.grab().toImage()
        return rect, image

    existing = widget.service_tickets_page.show_completed_checkbox
    existing_rect, existing_image = indicator(existing)
    assert existing_image.pixelColor(existing_rect.left(), existing_rect.center().y()).name() == "#5c626a"
    rect, unchecked = indicator(checkbox)
    assert unchecked.pixelColor(rect.left(), rect.center().y()).name() == "#5c626a"
    checkbox.setChecked(True)
    qapp.processEvents()
    _, checked = indicator(checkbox)
    assert checked.pixelColor(rect.left(), rect.center().y()).name() == "#5c626a"
    assert any(unchecked.pixelColor(x, y) != checked.pixelColor(x, y)
               for x in range(rect.left() + 2, rect.right() - 1)
               for y in range(rect.top() + 2, rect.bottom() - 1))
    checkbox.setEnabled(False)
    _, disabled = indicator(checkbox)
    assert disabled.pixelColor(rect.left(), rect.center().y()).name() == "#9da2a9"
    checkbox.setEnabled(True)
    widget.theme.set_dark(True)
    qapp.processEvents()
    dark_rect, dark_image = indicator(checkbox)
    assert dark_rect.size() == rect.size()
    assert checkbox.palette().color(QPalette.ColorRole.Window).name() == "#252525"
    assert dark_image.pixelColor(dark_rect.left(), dark_rect.center().y()).name() != "#5c626a"
    widget.theme.set_dark(False)
    qapp.processEvents()
    _, light_image = indicator(checkbox)
    assert light_image.pixelColor(rect.left(), rect.center().y()).name() == "#5c626a"


def test_theme_save_failure_keeps_current_palette(window, monkeypatch, caplog):
    widget, _ = window
    monkeypatch.setattr("ui.main_window.save_dark_mode", Mock(side_effect=OSError("read-only")))
    warning = Mock()
    monkeypatch.setattr(main_window.QMessageBox, "warning", warning)
    widget.theme_button.click()
    assert not widget.theme.is_dark
    assert not settings.get_dark_mode()
    assert widget.theme_button.toolTip() == "Switch to dark theme"
    warning.assert_called_once()
    assert "Unable to save theme setting" in caplog.text


def test_settings_applies_saved_theme_without_reloading_data(window, monkeypatch, ticket_database, qapp):
    widget, _ = window
    before = len(ticket_database.queries)
    dialog = Mock()

    def save_and_accept():
        settings.save_application_preferences("INFO", True)
        return QDialog.DialogCode.Accepted

    dialog.exec.side_effect = save_and_accept
    monkeypatch.setattr("ui.main_window.SettingsDialog", Mock(return_value=dialog))
    widget.tabs.setCurrentIndex(1)
    widget.settings_button.click()
    assert widget.theme.is_dark
    assert qapp.palette().color(QPalette.ColorRole.Window).name() == "#252525"
    assert widget.theme_button.toolTip() == "Switch to light theme"
    assert len(ticket_database.queries) == before


def test_settings_form_reflects_theme_button_selection(window, qtbot):
    widget, _ = window
    widget.theme_button.click()
    dialog = main_window.SettingsDialog(widget)
    qtbot.addWidget(dialog)
    assert dialog.dark_mode_checkbox.isChecked()


@pytest.mark.parametrize("result", [QDialog.DialogCode.Rejected, QDialog.DialogCode.Accepted])
def test_settings_dialog_does_not_reload_database(window, monkeypatch, result):
    widget, _ = window
    dialog = Mock()
    dialog.exec.return_value = result
    factory = Mock(return_value=dialog)
    monkeypatch.setattr("ui.main_window.SettingsDialog", factory)
    load_user = Mock()
    load_sites = Mock()
    refresh = Mock()
    monkeypatch.setattr(widget, "_load_current_user", load_user)
    monkeypatch.setattr(widget, "_load_sites", load_sites)
    monkeypatch.setattr("ui.pages.service_tickets.ServiceTicketsPage.refresh_data", refresh)
    widget.settings_button.click()
    factory.assert_called_once_with(widget)
    dialog.exec.assert_called_once_with()
    load_user.assert_not_called()
    load_sites.assert_not_called()
    refresh.assert_not_called()


def test_missing_user_displays_placeholder(window, monkeypatch):
    widget, _ = window
    monkeypatch.setattr("ui.main_window.get_current_user", lambda: None)
    widget._load_current_user()
    assert widget.user_details_label.text() == "Not found, Unknown"


def test_null_name_and_user_type_display_placeholders(window, monkeypatch):
    widget, _ = window
    user = SimpleNamespace(full_name=None, first_name=None, last_name="Smith", user_type_id=None, is_admin=None)
    monkeypatch.setattr("ui.main_window.get_current_user", lambda: user)
    monkeypatch.setattr("ui.main_window.get_user_type_by_id", Mock(side_effect=AssertionError("unexpected lookup")))
    widget._load_current_user()
    assert widget.user_details_label.text() == "Smith, Unknown"


def test_missing_user_type_displays_placeholder(window, monkeypatch):
    widget, _ = window
    monkeypatch.setattr("ui.main_window.get_user_type_by_id", lambda user_type_id: None)
    widget._load_current_user()
    assert widget.user_details_label.text() == "Ada Smith, Unknown"


def test_user_lookup_failure_is_reported(window, monkeypatch, caplog):
    widget, _ = window
    monkeypatch.setattr("ui.main_window.get_current_user", Mock(side_effect=RuntimeError("user query failed")))
    widget._load_current_user()
    assert widget.user_details_label.text() == "Unavailable, Unavailable"
    assert "Unable to load current user" in caplog.text


def test_user_type_failure_keeps_user_name(window, monkeypatch, caplog):
    widget, _ = window
    monkeypatch.setattr("ui.main_window.get_user_type_by_id", Mock(side_effect=RuntimeError("type query failed")))
    widget._load_current_user()
    assert widget.user_details_label.text() == "Ada Smith, Unavailable"
    assert "Unable to load current user type" in caplog.text


def test_site_query_failure_is_reported(qtbot, monkeypatch, ticket_database, caplog):
    class FailingSites:
        def list_by_name(self):
            raise RuntimeError("site query failed")

    monkeypatch.setattr("ui.main_window.Sites", FailingSites)
    widget = main_window.MainWindow()
    qtbot.addWidget(widget)
    assert widget.site_combo.count() == 0
    assert widget.statusBar().currentMessage() == "Unable to load sites"
    assert "Unable to load sites" in caplog.text
