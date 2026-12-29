"""Service-ticket-note data access."""

from sqlalchemy import text

from data import schema
from data.base import ListableRepository, PaginatedList

_add_note = text("""
    SET NOCOUNT ON;
    DECLARE @ticket_id int = :ticket_id, @task_note varchar(max) = :task_note,
        @update_employee_number varchar(10) = :update_employee_number;
    DECLARE @error_message nvarchar(max) = '', @CRLF nvarchar(2) = CHAR(13) + CHAR(10);

    IF @ticket_id IS NULL OR @ticket_id NOT IN (SELECT ID FROM dbo.tblServiceTicket)
        SET @error_message = @error_message + 'Ticket ID value is invalid.' + @CRLF;
    IF @task_note IS NULL OR LEN(@task_note) = 0
        SET @error_message = @error_message + 'Task Note value is required.' + @CRLF;
    IF @update_employee_number IS NULL OR NOT EXISTS (SELECT 1 FROM dbo.tblUser
        WHERE EmployeeNumber = @update_employee_number AND IsActive = 1 AND UserTypeID IN (1, 2))
        SET @error_message = @error_message + 'Invalid User.' + @CRLF;
    IF @error_message <> ''
    BEGIN
        RAISERROR(@error_message, 16, 1);
        RETURN;
    END;

    INSERT INTO dbo.tblServiceNotes (ServiceTicketID, TaskNote, UpdateUserID)
    VALUES (@ticket_id, @task_note, @update_employee_number);
    SELECT CAST(SCOPE_IDENTITY() AS int);
""")

# Statuses 3, 5 and 6 are Waiting, Closed and Cancelled; anything else records no note.
add_status_note = text("""
    INSERT INTO dbo.tblServiceNotes (ServiceTicketID, TaskNote, UpdateUserID)
    SELECT ID,
        CASE StatusID
            WHEN 3 THEN 'Ticket Status marked as Waiting. Waiting On: '''
            WHEN 5 THEN 'Ticket Status marked as Closed. Completion Note: '''
            ELSE 'Ticket cancelled. Cancellation reason given: '''
        END + CAST(:task_note AS varchar(max)) + '''',
        :update_employee_number
    FROM dbo.tblServiceTicket
    WHERE ID = :ticket_id AND StatusID IN (3, 5, 6)
        AND EXISTS (SELECT 1 FROM dbo.tblUser
            WHERE EmployeeNumber = :update_employee_number AND IsActive = 1)
""")


class ServiceTicketNotes(ListableRepository):
    table = schema.service_notes

    def add(self, *, ticket_id: int, task_note: str, update_employee_number: str) -> int:
        values = {
            "ticket_id": ticket_id, "task_note": task_note,
            "update_employee_number": update_employee_number,
        }
        with self.engine.begin() as connection:
            new_id = connection.execute(_add_note, values).scalar_one()
            if new_id is None:
                raise ValueError("Service ticket note insert did not return a new ID")
            return int(new_id)


class ServiceTicketNoteList(PaginatedList):
    table = schema.service_notes
