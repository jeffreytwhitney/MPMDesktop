"""SQLAlchemy representations of the existing database tables and list view.

These are query definitions only; the application does not create the schema.
"""

from sqlalchemy import Column, MetaData, Table

metadata = MetaData()


def _table(name: str, columns: str) -> Table:
    return Table(name, metadata, *(Column(column) for column in columns.split()), schema="dbo")


departments = _table("tblDepartment", """
    ID SiteID DepartmentName ParentID QualityCCList ManufacturingCCList CellLeadCCList
    CreatedTimestamp UpdatedTimestamp UpdateUserID CMMFilePath
""")
programming_tickets = _table("tblProject", """
    ID SiteID ProjectName ProjectDescription DepartmentID PrimaryProjectOwnerID
    SecondaryProjectOwnerID TertiaryProjectOwnerID InitiatorEmployeeID CountOfActiveTasks
    CreatedTimestamp UpdatedTimestamp UpdateUserID TicketNumber CreatedTimestampDisplay
    CreatedTimestampSort UpdatedTimestampDisplay UpdatedTimestampSort CarbonCopyEmailList RequiresModels
""")
sites = _table("tblSite", """
    ID SiteName EmailAddressCCList MetrologyEmailAddress PreventativeMaintenanceDefaultAssignee
""")
task_statuses = _table("tblStatus", """
    ID Status DefaultToTrue IsCompleteOrCancelled CreatedTimestamp UpdatedTimestamp UpdateUserID
""")
tasks = _table("tblTask", """
    ID ProjectID StatusID TaskName DrawingNumber DueDate CustomerRev ManufacturingRev
    Operation ScheduledDueDate EstimatedHours TaskTypeID AssignedToID DateStarted DateCompleted
    ManualDueDate HavePart IUNumber CreatedTimestamp UpdatedTimestamp UpdateUserID
    DateCompletedDisplay DateCompletedSort CreatedTimestampDisplay CreatedTimestampSort
    UpdatedTimestampDisplay UpdatedTimestampSort DateStartedDisplay DateStartedSortSort
    DueDateDisplay DueDateSort ScheduledDueDateDisplay ScheduledDueDateSort CurrentlyRunning
    CurrentlyRunningDisplay
""")
task_notes = _table("tblTaskNotes", """
    ID TaskID TaskNote CreatedTimestamp UpdatedTimestamp UpdateUserID IsNoteAutomated
""")
task_list = _table("qryTaskList", """
    ID ProjectID InitiatorEmployeeID TaskName SiteID ProjectDescription DueDate DepartmentName
    DrawingNumber DateStarted ScheduledDueDate DepartmentID ManualDueDate Status TaskType
    ProjectName StatusID TaskTypeID AssignedToID AssignedToName InitiatorName SumOfHours
    IsCompleteOrCancelled JobNumber ManufacturingRev Operation ProjectTicketNumber CreatedTimestamp
    ScheduledDueDateSort DueDateSort DateStartedSortSort CreatedTimestampSort ProjectNameSearch
    TaskNameSearch CurrentlyRunning CurrentlyRunningDisplay IsInSchedule
""")
task_summary = _table("qryTaskSummary", """
    SiteID TaskType NotStartedCount StartedCount WaitingCount NotScheduledCount UnassignedCount TotalByType
""")
task_time_entries = _table("tblTaskTimeEntry", """
    ID AssignedToID EntryDate TaskID Hours CreatedTimestamp UpdatedTimestamp UpdateUserID
""")
task_types = _table("tblTaskType", """
    ID IsActive TaskType TaskTypeGroupID AverageCompletionHours RequiresJobNumber CreatedTimestamp
    UpdatedTimestamp UpdateUserID IsActiveDisplay RequiresJobNumberDisplay RequiresModels
""")
users = _table("tblUser", """
    ID SiteID DepartmentID UserTypeID IsActive FName LName EmployeeNumber EMailAddress
    NetworkUserName IsAdmin CreatedTimestamp UpdatedTimestamp UpdateUserID FullName ShortName
    DisplayName IsActiveDisplay IsAdminDisplay
""")
user_types = _table("tblUserType", "ID UserType")
service_tickets = _table("tblServiceTicket", """
    ID SiteID TicketNumber TicketName TicketDetails InitiatorID DepartmentID TicketTypeID CMMDownID
    CMMDownPartNumber CMMDownOperatorID CMMDownOperatorName CMMDownBrokenProbeID AssignedToID
    StatusID DueDate CreateTimestamp UpdateTimestamp UpdatedBy CreateTimestampDisplay
    CreateTimestampSort UpdateTimestampDisplay UpdateTimestampSort DueDateDisplay DueDateSort
    CarbonCopyEmailList PurchaseOrderID
""")
service_notes = _table("tblServiceNotes", "ID ServiceTicketID TaskNote CreatedTimestamp UpdateUserID")
service_statuses = _table("tblServiceStatus", "ID ServiceStatus IsActive")
service_ticket_history = _table(
    "qryServiceTicketHistory",
    "ServiceTicketID FieldName ValueFrom ValueTo UpdatedBy CreatedDateStamp ID UpdateByName",
)
service_types = _table("tblServiceType", "ID ServiceType IsActive IsActiveDisplay")
active_service_types = _table("qryActiveServiceTypes", "ID ServiceType")
active_service_ticket_submitters = _table("qryActiveServiceTicketSubmittors", "SiteID ID DisplayName")
metrology_machines = _table("tblMetrologyMachine", """
    ID SiteID MetrologyMachineName IsActive MetrologyMachineTypeID
""")
metrology_machine_types = _table("tblMetrologyMachineType", "ID MetrologyMachineType ServiceTypeID")
metrology_probes = _table("tblMetrologyProbes", """
    ID SiteID ProbeName IsActive CurrentQuantity ReorderQuantity IsActiveDisplay IsOrdered IsOrderedDisplay
""")
metrology_machine_type_probes = _table("tblMetrologyMachineTypeProbeXREF", """
    ID SiteID MetrologyMachineTypeID MetrologyProbeID
""")
service_ticket_list = _table("qryServiceTicketList", """
    ID SiteID StatusID TicketNumber TicketName InitiatorFullName InitiatorDisplayName ServiceType
    DepartmentName MetrologyMachineName ProbeName AssignedToName ServiceStatus DueDate UpdateTimestamp
    LastUpdatedByFullName LastUpdatedByDisplayName CreateTimestamp TicketDetails InitiatorID DepartmentID
    TicketTypeID CMMDownID CMMDownPartNumber CMMDownOperatorID CMMDownOperatorName
    CMMDownBrokenProbeID AssignedToID CarbonCopyEmailList
""")
