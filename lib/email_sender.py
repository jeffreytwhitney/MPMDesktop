"""Send database-generated HTML messages through classic Outlook for Windows."""

from collections.abc import Sequence
from typing import Any

from data.email_messages import EmailMessages


def _recipients(addresses: Sequence[str], *, required: bool = False) -> str:
    if isinstance(addresses, str):
        raise TypeError("Recipients must be a sequence of addresses, not a string")
    if required and not addresses:
        raise ValueError("At least one To recipient is required")
    if any(not isinstance(address, str) or not address.strip() for address in addresses):
        raise ValueError("Recipient addresses must be nonempty strings")
    return "; ".join(address.strip() for address in addresses)


class OutlookEmailSender:
    """Send via the default account in the configured classic Outlook profile."""

    def send(self, *, to: Sequence[str], subject: str, html_body: str,
             cc: Sequence[str] = (), bcc: Sequence[str] = ()) -> None:
        to_list = _recipients(to, required=True)
        cc_list = _recipients(cc)
        bcc_list = _recipients(bcc)
        if not subject or not subject.strip():
            raise ValueError("Email subject must not be empty")
        if not html_body or not html_body.strip():
            raise ValueError("Email HTML body must not be empty")

        import pythoncom
        from win32com.client import Dispatch

        pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
        outlook = message = None
        try:
            outlook = Dispatch("Outlook.Application")
            message = outlook.CreateItem(0)
            message.To = to_list
            message.CC = cc_list
            message.BCC = bcc_list
            message.Subject = subject
            message.HTMLBody = html_body
            if not message.Recipients.ResolveAll():
                raise ValueError("Outlook could not resolve all email recipients")
            message.Send()
        finally:
            message = outlook = None
            pythoncom.CoUninitialize()


class EmailService:
    """Render a named event and send it through Outlook."""

    def __init__(self, messages: EmailMessages | None = None,
                 sender: OutlookEmailSender | None = None) -> None:
        self.messages = messages if messages is not None else EmailMessages()
        self.sender = sender if sender is not None else OutlookEmailSender()

    def send(self, event: str, *, to: Sequence[str], subject: str,
             cc: Sequence[str] = (), bcc: Sequence[str] = (), **parameters: Any) -> None:
        body = self.messages.render(event, **parameters)
        self.sender.send(to=to, cc=cc, bcc=bcc, subject=subject, html_body=body)
