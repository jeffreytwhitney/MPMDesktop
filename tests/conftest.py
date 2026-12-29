import os
from types import SimpleNamespace
from unittest.mock import patch

import pytest

# Configure Qt before importing PyQt6; an explicit caller setting takes precedence.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# lib.db loads configuration at import time. Do not read the user's real .env,
# and use valid dummy values even when the caller has invalid DB settings.
_DUMMY_SETTINGS = {
    "MPMD_DB_SERVER": "",
    "MPMD_DB_USER": "",
    "MPMD_DB_PASSWORD": "",
    "MPMD_DB_NAME": "",
    "SDR_DB_SERVER": "",
}
with patch("dotenv.load_dotenv", return_value=False), patch.dict(os.environ, _DUMMY_SETTINGS):
    import lib.db as db_module


@pytest.fixture(autouse=True)
def prevent_external_database(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("Tests must not connect to a real database")

    monkeypatch.setattr(db_module.pymssql, "connect", blocked)
    monkeypatch.setenv("MPMD_SITE_ID", "1")


@pytest.fixture
def ticket_database(monkeypatch):
    """Record service-ticket requests and return deterministic test data."""
    from ui.pages import service_tickets
    from data.service_tickets import ServiceTicketPage

    state = SimpleNamespace(
        count=63,
        records=[{"TicketNumber": 42, "TicketName": "Dave's ticket"}],
        queries=[],
        error=None,
    )

    class FakeTickets:
        def page(self, **params):
            if state.error:
                raise state.error
            state.queries.append(params)
            total_pages = max(1, (state.count + params["page_size"] - 1) // params["page_size"])
            return ServiceTicketPage(state.records, state.count, min(params["page"], total_pages), total_pages)

    class FakeDepartments:
        def get_departments_for_site(self, site_id):
            from data.base import NameOption
            return [NameOption(10, "Assembly"), NameOption(20, "Weld")] if site_id == 7 else [
                NameOption(30, "Other")
            ]

    class FakeUsers:
        def get_active_metrology_users(self):
            from data.base import NameOption
            return [NameOption(100, "Alpha, Bea"), NameOption(200, "Zulu, Amy")]

        def get_active_service_ticket_submitters(self, site_id):
            from data.base import NameOption
            return [NameOption(101, "Alice"), NameOption(102, "Bob")] if site_id == 7 else [
                NameOption(103, "Carol")
            ]

    class FakeServiceTypes:
        def get_active_service_types(self):
            from data.base import NameOption
            return [NameOption(1, "CMM Down"), NameOption(3, "Gaging")]

    monkeypatch.setattr(service_tickets, "ServiceTicketList", FakeTickets)
    monkeypatch.setattr(service_tickets, "DepartmentList", FakeDepartments)
    monkeypatch.setattr(service_tickets, "UserList", FakeUsers)
    monkeypatch.setattr(service_tickets, "ServiceTypeList", FakeServiceTypes)
    monkeypatch.setattr(service_tickets, "get_site_id", lambda: 7)
    return state


@pytest.fixture
def ticket_page(qtbot, ticket_database):
    from ui.pages.service_tickets import ServiceTicketsPage

    page = ServiceTicketsPage()
    qtbot.addWidget(page)
    page.resize(1100, 650)
    page.show()
    qtbot.waitExposed(page)
    return page
