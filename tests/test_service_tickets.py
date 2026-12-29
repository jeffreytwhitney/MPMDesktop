from datetime import datetime

import pytest
from PyQt6.QtCore import QPoint, Qt

from ui.pages.service_tickets import ServiceTicketsPage


def click_header(qtbot, page, index):
    header = page.table.horizontalHeader()
    x = header.sectionViewportPosition(index) + header.sectionSize(index) // 2
    qtbot.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(x, header.height() // 2))


def test_initial_query_and_filter_row(ticket_page, ticket_database):
    page = ticket_page
    request = ticket_database.queries[0]
    assert page.table.columnCount() == 12
    assert page.table.rowCount() == 2
    assert page.table.cellWidget(0, 0) is page.ticket_number_filter
    assert page.table.cellWidget(0, 1) is page.ticket_name_filter
    assert page.table.cellWidget(0, 2) is page.submitter_filter
    assert page.table.cellWidget(0, 3) is page.ticket_type_filter
    assert page.table.cellWidget(0, 4) is page.department_filter
    assert page.table.cellWidget(0, 6) is page.assignee_filter
    assert page.table.item(1, 0).text() == "42"
    assert page.table.item(1, 1).text() == "Dave's ticket"
    assert "goldenrod" in page.ticket_name_filter.styleSheet()
    assert request == {
        "site_id": 7, "show_completed": False, "ticket_number": "", "ticket_name": "",
        "department_id": None, "submitter_id": None, "ticket_type_id": None,
        "assignee_id": None, "unassigned": False,
        "exclude_gaging": False, "sort_column": 0,
        "descending": True, "page": 1, "page_size": 25,
    }
    assert page.summary_label.text() == "Showing 1-25 of 63"
    assert page.table.horizontalHeader().sortIndicatorOrder() == Qt.SortOrder.DescendingOrder


def test_footer_centers_pagination_and_keeps_actions_on_right(ticket_page, qtbot):
    page = ticket_page

    def check_layout():
        left = page.first_button.geometry().left()
        right = page.summary_label.geometry().right()
        assert abs((left + right) / 2 - page.width() / 2) <= 3
        assert page.settings_button.x() > page.theme_button.x() > right
        assert abs(page.theme_button.geometry().center().y() - page.first_button.geometry().center().y()) <= 1

    check_layout()
    page.resize(1400, 650)
    qtbot.wait(20)
    check_layout()
    page.page_size_combo.setCurrentText("100")
    qtbot.wait(20)
    check_layout()


@pytest.mark.parametrize("column", range(12))
def test_each_header_sorts_in_both_directions(qtbot, ticket_page, ticket_database, column):
    page = ticket_page
    click_header(qtbot, page, column)
    assert page.sort_order == Qt.SortOrder.AscendingOrder
    assert page.table.horizontalHeader().sortIndicatorSection() == column
    assert page.table.horizontalHeader().sortIndicatorOrder() == Qt.SortOrder.AscendingOrder
    assert ticket_database.queries[-1]["sort_column"] == column
    assert not ticket_database.queries[-1]["descending"]
    click_header(qtbot, page, column)
    assert page.sort_order == Qt.SortOrder.DescendingOrder
    assert ticket_database.queries[-1]["sort_column"] == column
    assert ticket_database.queries[-1]["descending"]


def test_switching_sort_columns_uses_defaults_and_resets_page(qtbot, ticket_page, ticket_database):
    ticket_page.go_to_page(2)
    click_header(qtbot, ticket_page, 1)
    assert ticket_page.current_page == 1
    assert ticket_page.sort_order == Qt.SortOrder.AscendingOrder
    assert ticket_database.queries[-1]["sort_column"] == 1
    assert ticket_database.queries[-1]["page"] == 1
    ticket_page.go_to_page(2)
    click_header(qtbot, ticket_page, 0)
    assert ticket_page.current_page == 1
    assert ticket_page.sort_order == Qt.SortOrder.DescendingOrder
    assert ticket_page.table.horizontalHeader().sortIndicatorSection() == 0
    assert ticket_page.table.horizontalHeader().sortIndicatorOrder() == Qt.SortOrder.DescendingOrder
    assert ticket_database.queries[-1]["sort_column"] == 0
    assert ticket_database.queries[-1]["descending"]
    assert ticket_database.queries[-1]["page"] == 1
    click_header(qtbot, ticket_page, 0)
    assert ticket_page.sort_order == Qt.SortOrder.AscendingOrder
    assert not ticket_database.queries[-1]["descending"]
    click_header(qtbot, ticket_page, 1)
    click_header(qtbot, ticket_page, 0)
    assert ticket_page.sort_order == Qt.SortOrder.DescendingOrder
    assert ticket_database.queries[-1]["descending"]


def test_filters_are_debounced_parameterized_and_survive_refresh(qtbot, ticket_page, ticket_database):
    page = ticket_page
    page.go_to_page(2)
    before = len(ticket_database.queries)
    page.ticket_number_filter.setText("12%_[\\")
    page.ticket_name_filter.setText("dAvE")
    assert page.current_page == 1
    qtbot.waitUntil(lambda: len(ticket_database.queries) == before + 1, timeout=1500)
    request = ticket_database.queries[-1]
    assert request["ticket_number"] == "12%_[\\"
    assert request["ticket_name"] == "dAvE"
    assert page.table.cellWidget(0, 1).text() == "dAvE"
    page.show_completed_checkbox.setChecked(True)
    assert ticket_database.queries[-1]["show_completed"]
    assert ticket_database.queries[-1]["ticket_number"] == request["ticket_number"]


def test_clearing_filter_removes_predicate(qtbot, ticket_page, ticket_database):
    page = ticket_page
    page.ticket_name_filter.setText("test")
    page.refresh_data()
    page.ticket_name_filter.clear()
    page.refresh_data()
    assert ticket_database.queries[-1]["ticket_name"] == ""


def test_exclude_gaging_refreshes_and_resets_page(ticket_page, ticket_database):
    page = ticket_page
    assert page.exclude_gaging_checkbox.text() == "Exclude Gaging"
    assert not page.exclude_gaging_checkbox.isChecked()
    page.go_to_page(2)
    page.exclude_gaging_checkbox.setChecked(True)
    assert page.current_page == 1
    assert ticket_database.queries[-1]["exclude_gaging"] is True
    page.show_completed_checkbox.setChecked(True)
    assert ticket_database.queries[-1]["exclude_gaging"] is True
    assert ticket_database.queries[-1]["show_completed"] is True
    page.exclude_gaging_checkbox.setChecked(False)
    assert ticket_database.queries[-1]["exclude_gaging"] is False


def test_ticket_type_filter_and_site_change(qtbot, ticket_page, ticket_database, monkeypatch):
    from ui.pages import service_tickets

    page = ticket_page
    assert [page.ticket_type_filter.itemText(i) for i in range(page.ticket_type_filter.count())] == [
        "", "CMM Down", "Gaging",
    ]
    page.go_to_page(2)
    page.ticket_type_filter.setCurrentIndex(2)
    assert page.current_page == 1
    qtbot.waitUntil(lambda: ticket_database.queries[-1]["ticket_type_id"] == 3, timeout=1500)
    page.exclude_gaging_checkbox.setChecked(True)
    assert ticket_database.queries[-1]["ticket_type_id"] == 3
    assert ticket_database.queries[-1]["exclude_gaging"] is True
    monkeypatch.setattr(service_tickets, "get_site_id", lambda: 8)
    page.refresh_data()
    assert page.ticket_type_filter.currentData() == 3
    assert page.ticket_type_filter.count() == 3
    assert ticket_database.queries[-1]["ticket_type_id"] == 3
    page.ticket_type_filter.setCurrentIndex(0)
    page.refresh_data()
    assert ticket_database.queries[-1]["ticket_type_id"] is None


def test_submitter_filter_and_site_change(qtbot, ticket_page, ticket_database, monkeypatch):
    from ui.pages import service_tickets

    page = ticket_page
    assert [page.submitter_filter.itemText(i) for i in range(page.submitter_filter.count())] == [
        "", "Alice", "Bob",
    ]
    page.go_to_page(2)
    page.submitter_filter.setCurrentIndex(2)
    assert page.current_page == 1
    qtbot.waitUntil(lambda: ticket_database.queries[-1]["submitter_id"] == 102, timeout=1500)
    page.refresh_data()
    assert page.submitter_filter.currentData() == 102
    page.submitter_filter.setCurrentIndex(0)
    page.refresh_data()
    assert ticket_database.queries[-1]["submitter_id"] is None
    page.submitter_filter.setCurrentIndex(1)
    monkeypatch.setattr(service_tickets, "get_site_id", lambda: 8)
    page.refresh_data()
    assert [page.submitter_filter.itemText(i) for i in range(page.submitter_filter.count())] == [
        "", "Carol",
    ]
    assert page.submitter_filter.currentData() is None
    assert ticket_database.queries[-1]["submitter_id"] is None
    assert ticket_database.queries[-1]["site_id"] == 8


def test_assignee_filter_and_site_change(qtbot, ticket_page, ticket_database, monkeypatch):
    from ui.pages import service_tickets

    page = ticket_page
    assert [page.assignee_filter.itemText(i) for i in range(page.assignee_filter.count())] == [
        "", "Unassigned", "Alpha, Bea", "Zulu, Amy",
    ]
    page.go_to_page(2)
    page.assignee_filter.setCurrentIndex(1)
    assert page.current_page == 1
    qtbot.waitUntil(lambda: ticket_database.queries[-1]["unassigned"], timeout=1500)
    assert ticket_database.queries[-1]["assignee_id"] is None
    page.assignee_filter.setCurrentIndex(3)
    page.refresh_data()
    assert ticket_database.queries[-1]["assignee_id"] == 200
    assert ticket_database.queries[-1]["unassigned"] is False
    monkeypatch.setattr(service_tickets, "get_site_id", lambda: 8)
    page.refresh_data()
    assert page.assignee_filter.currentData() == 200
    assert page.assignee_filter.count() == 4
    assert ticket_database.queries[-1]["assignee_id"] == 200
    page.assignee_filter.setCurrentIndex(0)
    page.refresh_data()
    assert ticket_database.queries[-1]["assignee_id"] is None
    assert ticket_database.queries[-1]["unassigned"] is False


def test_department_filter_and_site_change(qtbot, ticket_page, ticket_database, monkeypatch):
    from ui.pages import service_tickets

    page = ticket_page
    assert [page.department_filter.itemText(i) for i in range(page.department_filter.count())] == [
        "", "Assembly", "Weld",
    ]
    page.go_to_page(2)
    page.department_filter.setCurrentIndex(2)
    assert page.current_page == 1
    qtbot.waitUntil(lambda: ticket_database.queries[-1]["department_id"] == 20, timeout=1500)
    page.refresh_data()
    assert page.department_filter.currentData() == 20
    page.department_filter.setCurrentIndex(0)
    page.refresh_data()
    assert page.department_filter.currentText() == ""
    assert ticket_database.queries[-1]["department_id"] is None
    page.department_filter.setCurrentIndex(1)
    monkeypatch.setattr(service_tickets, "get_site_id", lambda: 8)
    page.refresh_data()
    assert page.department_filter.currentData() is None
    assert page.department_filter.currentText() == ""
    assert page.department_filter.itemText(1) == "Other"
    assert ticket_database.queries[-1]["site_id"] == 8
    assert ticket_database.queries[-1]["department_id"] is None


def test_pagination_boundaries_and_page_size(ticket_page, ticket_database):
    page = ticket_page
    assert [button.text() for button in page.page_buttons] == ["1", "2", "3"]
    assert not page.previous_button.isEnabled()
    page.next_button.click()
    assert page.current_page == 2
    assert ticket_database.queries[-1]["page"] == 2
    page.last_button.click()
    assert page.current_page == 3
    assert page.summary_label.text() == "Showing 51-63 of 63"
    assert not page.next_button.isEnabled()
    page.go_to_page(999)
    assert page.current_page == 3
    page.first_button.click()
    page.go_to_page(-5)
    assert page.current_page == 1
    page.page_size_combo.setCurrentText("50")
    assert page.current_page == 1
    assert ticket_database.queries[-1]["page"] == 1
    assert ticket_database.queries[-1]["page_size"] == 50
    assert [button.text() for button in page.page_buttons] == ["1", "2"]


def test_empty_results_and_page_clamping(ticket_page, ticket_database):
    page = ticket_page
    page.go_to_last_page()
    ticket_database.count = 0
    ticket_database.records = []
    page.refresh_data()
    assert page.current_page == 1
    assert page.table.rowCount() == 1
    assert page.summary_label.text() == "Showing 0-0 of 0"
    assert not page.next_button.isEnabled()
    assert not page.previous_button.isEnabled()


def test_query_failure_keeps_filters_available(ticket_page, ticket_database, caplog):
    ticket_database.error = RuntimeError("database unavailable")
    ticket_page.ticket_name_filter.setText("Dave")
    ticket_page.refresh_data()
    assert ticket_page.summary_label.text() == "Unable to load data"
    assert ticket_page.table.rowCount() == 1
    assert ticket_page.ticket_name_filter.text() == "Dave"
    assert "Unable to load service tickets" in caplog.text


def test_display_fallbacks_dates_and_uniform_row_heights(ticket_page, qtbot):
    ticket_page._populate_table([
        {"InitiatorDisplayName": "Submitter", "LastUpdatedByDisplayName": "Updater",
         "DueDate": datetime(2026, 12, 28, 14, 30), "TicketName": "Long name " * 100},
        {"InitiatorFullName": "Full name", "LastUpdatedByFullName": "Full updater"},
    ])
    qtbot.wait(10)
    table = ticket_page.table
    assert table.item(1, 2).text() == "Submitter"
    assert table.item(1, 10).text() == "Updater"
    assert table.item(1, 8).text() == "12/28/2026 02:30 PM"
    assert table.item(2, 2).text() == "Full name"
    assert table.item(2, 10).text() == "Full updater"
    assert table.rowHeight(0) == table.rowHeight(1) == table.rowHeight(2)
    assert table.item(1, 1).toolTip() == "Long name " * 100


def test_column_resizing_stays_in_viewport(ticket_page, qtbot):
    table = ticket_page.table
    header = table.horizontalHeader()
    qtbot.wait(20)
    before = header.sectionSize(0)
    header.resizeSection(0, before + 20)
    assert header.sectionSize(0) == before + 20
    assert sum(header.sectionSize(i) for i in range(header.count())) <= table.viewport().width()
    ticket_page.resize(800, 650)
    qtbot.wait(20)
    assert sum(header.sectionSize(i) for i in range(header.count())) <= table.viewport().width()
