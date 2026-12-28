"""Compatibility imports for the entity-specific data-access classes."""

from data.departments import Departments
from data.programming_tickets import ProgrammingTickets
from data.service_statuses import ServiceStatuses
from data.service_ticket_notes import ServiceTicketNotes
from data.service_tickets import ServiceTickets
from data.service_types import ServiceTypes
from data.sites import Sites
from data.task_notes import TaskNotes
from data.task_statuses import TaskStatuses
from data.task_time_entries import TaskTimeEntries
from data.task_types import TaskTypes
from data.tasks import Tasks
from data.user_types import UserTypes
from data.users import Users

__all__ = [
    "Departments", "ProgrammingTickets", "ServiceStatuses", "ServiceTicketNotes",
    "ServiceTickets", "ServiceTypes", "Sites", "TaskNotes", "TaskStatuses",
    "TaskTimeEntries", "TaskTypes", "Tasks", "UserTypes", "Users",
]
