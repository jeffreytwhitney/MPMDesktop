"""Local renderer for the probe re-order email templates."""

from sqlalchemy import select
from sqlalchemy.engine import Connection

from data import schema
from data.email_service_tickets import ServiceTicketEmail, _replace
from data.metrology_equipment import needs_reorder


class ReorderProbeEmail(ServiceTicketEmail):
    def render(self, *, site_id: int) -> str:
        template = self.template("REORDER_PROBE")
        row_template = self.template("REORDER_PROBE_ROW")
        probes = schema.metrology_probes
        rows = self.connection.execute(
            select(probes.c.ProbeName, probes.c.CurrentQuantity, probes.c.ReorderQuantity)
            .where(probes.c.SiteID == site_id, *needs_reorder())
            .distinct()
            .order_by(probes.c.ProbeName)
        ).mappings().all()
        if not rows:
            raise ValueError(f"No probes need to be re-ordered for site {site_id}")
        values = {
            "CountOfProbes": len({row["ProbeName"] for row in rows}),
            "ProbeRows": "".join(
                _replace(row_template, {
                    "ProbeName": row["ProbeName"], "CurrentStock": row["CurrentQuantity"],
                    "ReorderThreshold": row["ReorderQuantity"],
                })
                for row in rows
            ),
        }
        if site_id in (1, 2):
            values["SITECODE"] = {1: "CR", 2: "ANK"}[site_id]
        return _replace(template, values)
