"""Administration pages opened from the wrench menu."""

from ui.dialogs.admin.departments import DepartmentsDialog
from ui.dialogs.admin.metrology_machine_types import MetrologyMachineTypesDialog
from ui.dialogs.admin.metrology_machines import MetrologyMachinesDialog
from ui.dialogs.admin.metrology_probes import MetrologyProbesDialog
from ui.dialogs.admin.probe_tip_angles import ProbeTipAnglesDialog
from ui.dialogs.admin.schedules import SchedulesDialog
from ui.dialogs.admin.service_ticket_types import ServiceTicketTypesDialog
from ui.dialogs.admin.sites import SitesDialog
from ui.dialogs.admin.task_types import TaskTypesDialog
from ui.dialogs.admin.users import UsersDialog
from ui.dialogs.admin.vendors import VendorsDialog

# Menu order; the flag marks pages that require an administrator.
ADMIN_PAGES = (
    (SchedulesDialog, False),
    (ProbeTipAnglesDialog, False),
    (UsersDialog, True),
    (DepartmentsDialog, True),
    (SitesDialog, True),
    (TaskTypesDialog, True),
    (ServiceTicketTypesDialog, True),
    (MetrologyProbesDialog, True),
    (MetrologyMachinesDialog, True),
    (MetrologyMachineTypesDialog, True),
    (VendorsDialog, True),
)
