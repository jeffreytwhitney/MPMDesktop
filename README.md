# MPMDesktop

## Running the application

Install the runtime dependencies with `python -m pip install -r requirements.txt`,
then run `python MPMDesktop.py`.

## Building the Windows executable

Install the development dependencies with
`python -m pip install -r requirements-dev.txt`, ensure `db.env` exists in the
project directory, then run `.\build_executable.ps1`. The executable is written
to `output\MPMDesktop.exe` and contains `db.env` as its default database
configuration. Each successful build copies the project `.env` to `output`,
overwriting any existing `output\.env`. Rebuild after changing bundled defaults.
`MPMDesktop.ico` supplies the executable icon; `MPMDesktop.png` is bundled
for the main-window icon.

**Bundling does not protect credentials.** Anyone with the executable can
extract its contents. Treat the executable, `db.env`, and any external override
as sensitive; the database values are Base64-encoded, not encrypted. Both
`db.env` and the build output are excluded from Git.

## Email

`EmailService` renders HTML from database templates, then sends it through the
default account in a configured **classic Outlook for Windows** profile. The
four service-ticket events and the probe re-order email render locally; other
mapped events still require their SQL Server email procedures. Outlook may display security prompts, and a
successful `Send` means Outlook accepted the message, not that it was delivered.
The caller supplies the subject and recipient addresses. Adding or editing a service
ticket, or adding a note, sends a notification after the save; other ticket and task
actions are not yet connected.

```python
from lib.email_sender import EmailService

EmailService().send(
    "NEW_SERVICE_TICKET",
    ticket_id=42,
    to=["recipient@example.com"],
    cc=["copy@example.com"],
    subject="New service ticket",
)
```

`data.email_messages.EmailMessages().render(event, **parameters)` can generate
the body without sending it. Pass the procedure's input parameter names; for
task events, `user_id` is the acting user's employee number, whereas group task
events use the user's database ID. Group task events also require `project_id`,
`task_count`, and a comma-separated `task_id_list`. Optional procedure
parameters retain their database defaults. The mapped events and their
parameters are defined in `data\email_messages.py`; row templates are composed
by their parent renderers, not sent independently. `GROUP_UPDATE_REQUESTED` is
not mapped because its generator could not be established from the supplied SQL.
Database errors, empty bodies, unresolved Outlook recipients, and send errors
are reported to the caller.

## Administration menu

Metrology programmers and calibration technicians (user types 1 and 2) see a
wrench button below the tabs. Schedules and Probe and Tip Angles are available
to all of them; the other menu items require an administrator (`IsAdmin = 1`).
The Users page supports site, user-type, department and inactive-user filters,
sorting, and pagination. Add a user with **+ Add User**, or double-click a row
to edit it. Department and user type are read-only when editing. Employee
numbers and network usernames must be unique across sites, including inactive
records. Deactivating a user clears both values in the database, as in the
existing update procedure; the form retains them until saved.

## Theme and settings

Use the half-light, half-dark circle below the tabs to switch
between the application's light and dark themes. The selection is saved as
`MPMD_DARK_MODE` in `.env` (`1` for dark, `0` for light).
The gear button opens logging and appearance settings. Saving applies both
immediately; Cancel leaves them unchanged. Site
and service-ticket queries use the configured database, which must contain the
required MPM tables and views. The Department filter lists departments for the
selected site; choose the blank option to remove that filter.
Select **Exclude Gaging** to limit service tickets to ticket types 1, 2, 7,
and 8.
The Assignee filter lists active metrology users from all sites; choose
**Unassigned** for tickets with no assignee, or the blank option for all tickets.
The Submitted By filter lists active submitters for the selected site using
`dbo.qryActiveServiceTicketSubmittors`; its blank option removes the filter.
The Ticket Type filter lists `dbo.qryActiveServiceTypes`; its blank option
removes the type filter. Exclude Gaging still applies when a type is selected.

## Programming tasks

The Tasks tab uses `qryTaskList` and `qryTaskSummary` for the selected site,
with filters, sortable columns and pagination. Its initial sort places currently
running tasks first, then orders by due date. **Show Completed** switches to
completed or cancelled tasks; **Exclude Waiting** excludes status ID 3, as in
the existing task-list procedure. The assignee filter and Exclude Waiting setting
are saved to `.env` as `MPMD_TASKS_ASSIGNED_TO_DEFAULT` (a user ID, `-1` for
unassigned, or blank for all) and `MPMD_TASKS_EXCLUDE_WAITING` (`0` or `1`).

