from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from typing import Any


class EmailClient:
    def __init__(
        self,
        smtp_host: str | None,
        smtp_port: int,
        smtp_user: str | None,
        smtp_password: str | None,
        email_to: str | None,
    ):
        self.smtp_host = smtp_host
        self.smtp_port = smtp_port
        self.smtp_user = smtp_user
        self.smtp_password = smtp_password
        self.email_to = email_to

    def send(self, text: str, dry_run: bool = False, _smtp_class: Any = None) -> None:
        if dry_run:
            return None
        if not self.smtp_host or not self.smtp_user or not self.smtp_password or not self.email_to:
            raise ValueError("EMAIL_TO, SMTP_USER, SMTP_PASSWORD and SMTP_HOST are required unless DRY_RUN=true")
        msg = EmailMessage()
        msg["Subject"] = "✈️ Flight Alert — nuova offerta"
        msg["From"] = self.smtp_user
        msg["To"] = self.email_to
        msg.set_content(text)
        smtp_cls = _smtp_class or smtplib.SMTP
        try:
            with smtp_cls(self.smtp_host, self.smtp_port) as server:
                server.ehlo()
                server.starttls(context=ssl.create_default_context())
                server.ehlo()
                server.login(self.smtp_user, self.smtp_password)
                server.send_message(msg)
        except smtplib.SMTPException as exc:
            raise RuntimeError(f"Email send failed: {type(exc).__name__}") from None
