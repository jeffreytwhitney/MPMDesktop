"""Address and send notifications about changes to an existing service ticket."""

import re
from typing import Any

from data.departments import Departments
from data.metrology_equipment import MetrologyProbes
from data.sites import Sites
from lib.email_sender import EmailService


def _addresses(*lists: str | None) -> list[str]:
    """Split delimited address lists, dropping blanks and duplicates."""
    unique: dict[str, str] = {}
    for value in lists:
        for address in re.split(r"[;,]", value or ""):
            if address.strip():
                unique.setdefault(address.strip().casefold(), address.strip())
    return list(unique.values())


def send_probe_reorder_email(site_id: int, probe_ids: list[int]) -> None:
    """Email metrology if any of the probes just used now needs re-ordering."""
    if not MetrologyProbes().any_need_reorder(probe_ids):
        return
    metrology = Sites().get_metrology_email_by_site_id(site_id)
    EmailService().send(
        "REORDER_PROBE", site_id=site_id, to=_addresses(metrology),
        subject="Probes Need to be Re-ordered!!!",
    )


def send_service_ticket_email(event: str, ticket: dict[str, Any], *, subject: str,
                              **parameters: Any) -> None:
    metrology = Sites().get_metrology_email_by_site_id(ticket["SiteID"])
    department = Departments().get(ticket["DepartmentID"]) or {}
    department_list = None
    # The Metrology department's address is the metrology address.
    if (department.get("DepartmentName") or "").strip().casefold() != "metrology":
        department_list = department.get("CellLeadCCList")
    to = _addresses(metrology, department_list)
    to_keys = {address.casefold() for address in to}
    cc = [address for address in _addresses(ticket.get("CarbonCopyEmailList"))
          if address.casefold() not in to_keys]
    EmailService().send(event, ticket_id=ticket["ID"], to=to, cc=cc, subject=subject, **parameters)