Overdue tasks are red; otherwise waiting tasks are blue, started tasks are green,
and started tasks older than one calendar month are orange. Ticket and part
number links open placeholder editing forms, and **Add Time** opens a placeholder.
**Add Note** saves a note directly to `tblTaskNotes` using the active current
user's employee number; it does not send an email. **1F** opens the part number
in 1Factory. The database account needs the corresponding table and view permissions.

## Editing service tickets

Double-click a row to edit the ticket. Any active user can add notes to an open
ticket; only metrology programmers and metrology calibration technicians can
change its status or assignee. Completed and cancelled tickets are read-only.

Completing a CMM Down or Contracer Down ticket also records the probes replaced.
The ticket's broken probe is preselected with a count of 1; blank or zero rows are
ignored. Saving reduces `tblMetrologyProbes.CurrentQuantity` (never below zero).
If a replaced probe is then at or below its `ReorderQuantity`, the site's metrology
address is emailed `REORDER_PROBE`, listing all the site's probes that need
ordering. Probes marked `IsOrdered` or with no reorder quantity are skipped.

Adding a note emails `ADD_SERVICE_NOTE`; saving changes to the subject, details,
status or assignee emails `UPDATE_SERVICE_TICKET`. Both go to the site's metrology
address and the ticket department's `CellLeadCCList` (omitted for the Metrology
department), with the ticket's Carbon Copy List on CC.

## Refreshing

The circular-arrows button next to the site list refreshes the current tab. The tab
also refreshes when you switch to it or return to MPMDesktop from another
application, unless a dialog is open.

## Adding service tickets

The **Add Service Ticket** button, to the left of the Service Tickets checkboxes,
opens a modal form in `ui\dialogs`. Choose a department, contact, due date and
ticket type, then enter a subject and optional details (up to 2,000 characters).
Department, Contact Name, Due Date, Ticket Type and Ticket Subject are required.
Departments and active contacts come from the selected site.

**CMM Down** adds CMM, Broken Probe, Part Number, Operator, and Operator Employee
Number fields. The CMM, part number and both operator fields are required.
**Contracer Down** adds Contracer and Broken Tip fields; the Contracer is required.
Broken Probe and Broken Tip are optional. Equipment choices are active records
for the selected site and service type, using the metrology machine-type mappings.
The existing database uses `CMMDownID` and `CMMDownBrokenProbeID` for both kinds
of equipment.

Save inserts the ticket directly into `dbo.tblServiceTicket` and refreshes the list
without changing its filters. Service-ticket updates also use direct SQL; the
database account needs the corresponding table permissions. The current Windows account must match an active
MPM user with an employee number for the update audit field. Cancel makes no
changes.

**Carbon Copy List**, below Ticket Details, starts with one optional dropdown of
all active users across sites. Use **Add Person** to add rows or **Remove** to
remove a selection. Selected users must have an email address. Duplicate addresses
are included only once; blank rows are ignored. The addresses are stored as a
semicolon-separated `CarbonCopyEmailList` (up to 2,000 characters).

After creation, the form calls `EmailService` with `NEW_SERVICE_TICKET` and the
new ticket ID. `data.email_messages` renders the body locally from the database
template and ticket data; Outlook sends it to the selected
site's `MetrologyEmailAddress` with the selected users on CC.
The subject is `New Service Ticket <TicketNumber>: '<TicketName>'`, using the
saved ticket's generated number and subject, not its internal database ID.
`Sites.get_metrology_email_by_site_id(site_id)` supplies that address.
If lookup, rendering or sending fails, the form reports that the ticket was
saved but the email could not be confirmed, then closes and refreshes the list.
It does not create the ticket again.

## Data access

Forms use the SQLAlchemy Core classes in the entity-specific `data` modules
rather than issuing SQL. `ProgrammingTickets` represents `tblProject`;
`ServiceTickets` and `ServiceTicketList` both live in `data.service_tickets`.
The other modules cover departments, sites, programming tasks, task notes and
time entries, users, types, statuses, and service-ticket notes.

Entity classes provide `get(id)`, `add(**values)`, and `update(**values)`.
Queries return database column names and values as dictionaries; `get` returns
`None` when there is no match. List classes for users, departments, notes,
sites, and types provide both `list(**filters)` and `page(...)`. Task and
programming-ticket lists are paginated; the exception is
`TaskList.for_programming_ticket(id)`, which returns all tasks whose `ProjectID`
matches the programming ticket ID. The obsolete `tblTask.TicketNumber` column
is not exposed. Service-ticket lists use the existing
grid-specific paginated query. Status lists provide unpaginated lookups only.

For generic list queries, filter and sort names are exact database column names
and values are parameterized. Pages include `records`, `total_rows`, `page`,
and `total_pages`; requested pages past the end are clamped to the last page.
Sorting defaults to `ID` and uses `ID` as a tie-breaker for other fields:

```python
from data.programming_tickets import ProgrammingTicketList
from data.task_notes import TaskNotes
from data.tasks import TaskList
from data.users import UserList

programmers = UserList().list(UserTypeID=1)
user_page = UserList().page(page=1, page_size=25, sort_by="LName", UserTypeID=1)
ticket_page = ProgrammingTicketList().page(page=1, page_size=25, SiteID=1)
tasks = TaskList().for_programming_ticket(ticket_page.records[0]["ID"])
note_id = TaskNotes().add(
    task_id=tasks[0]["ID"],
    task_note="Work started",
    is_note_automated=0,
    update_employee_number="12345",
)
```

For sorted ID/name choices, use the list classes' `get_all_departments`,
`get_all_sites`, `get_all_task_statuses`, `get_all_user_types`,
`get_all_task_types`, and `get_all_service_statuses` methods. Task types and
service statuses also have `get_active_task_types` and
`get_active_service_statuses`. The supplied department, site, task-status and
user-type tables have no active flag, so no active-only lookup is provided.
These methods return `NameOption(id, name)` tuples, sorted by name using the
database collation and then by ID; nullable names remain `None`.

`UserList` also provides `get_active_metrology_users`,
`get_active_metrology_programmers`, `get_active_quality_engineers_by_department`,
`get_active_cell_leads_by_department`, and
`get_active_manufacturing_engineers_by_department`. The department methods
take a department ID. These return the same ID/name tuples, with user names in
the database's `DisplayName` (last name, first name) format.

Most `add(**values)` and `update(**values)` methods call the existing stored procedures
inside a transaction, preserving their validation and side effects. Arguments
are the procedure's parameter names, including capitalization, and all must be
supplied even if a value is `None`. The names can be inspected through
`Tasks.add_procedure.parameters` or `Tasks.update_procedure.parameters`.
Creates return the new ID when the procedure provides one; adding task time
returns `None` because the procedure can update an existing entry instead.
Errors propagate to the caller. Writes without an existing procedure raise
`NotImplementedError`; in particular, notes cannot currently be edited and
status and user-type tables are read-only. The original `data.repositories`
imports remain available. The application does not create or migrate the
database schema.

User maintenance uses direct table queries and writes instead of stored
procedures; its database account needs the corresponding table permissions.
The current account must match an active user with an employee number for
the update audit field. The `ui\pagination.py` widget provides shared page
navigation for server-side lists.

The logging level, theme, and site selection are saved to `.env`. Database settings
can be supplied in an external `db.env` alongside the application or
executable; editing it requires an application restart. The application
directory must be writable when saving settings. For each database setting,
the startup precedence is: process environment, external `db.env`, bundled
`db.env`, then the legacy `.env`. Other settings retain their existing
process-environment-over-`.env` precedence. Database settings left in an
older `.env` still work. Saving the logging level does not change database
settings or create a `db.env` override. Restrict access to the settings files.

## Users

`data.users` provides `User` and `UserType` models and read-only lookups by ID,
network name, and current OS account. On Windows, the current account name is
obtained from Windows without a domain prefix; `tblUser.NetworkUserName` must
store that form. Matching follows the database column's collation. No match
returns `None`, duplicate matches raise `ValueError`, and database errors
propagate to the caller. The user-type lookup assumes the table is named
`dbo.tblUserType` and has `ID` and `UserType` columns.

The main window displays the current user's name and user type at startup, with
placeholders when details cannot be found or loaded. The lookup returns inactive
users too, preserving the nullable database values. It does not enforce
permissions; no access rules, subtype behavior, or treatment of inactive/unknown
users have been defined. A local account name lookup alone is not a secure
authentication boundary against a user who can modify the application or its
database access.

## Running the tests

Install the development dependencies and run pytest from the project directory:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
```

The tests use pytest-qt and default to Qt's offscreen platform; an explicitly
configured `QT_QPA_PLATFORM` takes precedence. They use mocked SQL Server
connections and an in-memory SQLite database, do not load the application's
`.env` file, and write test configuration only to temporary directories. A
live database is not required.

If pytest reports a Windows permission error during temporary-directory cleanup,
run it with a new, dedicated temporary directory instead:

```powershell
$testTemp = Join-Path $env:TEMP ("mpmdesktop-tests-" + [guid]::NewGuid())
python -m pytest --basetemp $testTemp
Remove-Item -LiteralPath $testTemp -Recurse -Force
```

Pytest deletes the directory passed to `--basetemp` if it already exists, so
do not point it at a directory containing files you want to keep.

